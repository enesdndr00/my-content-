from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, JSONType, utcnow

if TYPE_CHECKING:
    from app.models.competitor import ReviewBatch
    from app.models.product import Product


class AnalysisReport(Base):
    __tablename__ = "analysis_reports"
    __table_args__ = (
        Index("ix_analysis_reports_user_product_hash", "user_id", "product_id", "input_hash"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    review_batch_id: Mapped[int] = mapped_column(
        ForeignKey("review_batches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Ürün maliyetleri + rakipler + yorum setlerinin SHA-256 parmak izi (önbellek anahtarı).
    input_hash: Mapped[str] = mapped_column(String(64), nullable=True)
    financial_summary: Mapped[dict[str, Any]] = mapped_column(JSONType)
    complaint_analysis: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=True)
    action_recommendations: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    product: Mapped["Product"] = relationship(back_populates="reports")
    review_batch: Mapped["ReviewBatch"] = relationship()
