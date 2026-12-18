from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, JSONType, utcnow

if TYPE_CHECKING:
    from app.models.competitor import ReviewBatch
    from app.models.product import Product


class AnalysisReport(Base):
    __tablename__ = "analysis_reports"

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
    financial_summary: Mapped[dict[str, Any]] = mapped_column(JSONType)
    complaint_analysis: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=True)
    action_recommendations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, default=list
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    product: Mapped["Product"] = relationship(back_populates="reports")
    review_batch: Mapped["ReviewBatch"] = relationship()
