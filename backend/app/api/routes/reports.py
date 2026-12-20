from dataclasses import asdict
from decimal import Decimal
from enum import Enum
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, quota_snapshot, sync_quota_period
from app.api.routes.analysis import report_to_response, to_product_input
from app.api.routes.products import product_cost_options
from app.core.database import get_db
from app.models.analysis import AnalysisReport
from app.models.product import Product
from app.models.user import User
from app.schemas.ai_schemas import STRATEGY_LABELS, StrategyType
from app.schemas.analysis import AnalysisRunResponse, QuotaStatus
from app.schemas.reports import (
    DashboardSummary,
    ReportHistoryItem,
    ReportHistoryPage,
    RiskyProduct,
    SeedDemoResponse,
    SeededProductInfo,
)
from app.services import hybrid_advisor
from app.services.finance_engine import ProfitStatus, UnitEconomics, calculate_unit_economics
from app.services.report_csv import build_report_csv, content_disposition
from app.services.seed_demo_data import seed_demo_data

router = APIRouter()

_REPORT_NOT_FOUND = "Rapor bulunamadı."
_MAX_RISKY = 5
_MSG_SAVED_REPORT = "Kayıtlı rapor gösteriliyor."
_RISK_STATUSES = (ProfitStatus.LOSS, ProfitStatus.CRITICAL_MARGIN)


def _owned_report(db: Session, user_id: int, report_id: int) -> AnalysisReport:
    report = db.scalar(
        select(AnalysisReport).where(AnalysisReport.id == report_id, AnalysisReport.user_id == user_id)
    )
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_REPORT_NOT_FOUND)
    return report


def _economics(product: Product) -> UnitEconomics | None:
    if product.current_price is None or product.current_price <= 0:
        return None
    try:
        return calculate_unit_economics(
            product.current_price,
            product.purchase_cost,
            product.vat_rate,
            product.commission_rate,
            product.shipping_cost or Decimal("0"),
            product.packaging_cost or Decimal("0"),
            **product_cost_options(product),
        )
    except ValueError:
        return None


def _risky_item(product: Product, eco: UnitEconomics) -> RiskyProduct:
    financial = hybrid_advisor.build_financial_summary(to_product_input(product))
    return RiskyProduct(
        product_id=product.id,
        name=product.name,
        current_price=eco.sale_price,
        net_profit=eco.net_profit,
        net_margin_percent=eco.net_margin_percent,
        profit_status=eco.profit_status,
        profit_status_label=eco.profit_status_label,
        breakeven_price=financial.breakeven_price,
        min_recommended_price=financial.min_recommended_price,
    )


def _summary_message(total: int, priced: int, alerts: int, unpriced: int) -> str:
    if total == 0:
        return "Henüz ürün eklemediniz. Hızlıca denemek için örnek verileri yükleyebilirsiniz."
    parts: list[str] = []
    if alerts:
        parts.append(f"{priced} ürününüzden {alerts} tanesi kritik marj veya zarar uyarısı veriyor.")
    elif priced:
        parts.append("Tüm ürünleriniz kritik marj sınırının (%10) üzerinde.")
    if unpriced:
        parts.append(f"{unpriced} ürünün satış fiyatı girilmemiş; kârlılık hesabına katılmadı.")
    return " ".join(parts)


