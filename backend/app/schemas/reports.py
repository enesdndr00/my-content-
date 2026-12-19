from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.ai_schemas import StrategyType
from app.schemas.analysis import QuotaStatus
from app.services.finance_engine import ProfitStatus

_MONEY = {"max_digits": 12, "decimal_places": 2}


class RiskyProduct(BaseModel):
    product_id: int
    name: str
    current_price: Decimal = Field(**_MONEY)
    net_profit: Decimal = Field(max_digits=14, decimal_places=2)
    net_margin_percent: Decimal = Field(max_digits=18, decimal_places=2)
    profit_status: ProfitStatus
    profit_status_label: str
    breakeven_price: Decimal | None = Field(default=None, **_MONEY)
    min_recommended_price: Decimal | None = Field(default=None, **_MONEY)


class DashboardSummary(BaseModel):
    total_products: int = Field(ge=0)
    priced_product_count: int = Field(ge=0, description="Satış fiyatı 0'dan büyük ürünler.")
    unpriced_product_count: int = Field(ge=0)
    healthy_count: int = Field(ge=0)
    critical_margin_count: int = Field(ge=0)
    loss_count: int = Field(ge=0)
    critical_alert_count: int = Field(ge=0, description="Kritik marj + zarar eden ürün sayısı.")
    average_margin_percent: Decimal | None = Field(
        default=None, max_digits=18, decimal_places=2, description="Fiyatı girilmiş ürünlerin basit ortalaması."
    )
    risky_products: list[RiskyProduct] = Field(default_factory=list)
    report_count: int = Field(ge=0)
    last_analysis_at: datetime | None = None
    quota: QuotaStatus
    message: str


class ReportHistoryItem(BaseModel):
    report_id: int
    product_id: int
    product_name: str
    created_at: datetime
    current_price: Decimal | None = Field(default=None, **_MONEY)
    net_margin_percent: Decimal | None = Field(default=None, max_digits=18, decimal_places=2)
    profit_status: ProfitStatus | None = None
    profit_status_label: str | None = None
    recommended_strategy: StrategyType | None = None
    strategy_label: str | None = None
    competitor_count: int = Field(ge=0)
    complaint_review_ratio_pct: float | None = None


class ReportHistoryPage(BaseModel):
    items: list[ReportHistoryItem]
    total: int = Field(ge=0)
    limit: int
    offset: int


class SeededProductInfo(BaseModel):
    product_id: int
    name: str
    competitor_count: int
    review_total: int
    review_kept: int
    review_dropped: int


class SeedDemoResponse(BaseModel):
    created_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)
    products: list[SeededProductInfo]
    message: str
