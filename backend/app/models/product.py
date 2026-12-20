import enum
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, utcnow

if TYPE_CHECKING:
    from app.models.analysis import AnalysisReport
    from app.models.competitor import CompetitorProduct, ReviewBatch
    from app.models.user import User


class Marketplace(str, enum.Enum):
    TRENDYOL = "Trendyol"
    HEPSIBURADA = "Hepsiburada"


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("user_id", "marketplace", "sku", name="uq_products_user_marketplace_sku"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    sku: Mapped[str] = mapped_column(String(100), nullable=True)
    category: Mapped[str] = mapped_column(String(120), nullable=True)
    marketplace: Mapped[Marketplace] = mapped_column(
        Enum(
            Marketplace,
            name="marketplace",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    purchase_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    current_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    vat_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    commission_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    shipping_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    packaging_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    # Üç isteğe bağlı kalem boşsa 0 kabul edilir. Eski kayıtlar için sütunlar boş kalır.
    campaign_discount_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=True)
    ad_cost_per_unit: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=True)
    return_rate_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=True)
    return_cost_per_return: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    user: Mapped["User"] = relationship(back_populates="products")
    competitors: Mapped[list["CompetitorProduct"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", passive_deletes=True
    )
    review_batches: Mapped[list["ReviewBatch"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", passive_deletes=True
    )
    reports: Mapped[list["AnalysisReport"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", passive_deletes=True
    )
