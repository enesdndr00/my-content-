from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import (
    QUOTA_EXCEEDED_HEADERS,
    check_analysis_quota,
    consume_analysis_quota,
    get_current_user,
    quota_snapshot,
    sync_quota_period,
)
from app.api.routes.products import product_cost_options
from app.core.database import get_db
from app.models.analysis import AnalysisReport
from app.models.competitor import CompetitorProduct, ReviewBatch
from app.models.product import Marketplace, Product
from app.models.user import User
from app.schemas.ai_schemas import ABSAStatus, CommercialActionPlanOutput, ReviewABSAOutput
from app.schemas.analysis import (
    AnalysisRunResponse,
    CompetitorInsight,
    FinancialSummary,
    MarketPosition,
    QuotaStatus,
)
from app.services import hybrid_advisor
from app.services.gemini_client import GeminiServiceError
from app.services.hybrid_advisor import (
    MAX_COMPETITORS,
    CompetitorInput,
    HybridAnalysisResult,
    ProductInput,
)

router = APIRouter()

_NOT_FOUND = "Ürün bulunamadı."
_ZERO_PRICE = "Analiz için ürünün satış fiyatı 0'dan büyük olmalıdır. Lütfen ürün fiyatını güncelleyin."
_QUOTA_RACE = (
    "Freemium paketinizde aylık 5 analiz hakkınız doldu. "
    "Yeni analiz için Pro pakete yükseltmeniz gerekiyor."
)
_NOT_CHARGED = "Analiz hakkınızdan düşülmedi."
_MSG_ALL_FILTERED = (
    "Eklenen {total} yorumun tamamı kısa, tekrar veya yalnızca teşekkür içerdiği için elendi. "
    "Şikâyet analizi için en az 3 açıklayıcı yorum ekleyin."
)
_MSG_CACHED = (
    "Bu ürün, rakipler ve yorumlar için daha önce analiz yapılmıştı; kayıtlı rapor gösteriliyor. "
    "Analiz hakkınızdan düşülmedi."
)


def _owned_product(db: Session, user_id: int, product_id: int) -> Product:
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.user_id == user_id)
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    return product


def _recent_competitors(db: Session, user_id: int, product_id: int) -> list[CompetitorProduct]:
    return list(
        db.scalars(
            select(CompetitorProduct)
            .where(
                CompetitorProduct.product_id == product_id,
                CompetitorProduct.user_id == user_id,
            )
            .options(selectinload(CompetitorProduct.review_batches))
            .order_by(CompetitorProduct.id.desc())
            .limit(MAX_COMPETITORS)
        ).all()
    )


def _latest_batch(competitor: CompetitorProduct) -> ReviewBatch | None:
    return max(competitor.review_batches, key=lambda item: item.id, default=None)


def to_product_input(product: Product) -> ProductInput:
    marketplace = product.marketplace
    return ProductInput(
        name=product.name,
        category=product.category,
        marketplace=marketplace.value if isinstance(marketplace, Marketplace) else str(marketplace),
        current_price=product.current_price,
        purchase_cost=product.purchase_cost,
        vat_rate=product.vat_rate,
        commission_rate=product.commission_rate,
        shipping_cost=product.shipping_cost,
        packaging_cost=product.packaging_cost,
        **product_cost_options(product),
    )


def _competitor_input(competitor: CompetitorProduct) -> CompetitorInput:
    batch = _latest_batch(competitor)
    reviews: tuple[str, ...] = ()
    if batch is not None and isinstance(batch.cleaned_reviews, list):
        reviews = tuple(item for item in batch.cleaned_reviews if isinstance(item, str))
    return CompetitorInput(
        id=competitor.id,
        name=competitor.competitor_name,
        price=competitor.competitor_price,
        reviews=reviews,
        review_hash=batch.content_hash if batch is not None else None,
    )


def _raw_review_count(competitors: list[CompetitorProduct]) -> int:
    total = 0
    for competitor in competitors:
        batch = _latest_batch(competitor)
        if batch is not None and isinstance(batch.raw_reviews, list):
            total += len(batch.raw_reviews)
    return total


def _with_raw_review_count(complaints: ReviewABSAOutput, raw_total: int) -> ReviewABSAOutput:
    """Analize temizlenmiş yorumlar gider; rapordaki toplam, satıcının eklediği ham sayıdır."""
    if raw_total <= complaints.total_review_count:
        return complaints
    update: dict[str, object] = {"total_review_count": raw_total}
    if complaints.status == ABSAStatus.NO_REVIEWS:
        update["status"] = ABSAStatus.INSUFFICIENT_REVIEWS
        update["message"] = _MSG_ALL_FILTERED.format(total=raw_total)
    return complaints.model_copy(update=update)


