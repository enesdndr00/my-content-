from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.ai_schemas import CommercialActionPlanOutput, ReviewABSAOutput
from app.services.finance_engine import ProfitStatus

_MONEY = {"max_digits": 12, "decimal_places": 2}


class FinancialSummary(BaseModel):
    """Saf Python kâr motorunun ürün için hesapladığı kesin rakamlar."""

    current_price: Decimal = Field(**_MONEY)
    net_profit: Decimal = Field(max_digits=14, decimal_places=2)
    net_margin_percent: Decimal = Field(max_digits=18, decimal_places=2)
    profit_status: ProfitStatus
    profit_status_label: str
    commission_total: Decimal = Field(**_MONEY)
    net_vat: Decimal = Field(**_MONEY)
    breakeven_price: Decimal | None = Field(default=None, **_MONEY)
    breakeven_note: str | None = None
    min_recommended_price: Decimal | None = Field(default=None, **_MONEY)
    min_recommended_note: str | None = None
    recommended_price_15: Decimal | None = Field(default=None, **_MONEY)
    recommended_price_25: Decimal | None = Field(default=None, **_MONEY)
    max_safe_discount_pct: Decimal = Field(default=Decimal("0"), ge=0, le=100)


class CompetitorInsight(BaseModel):
    competitor_id: int
    competitor_name: str
    competitor_price: Decimal = Field(**_MONEY)
    is_direct_competitor: bool
    similarity_score: int = Field(ge=0, le=100)
    key_differences: list[str] = Field(default_factory=list)
    price_comparison_note: str
    our_price_difference_pct: Decimal = Field(
        description="Sizin fiyatınızın bu rakibe göre yüzde farkı; pozitifse siz daha pahalısınız."
    )
    below_our_floor: bool


class MarketPosition(BaseModel):
    basis: Literal["direct", "similar", "none"]
    competitor_count: int = Field(ge=0)
    direct_competitor_count: int = Field(ge=0)
    cheapest_price: Decimal | None = Field(default=None, **_MONEY)
    average_price: Decimal | None = Field(default=None, **_MONEY)
    our_price_vs_cheapest_pct: Decimal | None = None
    cheapest_below_floor: bool = False
    note: str


class QuotaStatus(BaseModel):
    plan_type: str
    used: int = Field(ge=0)
    limit: int | None
    remaining: int | None


class AnalysisRunResponse(BaseModel):
    report_id: int
    product_id: int
    product_name: str
    cached: bool
    created_at: datetime
    message: str
    quota: QuotaStatus
    financial_summary: FinancialSummary
    market_position: MarketPosition
    competitors: list[CompetitorInsight]
    complaint_analysis: ReviewABSAOutput
    action_plan: CommercialActionPlanOutput
