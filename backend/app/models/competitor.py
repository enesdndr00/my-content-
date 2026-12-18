from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, JSONType, utcnow

if TYPE_CHECKING:
    from app.models.product import Product


class CompetitorProduct(Base):
    __tablename__ = "competitor_products"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    competitor_name: Mapped[str] = mapped_column(String(255))
    competitor_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    similarity_score: Mapped[float] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    product: Mapped["Product"] = relationship(back_populates="competitors")
    review_batches: Mapped[list["ReviewBatch"]] = relationship(
        back_populates="competitor_product", passive_deletes=True
    )


class ReviewBatch(Base):
    __tablename__ = "review_batches"
    __table_args__ = (
        Index("ix_review_batches_user_hash", "user_id", "content_hash"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    competitor_product_id: Mapped[int] = mapped_column(
        ForeignKey("competitor_products.id", ondelete="CASCADE"), nullable=True, index=True
    )
    raw_reviews: Mapped[list[str]] = mapped_column(JSONType)
    cleaned_reviews: Mapped[list[str]] = mapped_column(JSONType)
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    product: Mapped["Product"] = relationship(back_populates="review_batches")
    competitor_product: Mapped["CompetitorProduct"] = relationship(
        back_populates="review_batches"
    )
