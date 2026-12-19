from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.competitor import CompetitorProduct, ReviewBatch
from app.models.product import Product
from app.models.user import User
from app.schemas.competitor import (
    CompetitorCreate,
    CompetitorDiscoverRequest,
    CompetitorDiscoverResponse,
    CompetitorResponse,
    ReviewPrep,
)
from app.services import marketplace_discovery
from app.services.gemini_client import GeminiServiceError
from app.services.text_cleaner import ReviewFilterResult, filter_meaningful_reviews

router = APIRouter()

_NOT_FOUND = "Ürün bulunamadı."
_COMPETITOR_NOT_FOUND = "Rakip bulunamadı."


def _owned_product(db: Session, user_id: int, product_id: int) -> Product:
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.user_id == user_id)
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_NOT_FOUND)
    return product


_REUSE_ON_CREATE = "Aynı yorumlar daha önce kaydedilmişti. Tekrar inceleme yapılmayacak."
_REUSE_ON_LIST = "Bu yorum seti birden fazla kayıtta duruyor. İnceleme bir kez yapılır."


def _review_note(stats: ReviewFilterResult, reuse_note: str | None) -> str | None:
    parts: list[str] = []
    if stats.total_count > 0 and stats.kept_count == 0:
        parts.append(
            "Gönderilen yorumların tamamı kısa, tekrar veya içeriksiz olduğu için elendi."
        )
    elif stats.dropped_count > 0:
        parts.append("Kısa, tekrar ve içeriksiz yorumlar elendi.")
    if reuse_note and stats.kept_count > 0:
        parts.append(reuse_note)
    return " ".join(parts) or None


def _prep(
    batch: ReviewBatch,
    stats: ReviewFilterResult,
    reused: bool,
    reuse_note: str | None,
) -> ReviewPrep:
    return ReviewPrep(
        id=batch.id,
        total_count=stats.total_count,
        kept_count=stats.kept_count,
        dropped_count=stats.dropped_count,
        duplicate_count=stats.duplicate_count,
        short_count=stats.short_count,
        filler_count=stats.filler_count,
        empty_count=stats.empty_count,
        content_hash=batch.content_hash,
        fingerprint_reused=reused,
        cleaned_reviews=list(batch.cleaned_reviews) if isinstance(batch.cleaned_reviews, list) else [],
        note=_review_note(stats, reuse_note if reused else None),
    )


def _reused_hashes(db: Session, user_id: int, hashes: set[str]) -> set[str]:
    if not hashes:
        return set()
    rows = db.execute(
        select(ReviewBatch.content_hash, func.count())
        .where(
            ReviewBatch.user_id == user_id,
            ReviewBatch.content_hash.in_(hashes),
        )
        .group_by(ReviewBatch.content_hash)
    ).all()
    return {content_hash for content_hash, count in rows if count > 1}


def _to_response(competitor: CompetitorProduct, reviews: ReviewPrep | None) -> CompetitorResponse:
    return CompetitorResponse(
        id=competitor.id,
        product_id=competitor.product_id,
        competitor_name=competitor.competitor_name,
        competitor_price=competitor.competitor_price,
        similarity_score=competitor.similarity_score,
        created_at=competitor.created_at,
        reviews=reviews,
    )


