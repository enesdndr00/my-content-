import re
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.product import _clean_text, _money

MAX_REVIEWS = 300
MAX_REVIEW_LENGTH = 2000
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _similarity(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Benzerlik oranı bir sayı olmalıdır.")
    if isinstance(value, str):
        raw = value.strip().replace(" ", "")
        if re.fullmatch(r"^-?\d+,\d+$", raw):
            raw = raw.replace(",", ".")
        try:
            amount = float(raw)
        except ValueError:
            raise ValueError("Benzerlik oranı bir sayı olmalıdır.") from None
    elif isinstance(value, (int, float)):
        amount = float(value)
    else:
        raise ValueError("Benzerlik oranı bir sayı olmalıdır.")
    if amount != amount or amount in (float("inf"), float("-inf")):
        raise ValueError("Benzerlik oranı geçerli bir sayı olmalıdır.")
    if amount < 0 or amount > 1:
        raise ValueError("Benzerlik oranı 0 ile 1 arasında olmalıdır.")
    return round(amount, 4)


class CompetitorCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    competitor_name: str
    competitor_price: Decimal
    similarity_score: float | None = None
    reviews: list[str] = Field(default_factory=list)

    @field_validator("competitor_name", mode="before")
    @classmethod
    def name_ok(cls, value: object) -> str:
        text = _clean_text(value, "Rakip adı", 255, required=True)
        assert text is not None
        return text

    @field_validator("competitor_price", mode="before")
    @classmethod
    def price_ok(cls, value: object) -> Decimal:
        amount = _money(value, "Rakip fiyatı")
        if amount <= 0:
            raise ValueError("Rakip fiyatı 0'dan büyük olmalıdır.")
        return amount

    @field_validator("similarity_score", mode="before")
    @classmethod
    def similarity_ok(cls, value: object) -> float | None:
        return _similarity(value)

    @field_validator("reviews", mode="before")
    @classmethod
    def reviews_ok(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str) or not isinstance(value, list):
            raise ValueError("Yorumlar liste olmalıdır.")
        if len(value) > MAX_REVIEWS:
            raise ValueError(f"En fazla {MAX_REVIEWS} yorum gönderebilirsiniz.")
        cleaned: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError("Her yorum metin olmalıdır.")
            text = " ".join(_CONTROL_RE.sub(" ", item).split())
            if len(text) > MAX_REVIEW_LENGTH:
                raise ValueError(
                    f"Her yorum en fazla {MAX_REVIEW_LENGTH} karakter olabilir."
                )
            cleaned.append(text)
        return cleaned


class ReviewPrep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    total_count: int
    kept_count: int
    dropped_count: int
    duplicate_count: int
    short_count: int
    filler_count: int
    empty_count: int
    content_hash: str
    fingerprint_reused: bool
    cleaned_reviews: list[str]
    note: str | None = None


class CompetitorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    product_id: int
    competitor_name: str
    competitor_price: Decimal = Field(max_digits=12, decimal_places=2)
    similarity_score: float | None
    created_at: datetime
    reviews: ReviewPrep | None = None


class CompetitorDiscoverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_competitors: int = Field(default=3, ge=1, le=5)


class CompetitorDiscoverResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    created_count: int
    skipped_count: int
    best_seller_id: int | None = None
    best_seller_name: str | None = None
    total_reviews_fetched: int
    meaningful_reviews_kept: int
    competitors: list[CompetitorResponse]
    message: str
