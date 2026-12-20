import re
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.product import Marketplace
from app.services.finance_engine import ProfitStatus

_MONEY_MAX = Decimal("9999999999.99")
_TWO_PLACES = Decimal("0.01")
_TR_DECIMAL = re.compile(r"^-?\d+,\d+$")


def _to_decimal(value: object, label: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{label} bir sayı olmalıdır.")
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, int):
        amount = Decimal(value)
    elif isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError(f"{label} geçerli bir sayı olmalıdır.")
        amount = Decimal(str(value))
    elif isinstance(value, str):
        raw = value.strip().replace(" ", "")
        if _TR_DECIMAL.fullmatch(raw):
            raw = raw.replace(",", ".")
        try:
            amount = Decimal(raw)
        except Exception:
            raise ValueError(f"{label} geçerli bir sayı olmalıdır.") from None
    else:
        raise ValueError(f"{label} geçerli bir sayı olmalıdır.")
    if not amount.is_finite():
        raise ValueError(f"{label} geçerli bir sayı olmalıdır.")
    return amount


def _money(value: object, label: str) -> Decimal:
    exact = not isinstance(value, float)
    amount = _to_decimal(value, label)
    if amount < 0:
        raise ValueError(f"{label} negatif olamaz.")
    exponent = amount.as_tuple().exponent
    if exact and isinstance(exponent, int) and exponent < -2:
        raise ValueError(f"{label} en fazla 2 ondalık basamak olabilir.")
    amount = amount.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
    if amount > _MONEY_MAX:
        raise ValueError(f"{label} çok yüksek. En fazla 9.999.999.999,99 olabilir.")
    return amount


def _rate(value: object, label: str) -> Decimal:
    exact = not isinstance(value, float)
    amount = _to_decimal(value, label)
    exponent = amount.as_tuple().exponent
    if exact and isinstance(exponent, int) and exponent < -2:
        raise ValueError(f"{label} en fazla 2 ondalık basamak olabilir.")
    amount = amount.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
    if amount < 0 or amount > 100:
        raise ValueError(f"{label} 0 ile 100 arasında olmalıdır.")
    return amount


def _clean_text(value: object, label: str, max_len: int, required: bool) -> str | None:
    if value is None:
        if required:
            raise ValueError(f"{label} boş bırakılamaz.")
        return None
    if not isinstance(value, str):
        raise ValueError(f"{label} metin olmalıdır.")
    text = " ".join(value.split())
    if not text:
        if required:
            raise ValueError(f"{label} boş bırakılamaz.")
        return None
    if "<" in text or ">" in text or any(ord(ch) < 32 for ch in text):
        raise ValueError(f"{label} içinde izin verilmeyen karakterler var.")
    if len(text) > max_len:
        raise ValueError(f"{label} en fazla {max_len} karakter olabilir.")
    return text


def _marketplace(value: object) -> Marketplace:
    if isinstance(value, Marketplace):
        return value
    if isinstance(value, str):
        needle = value.strip().casefold()
        for item in Marketplace:
            if needle == item.value.casefold() or needle == item.name.casefold():
                return item
    raise ValueError("Pazaryeri yalnızca Trendyol veya Hepsiburada olabilir.")