@router.get("/dashboard-summary", response_model=DashboardSummary)
def dashboard_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DashboardSummary:
    """Ürünlerin güncel maliyet ve fiyatlarıyla canlı hesaplanan yönetici özeti."""
    products = list(db.scalars(select(Product).where(Product.user_id == current_user.id)).all())
    counts = {item: 0 for item in ProfitStatus}
    margins: list[Decimal] = []
    risky: list[tuple[Product, UnitEconomics]] = []
    for product in products:
        eco = _economics(product)
        if eco is None:
            continue
        counts[eco.profit_status] += 1
        margins.append(eco.net_margin_percent)
        if eco.profit_status in _RISK_STATUSES:
            risky.append((product, eco))
    risky.sort(key=lambda pair: (pair[1].net_margin_percent, pair[0].id))

    priced = len(margins)
    alerts = counts[ProfitStatus.LOSS] + counts[ProfitStatus.CRITICAL_MARGIN]
    average = (sum(margins, Decimal(0)) / priced).quantize(Decimal("0.01")) if priced else None

    report_count, last_at = db.execute(
        select(func.count(AnalysisReport.id), func.max(AnalysisReport.created_at)).where(
            AnalysisReport.user_id == current_user.id
        )
    ).one()

    sync_quota_period(db, current_user)
    return DashboardSummary(
        total_products=len(products),
        priced_product_count=priced,
        unpriced_product_count=len(products) - priced,
        healthy_count=counts[ProfitStatus.HEALTHY],
        critical_margin_count=counts[ProfitStatus.CRITICAL_MARGIN],
        loss_count=counts[ProfitStatus.LOSS],
        critical_alert_count=alerts,
        average_margin_percent=average,
        risky_products=[_risky_item(product, eco) for product, eco in risky[:_MAX_RISKY]],
        report_count=report_count or 0,
        last_analysis_at=last_at,
        quota=QuotaStatus.model_validate(quota_snapshot(current_user)),
        message=_summary_message(len(products), priced, alerts, len(products) - priced),
    )


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _decimal_or_none(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        amount = Decimal(str(value))
    except ArithmeticError:
        return None
    return amount if amount.is_finite() else None


def _enum_or_none[E: Enum](enum_type: type[E], value: Any) -> E | None:
    try:
        return enum_type(value)
    except ValueError:
        return None


def _history_item(report: AnalysisReport) -> ReportHistoryItem:
    summary = _dict(report.financial_summary)
    finance = _dict(summary.get("finance"))
    plan = _dict(report.action_recommendations)
    complaints = _dict(report.complaint_analysis)
    competitors = summary.get("competitors")
    strategy = _enum_or_none(StrategyType, plan.get("recommended_strategy"))
    ratio = complaints.get("complaint_review_ratio_pct")
    return ReportHistoryItem(
        report_id=report.id,
        product_id=report.product_id,
        product_name=str(_dict(summary.get("product")).get("name") or ""),
        created_at=report.created_at,
        current_price=_decimal_or_none(finance.get("current_price")),
        net_margin_percent=_decimal_or_none(finance.get("net_margin_percent")),
        profit_status=_enum_or_none(ProfitStatus, finance.get("profit_status")),
        profit_status_label=finance.get("profit_status_label") or None,
        recommended_strategy=strategy,
        strategy_label=plan.get("strategy_label") or (STRATEGY_LABELS[strategy] if strategy else None),
        competitor_count=len(competitors) if isinstance(competitors, list) else 0,
        complaint_review_ratio_pct=float(ratio) if isinstance(ratio, (int, float)) and not isinstance(ratio, bool) else None,
    )


@router.get("/history", response_model=ReportHistoryPage)
def report_history(
    product_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReportHistoryPage:
    """Geçmiş analiz raporları, en yeni önce."""
    conditions = [AnalysisReport.user_id == current_user.id]
    if product_id is not None:
        conditions.append(AnalysisReport.product_id == product_id)
    total = db.scalar(select(func.count(AnalysisReport.id)).where(*conditions)) or 0
    reports = db.scalars(
        select(AnalysisReport)
        .where(*conditions)
        .order_by(AnalysisReport.created_at.desc(), AnalysisReport.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return ReportHistoryPage(
        items=[_history_item(report) for report in reports],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/export/{report_id}/csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "Excel uyumlu CSV dosyası."}},
)
def export_report_csv(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    report = _owned_report(db, current_user.id, report_id)
    view = report_to_response(report, current_user, cached=True)
    product = _dict(_dict(report.financial_summary).get("product"))
    content = build_report_csv(view, product.get("marketplace"), product.get("category"))
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": content_disposition(report.id, view.product_name),
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/seed-demo",
    response_model=SeedDemoResponse,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Örnek ürünler zaten vardı; hiçbir şey eklenmedi."}},
)
def seed_demo(
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SeedDemoResponse:
    """Örnek ürün, rakip ve yorumları ekler. Yapay zekâ çağırmaz, analiz hakkı düşmez."""
    try:
        result = seed_demo_data(db, current_user.id)
        db.commit()
    except IntegrityError:
        # Aynı anda gelen ikinci istek ürünleri bu arada eklemiş olabilir.
        db.rollback()
        result = seed_demo_data(db, current_user.id)
        db.commit()

    created = result.created
    skipped = len(result.skipped_names)
    if not created:
        response.status_code = status.HTTP_200_OK
        message = "Örnek ürünler hesabınızda zaten var; yeniden eklenmedi."
    else:
        competitors = sum(item.competitor_count for item in created)
        reviews = sum(item.review_total for item in created)
        kept = sum(item.review_kept for item in created)
        message = (
            f"{len(created)} örnek ürün, {competitors} rakip ve {reviews} müşteri yorumu eklendi. "
            f"Yorumlardan {reviews - kept} tanesi kısa, tekrar veya içeriksiz olduğu için elendi; "
            f"{kept} anlamlı yorum analize hazır. Analiz hakkınızdan düşülmedi."
        )
        if skipped:
            message += f" {skipped} örnek ürün zaten vardı."
    return SeedDemoResponse(
        created_count=len(created),
        skipped_count=skipped,
        products=[SeededProductInfo(**asdict(item)) for item in created],
        message=message,
    )


@router.get("/{report_id}", response_model=AnalysisRunResponse)
def get_report(
    report_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AnalysisRunResponse:
    """Geçmiş raporun tam içeriği. Analiz hakkı düşmez."""
    report = _owned_report(db, current_user.id, report_id)
    sync_quota_period(db, current_user)
    view = report_to_response(report, current_user, cached=True)
    return view.model_copy(update={"message": _MSG_SAVED_REPORT})
