from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.product import _money, _rate
from app.services.finance_engine import ProfitStatus


class FinanceSimulateRequest(BaseModel):
    """Canlı fiyat senaryosu. Veritabanına yazılmaz."""

    model_config = ConfigDict(extra="forbid")

    sale_price: Decimal
    purchase_cost: Decimal
    vat_rate: Decimal
    commission_rate: Decimal
    shipping_cost: Decimal = Decimal("0.00")
    packaging_cost: Decimal = Decimal("0.00")

    @field_validator("sale_price", mode="before")
    @classmethod
    def sale_ok(cls, value: object) -> Decimal:
        amount = _money(value, "Satış fiyatı")
        if amount <= 0:
            raise ValueError("Satış fiyatı 0'dan büyük olmalıdır.")
        return amount

    @field_validator("purchase_cost", mode="before")
    @classmethod
    def purchase_ok(cls, value: object) -> Decimal:
        return _money(value, "Alış maliyeti")

    @field_validator("shipping_cost", mode="before")
    @classmethod
    def shipping_ok(cls, value: object) -> Decimal:
        return _money(value, "Kargo maliyeti")

    @field_validator("packaging_cost", mode="before")
    @classmethod
    def packaging_ok(cls, value: object) -> Decimal:
        return _money(value, "Paketleme maliyeti")

    @field_validator("vat_rate", mode="before")
    @classmethod
    def vat_ok(cls, value: object) -> Decimal:
        return _rate(value, "KDV oranı")

    @field_validator("commission_rate", mode="before")
    @classmethod
    def commission_ok(cls, value: object) -> Decimal:
        return _rate(value, "Komisyon oranı")


class FinanceSimulateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sale_price: Decimal = Field(max_digits=12, decimal_places=2)
    purchase_cost: Decimal = Field(max_digits=12, decimal_places=2)
    commission_amount: Decimal = Field(max_digits=12, decimal_places=2)
    commission_vat: Decimal = Field(max_digits=12, decimal_places=2)
    commission_total: Decimal = Field(max_digits=12, decimal_places=2)
    sales_vat: Decimal = Field(max_digits=12, decimal_places=2)
    purchase_vat: Decimal = Field(max_digits=12, decimal_places=2)
    shipping_vat: Decimal = Field(max_digits=12, decimal_places=2)
    packaging_vat: Decimal = Field(max_digits=12, decimal_places=2)
    input_vat: Decimal = Field(max_digits=12, decimal_places=2)
    net_vat: Decimal = Field(max_digits=12, decimal_places=2)
    shipping_cost: Decimal = Field(max_digits=12, decimal_places=2)
    packaging_cost: Decimal = Field(max_digits=12, decimal_places=2)
    net_profit: Decimal = Field(max_digits=14, decimal_places=2)
    net_margin_percent: Decimal = Field(max_digits=18, decimal_places=2)
    profit_status: ProfitStatus
    profit_status_label: str
    breakeven_price: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    breakeven_note: str | None = None
    # Net kâr marjının %10'a ulaştığı en düşük fiyat; altı Kritik Marj bölgesidir.
    critical_margin_price: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    critical_margin_note: str | None = None
    recommended_price_15: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    recommended_price_15_note: str | None = None
    recommended_price_25: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    recommended_price_25_note: str | None = None
