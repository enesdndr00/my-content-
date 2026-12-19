import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, utcnow

if TYPE_CHECKING:
    from app.models.product import Product


class PlanType(str, enum.Enum):
    FREEMIUM = "freemium"
    PRO = "pro"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    company_name: Mapped[str] = mapped_column(String(255))
    plan_type: Mapped[PlanType] = mapped_column(
        Enum(
            PlanType,
            name="plan_type",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda e: [m.value for m in e],
        ),
        default=PlanType.FREEMIUM,
        server_default=PlanType.FREEMIUM.value,
    )
    monthly_analysis_count: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )
    # Sayacın ait olduğu ay ('YYYY-AA'); farklıysa sayaç yeni ay için sıfırlanır.
    quota_period: Mapped[str] = mapped_column(String(7), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    products: Mapped[list["Product"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