class _OptionalCostFields(BaseModel):
    """Kampanya, reklam ve iade kalemleri. Boş bırakılırsa etkisizdir; oluşturma ve güncelleme ortaktır."""

    campaign_discount_percent: Decimal | None = None
    ad_cost_per_unit: Decimal | None = None
    return_rate_percent: Decimal | None = None
    return_cost_per_return: Decimal | None = None

    @field_validator("campaign_discount_percent", mode="before")
    @classmethod
    def campaign_ok(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        amount = _rate(value, "Kampanya indirimi")
        if amount >= 100:
            raise ValueError("Kampanya indirimi %100'den küçük olmalıdır.")
        return amount

    @field_validator("ad_cost_per_unit", mode="before")
    @classmethod
    def ad_ok(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return _money(value, "Reklam gideri")

    @field_validator("return_rate_percent", mode="before")
    @classmethod
    def return_rate_ok(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return _rate(value, "İade oranı")

    @field_validator("return_cost_per_return", mode="before")
    @classmethod
    def return_cost_ok(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return _money(value, "İade başına gider")


class ProductCreate(_OptionalCostFields):
    model_config = ConfigDict(extra="forbid")

    name: str
    sku: str | None = None
    category: str | None = None
    marketplace: Marketplace
    purchase_cost: Decimal
    current_price: Decimal
    vat_rate: Decimal
    commission_rate: Decimal
    shipping_cost: Decimal = Decimal("0")
    packaging_cost: Decimal = Decimal("0")

    @field_validator("name", mode="before")
    @classmethod
    def name_ok(cls, value: object) -> str:
        text = _clean_text(value, "Ürün adı", 255, required=True)
        assert text is not None
        return text

    @field_validator("sku", mode="before")
    @classmethod
    def sku_ok(cls, value: object) -> str | None:
        return _clean_text(value, "Stok kodu", 100, required=False)

    @field_validator("category", mode="before")
    @classmethod
    def category_ok(cls, value: object) -> str | None:
        return _clean_text(value, "Kategori", 120, required=False)

    @field_validator("marketplace", mode="before")
    @classmethod
    def marketplace_ok(cls, value: object) -> Marketplace:
        return _marketplace(value)

    @field_validator("purchase_cost", mode="before")
    @classmethod
    def purchase_ok(cls, value: object) -> Decimal:
        return _money(value, "Alış maliyeti")

    @field_validator("current_price", mode="before")
    @classmethod
    def price_ok(cls, value: object) -> Decimal:
        return _money(value, "Satış fiyatı")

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


class ProductUpdate(_OptionalCostFields):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    sku: str | None = None
    category: str | None = None
    marketplace: Marketplace | None = None
    purchase_cost: Decimal | None = None
    current_price: Decimal | None = None
    vat_rate: Decimal | None = None
    commission_rate: Decimal | None = None
    shipping_cost: Decimal | None = None
    packaging_cost: Decimal | None = None

    @field_validator("name", mode="before")
    @classmethod
    def name_ok(cls, value: object) -> str | None:
        if value is None:
            return None
        return _clean_text(value, "Ürün adı", 255, required=True)

    @field_validator("sku", mode="before")
    @classmethod
    def sku_ok(cls, value: object) -> str | None:
        return _clean_text(value, "Stok kodu", 100, required=False)

    @field_validator("category", mode="before")
    @classmethod
    def category_ok(cls, value: object) -> str | None:
        return _clean_text(value, "Kategori", 120, required=False)

    @field_validator("marketplace", mode="before")
    @classmethod
    def marketplace_ok(cls, value: object) -> Marketplace | None:
        if value is None:
            return None
        return _marketplace(value)

    @field_validator("purchase_cost", mode="before")
    @classmethod
    def purchase_ok(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return _money(value, "Alış maliyeti")

    @field_validator("current_price", mode="before")
    @classmethod
    def price_ok(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return _money(value, "Satış fiyatı")

    @field_validator("shipping_cost", mode="before")
    @classmethod
    def shipping_ok(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return _money(value, "Kargo maliyeti")

    @field_validator("packaging_cost", mode="before")
    @classmethod
    def packaging_ok(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return _money(value, "Paketleme maliyeti")

    @field_validator("vat_rate", mode="before")
    @classmethod
    def vat_ok(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return _rate(value, "KDV oranı")

    @field_validator("commission_rate", mode="before")
    @classmethod
    def commission_ok(cls, value: object) -> Decimal | None:
        if value is None:
            return None
        return _rate(value, "Komisyon oranı")


class ProductFinanceSnapshot(BaseModel):
    """Kayıtlı fiyatla kâr motorunun canlı sonucu."""

    model_config = ConfigDict(extra="forbid")

    net_profit: Decimal = Field(max_digits=14, decimal_places=2)
    net_margin_percent: Decimal = Field(max_digits=18, decimal_places=2)
    profit_status: ProfitStatus
    profit_status_label: str
    breakeven_price: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    sku: str | None
    category: str | None
    marketplace: Marketplace
    purchase_cost: Decimal = Field(max_digits=12, decimal_places=2)
    current_price: Decimal = Field(max_digits=12, decimal_places=2)
    vat_rate: Decimal = Field(max_digits=5, decimal_places=2)
    commission_rate: Decimal = Field(max_digits=5, decimal_places=2)
    shipping_cost: Decimal = Field(max_digits=12, decimal_places=2)
    packaging_cost: Decimal = Field(max_digits=12, decimal_places=2)
    campaign_discount_percent: Decimal | None = Field(default=None, max_digits=5, decimal_places=2)
    ad_cost_per_unit: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    return_rate_percent: Decimal | None = Field(default=None, max_digits=5, decimal_places=2)
    return_cost_per_return: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    created_at: datetime
    # Satış fiyatı 0 ise kâr hesaplanamaz.
    finance: ProductFinanceSnapshot | None = None
    competitor_count: int = 0


class ProductImportIssue(BaseModel):
    """İçe aktarmada atlanan veya hatalı bulunan tek bir satır."""

    line: int
    name: str | None = None
    message: str


class ProductImportResponse(BaseModel):
    total_rows: int
    created: int
    skipped: list[ProductImportIssue]
    errors: list[ProductImportIssue]