@router.post(
    "/{product_id}/competitors",
    response_model=CompetitorResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_competitor(
    product_id: int,
    body: CompetitorCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CompetitorResponse:
    product = _owned_product(db, current_user.id, product_id)
    competitor = CompetitorProduct(
        user_id=current_user.id,
        product_id=product.id,
        competitor_name=body.competitor_name,
        competitor_price=body.competitor_price,
        similarity_score=body.similarity_score,
    )
    db.add(competitor)
    db.flush()

    reviews: ReviewPrep | None = None
    if body.reviews:
        stats = filter_meaningful_reviews(body.reviews)
        reused = (
            db.scalar(
                select(ReviewBatch.id).where(
                    ReviewBatch.user_id == current_user.id,
                    ReviewBatch.content_hash == stats.content_hash,
                )
            )
            is not None
        )
        batch = ReviewBatch(
            user_id=current_user.id,
            product_id=product.id,
            competitor_product_id=competitor.id,
            raw_reviews=body.reviews,
            cleaned_reviews=stats.cleaned_reviews,
            content_hash=stats.content_hash,
        )
        db.add(batch)
        db.flush()
        reviews = _prep(batch, stats, reused, _REUSE_ON_CREATE)

    db.commit()
    db.refresh(competitor)
    return _to_response(competitor, reviews)


@router.post(
    "/{product_id}/competitors/discover",
    response_model=CompetitorDiscoverResponse,
)
def discover_product_competitors(
    product_id: int,
    body: CompetitorDiscoverRequest | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> CompetitorDiscoverResponse:
    """Ürünü pazaryerinde eşleştirir, en başarılı rakibi bulur ve yorumlarını otomatik kaydeder."""
    product = _owned_product(db, current_user.id, product_id)
    max_competitors = body.max_competitors if body is not None else 3

    try:
        result = marketplace_discovery.discover_competitors(
            product_name=product.name,
            marketplace=product.marketplace,
            product_price=product.current_price,
            category=product.category,
            max_competitors=max_competitors,
        )
    except GeminiServiceError as exc:
        detail = (
            "Pazaryeri şu anda otomatik erişimi kısıtlıyor ve web arama anahtarı tanımlı değil. "
            "Aşağıdan rakip ve yorumları elle ekleyebilirsiniz."
            if exc.code == "missing_key"
            else exc.message
        )
        raise HTTPException(status_code=exc.status_code, detail=detail) from exc

    existing_names = {
        name.casefold()
        for name in db.scalars(
            select(CompetitorProduct.competitor_name).where(
                CompetitorProduct.product_id == product.id,
                CompetitorProduct.user_id == current_user.id,
            )
        ).all()
    }

    created_responses: list[CompetitorResponse] = []
    skipped = 0
    total_fetched = 0
    total_kept = 0
    best_seller_id: int | None = None

    for item in result.competitors:
        key = item.competitor_name.casefold()
        if key in existing_names:
            skipped += 1
            continue
        existing_names.add(key)

        competitor = CompetitorProduct(
            user_id=current_user.id,
            product_id=product.id,
            competitor_name=item.competitor_name,
            competitor_price=item.competitor_price,
            similarity_score=item.similarity_score,
        )
        db.add(competitor)
        db.flush()
        if item.is_best_seller and best_seller_id is None:
            best_seller_id = competitor.id

        reviews_prep: ReviewPrep | None = None
        if item.reviews:
            stats = filter_meaningful_reviews(item.reviews)
            reused = (
                db.scalar(
                    select(ReviewBatch.id).where(
                        ReviewBatch.user_id == current_user.id,
                        ReviewBatch.content_hash == stats.content_hash,
                    )
                )
                is not None
            )
            batch = ReviewBatch(
                user_id=current_user.id,
                product_id=product.id,
                competitor_product_id=competitor.id,
                raw_reviews=item.reviews,
                cleaned_reviews=stats.cleaned_reviews,
                content_hash=stats.content_hash,
            )
            db.add(batch)
            db.flush()
            reviews_prep = _prep(batch, stats, reused, _REUSE_ON_CREATE)
            total_fetched += stats.total_count
            total_kept += stats.kept_count

        created_responses.append(_to_response(competitor, reviews_prep))

    db.commit()

    if not created_responses and skipped:
        message = "Bulunan rakipler bu üründe zaten kayıtlıydı; yeni kayıt eklenmedi."
    elif not created_responses:
        message = result.note
    else:
        review_part = (
            f" {total_fetched} yorum okundu, {total_kept} anlamlı yorum analize hazır."
            if total_fetched
            else ""
        )
        skip_part = f" {skipped} rakip zaten kayıtlı olduğu için atlandı." if skipped else ""
        message = f"{result.note}{review_part}{skip_part}"

    return CompetitorDiscoverResponse(
        source=result.source,
        created_count=len(created_responses),
        skipped_count=skipped,
        best_seller_id=best_seller_id,
        best_seller_name=result.best_seller_name,
        total_reviews_fetched=total_fetched,
        meaningful_reviews_kept=total_kept,
        competitors=created_responses,
        message=message,
    )


@router.delete(
    "/{product_id}/competitors/{competitor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_competitor(
    product_id: int,
    competitor_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    """Rakibi ve ona ait yorum setini siler. Kayıtlı raporlara dokunmaz."""
    _owned_product(db, current_user.id, product_id)
    competitor = db.scalar(
        select(CompetitorProduct).where(
            CompetitorProduct.id == competitor_id,
            CompetitorProduct.product_id == product_id,
            CompetitorProduct.user_id == current_user.id,
        )
    )
    if competitor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_COMPETITOR_NOT_FOUND)
    db.delete(competitor)
    db.commit()


@router.get("/{product_id}/competitors", response_model=list[CompetitorResponse])
def list_competitors(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[CompetitorResponse]:
    _owned_product(db, current_user.id, product_id)
    competitors = list(
        db.scalars(
            select(CompetitorProduct)
            .where(
                CompetitorProduct.product_id == product_id,
                CompetitorProduct.user_id == current_user.id,
            )
            .options(selectinload(CompetitorProduct.review_batches))
            .order_by(CompetitorProduct.id.desc())
        ).all()
    )
    latest: list[tuple[CompetitorProduct, ReviewBatch | None]] = []
    hashes: set[str] = set()
    for competitor in competitors:
        batch = max(competitor.review_batches, key=lambda item: item.id, default=None)
        latest.append((competitor, batch))
        if batch is not None:
            hashes.add(batch.content_hash)
    reused = _reused_hashes(db, current_user.id, hashes)

    responses: list[CompetitorResponse] = []
    for competitor, batch in latest:
        payload = None
        if batch is not None:
            raw = batch.raw_reviews if isinstance(batch.raw_reviews, list) else []
            stats = filter_meaningful_reviews([item for item in raw if isinstance(item, str)])
            payload = _prep(batch, stats, batch.content_hash in reused, _REUSE_ON_LIST)
        responses.append(_to_response(competitor, payload))
    return responses