def _cached_report(db: Session, user_id: int, product_id: int, input_hash: str) -> AnalysisReport | None:
    return db.scalar(
        select(AnalysisReport)
        .where(
            AnalysisReport.user_id == user_id,
            AnalysisReport.product_id == product_id,
            AnalysisReport.input_hash == input_hash,
        )
        .order_by(AnalysisReport.id.desc())
        .limit(1)
    )


def report_to_response(report: AnalysisReport, user: User, cached: bool) -> AnalysisRunResponse:
    summary = report.financial_summary or {}
    quota = QuotaStatus.model_validate(quota_snapshot(user))
    if cached:
        message = _MSG_CACHED
    elif quota.remaining is None:
        message = "Analiz tamamlandı."
    else:
        message = f"Analiz tamamlandı. Bu ay kalan analiz hakkınız: {quota.remaining}."
    return AnalysisRunResponse(
        report_id=report.id,
        product_id=report.product_id,
        product_name=summary.get("product", {}).get("name", ""),
        cached=cached,
        created_at=report.created_at,
        message=message,
        quota=quota,
        financial_summary=FinancialSummary.model_validate(summary.get("finance", {})),
        market_position=MarketPosition.model_validate(summary.get("market", {})),
        competitors=[CompetitorInsight.model_validate(item) for item in summary.get("competitors", [])],
        complaint_analysis=ReviewABSAOutput.model_validate(report.complaint_analysis or {}),
        action_plan=CommercialActionPlanOutput.model_validate(report.action_recommendations or {}),
    )


def _new_report(
    user_id: int,
    product: Product,
    input_hash: str,
    batch_id: int | None,
    result: HybridAnalysisResult,
) -> AnalysisReport:
    return AnalysisReport(
        user_id=user_id,
        product_id=product.id,
        review_batch_id=batch_id,
        input_hash=input_hash,
        financial_summary={
            "product": {
                "name": product.name,
                "category": product.category,
                "marketplace": to_product_input(product).marketplace,
            },
            "finance": result.financial.model_dump(mode="json"),
            "market": result.market.model_dump(mode="json"),
            "competitors": [item.model_dump(mode="json") for item in result.competitors],
        },
        complaint_analysis=result.complaints.model_dump(mode="json"),
        action_recommendations=result.plan.model_dump(mode="json"),
    )


@router.post("/run/{product_id}", response_model=AnalysisRunResponse)
def run_analysis(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AnalysisRunResponse:
    """Hibrit analiz. Aynı veriyle yapılmış analiz varsa kayıtlı rapor döner ve hak düşmez."""
    product = _owned_product(db, current_user.id, product_id)
    if product.current_price is None or product.current_price <= 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=_ZERO_PRICE)

    competitors = _recent_competitors(db, current_user.id, product.id)
    product_input = to_product_input(product)
    competitor_inputs = [_competitor_input(item) for item in competitors]
    input_hash = hybrid_advisor.analysis_input_hash(product_input, competitor_inputs)

    sync_quota_period(db, current_user)
    cached = _cached_report(db, current_user.id, product.id, input_hash)
    if cached is not None:
        return report_to_response(cached, current_user, cached=True)

    check_analysis_quota(current_user)
    # Yapay zekâ çağrıları sürerken veritabanı bağlantısı açık tutulmaz.
    db.commit()

    try:
        result = hybrid_advisor.run_hybrid_analysis(product_input, competitor_inputs)
    except GeminiServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=f"{exc.message} {_NOT_CHARGED}") from None
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"{exc} {_NOT_CHARGED}"
        ) from None

    # Aynı veriyle paralel bir istek raporu bu arada kaydetmiş olabilir.
    cached = _cached_report(db, current_user.id, product.id, input_hash)
    if cached is not None:
        return report_to_response(cached, current_user, cached=True)

    if not consume_analysis_quota(db, current_user):
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=_QUOTA_RACE, headers=QUOTA_EXCEEDED_HEADERS
        )

    result.complaints = _with_raw_review_count(result.complaints, _raw_review_count(competitors))
    by_id = {item.id: item for item in competitors}
    for insight in result.competitors:
        competitor = by_id.get(insight.competitor_id)
        if competitor is not None:
            competitor.similarity_score = round(insight.similarity_score / 100, 4)

    batch_ids = [batch.id for item in competitors if (batch := _latest_batch(item)) is not None]
    report = _new_report(
        current_user.id, product, input_hash, max(batch_ids, default=None), result
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    db.refresh(current_user)
    return report_to_response(report, current_user, cached=False)
