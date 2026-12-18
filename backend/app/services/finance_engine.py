"""Kâr motoru. Yapay zekâ çağırmaz.

Satış fiyatı ve alış maliyeti KDV dahildir; ürün KDV oranı ikisine uygulanır.
Kargo ve paketleme hizmet faturasıdır, KDV'si %20'dir. Komisyon oranı KDV hariç
tutardır; fatura KDV'si ayrıca gösterilir, indirilecek KDV'ye girer ve net kâra
ikinci kez yüklenmez.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

_CENT = Decimal("0.01")
_HUNDRED = Decimal("100")
_ONE = Decimal("1")
_MONEY_MAX = Decimal("9999999999.99")
_MAX_CENTS = 999_999_999_999

CRITICAL_MARGIN_LIMIT = Decimal("10.00")
TARGET_MARGIN_15 = Decimal("15.00")
TARGET_MARGIN_25 = Decimal("25.00")
SERVICE_VAT_RATE = Decimal("20.00")

_NOTE_IMPOSSIBLE = "Komisyon ve KDV payı bu kâr oranına ulaşmayı imkânsız kılıyor."
_NOTE_ANY_PRICE = (
    "Alış, kargo ve paketleme gideri olmadığı için bu kâr oranı her satış fiyatında aynıdır."
)
_NOTE_ZERO_FLOOR = "Alış, kargo ve paketleme gideri yok. Zarar etmeme sınırı 0,00 TL."
_NOTE_ALWAYS_ZERO = "Gider yok ve kesintiler satışın tamamını götürüyor. Net kâr her fiyatta 0,00 TL."
_NOTE_TOO_HIGH = "Bu kâr oranı için gereken satış fiyatı sistem sınırını aşıyor."


class ProfitStatus(str, Enum):
    LOSS = "LOSS"
    CRITICAL_MARGIN = "CRITICAL_MARGIN"
    HEALTHY = "HEALTHY"


_STATUS_LABELS = {
    ProfitStatus.LOSS: "Zarar Ediyor",
    ProfitStatus.CRITICAL_MARGIN: "Kritik Marj Uyarısı",
    ProfitStatus.HEALTHY: "Kârlı",
}


@dataclass(frozen=True)
class UnitEconomics:
    sale_price: Decimal
    purchase_cost: Decimal
    commission_amount: Decimal
    commission_vat: Decimal
    commission_total: Decimal
    sales_vat: Decimal
    purchase_vat: Decimal
    shipping_vat: Decimal
    packaging_vat: Decimal
    input_vat: Decimal
    net_vat: Decimal
    shipping_cost: Decimal
    packaging_cost: Decimal
    net_profit: Decimal
    net_margin_percent: Decimal
    profit_status: ProfitStatus
    profit_status_label: str


@dataclass(frozen=True)
class MarginTarget:
    target_margin_percent: Decimal
    sale_price: Decimal | None
    note: str | None = None


@dataclass(frozen=True)
class BreakEvenPlan:
    floor: MarginTarget
    margin_15: MarginTarget
    margin_25: MarginTarget


@dataclass(frozen=True)
class _Costs:
    purchase_cost: Decimal
    vat_rate: Decimal
    commission_rate: Decimal
    shipping_cost: Decimal
    packaging_cost: Decimal

    @property
    def total(self) -> Decimal:
        return self.purchase_cost + self.shipping_cost + self.packaging_cost


def _q(amount: Decimal) -> Decimal:
    result = amount.quantize(_CENT, rounding=ROUND_HALF_UP)
    if result == 0:
        return Decimal("0.00")
    return result


def _decimal(value: Decimal, label: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal):
        raise ValueError(f"{label} bir sayı olmalıdır.")
    if not value.is_finite():
        raise ValueError(f"{label} geçerli bir sayı olmalıdır.")
    return value


def _money(value: Decimal, label: str) -> Decimal:
    amount = _q(_decimal(value, label))
    if amount < 0:
        raise ValueError(f"{label} negatif olamaz.")
    if amount > _MONEY_MAX:
        raise ValueError(f"{label} çok yüksek. En fazla 9.999.999.999,99 olabilir.")
    return amount


def _rate(value: Decimal, label: str) -> Decimal:
    amount = _q(_decimal(value, label))
    if amount < 0 or amount > _HUNDRED:
        raise ValueError(f"{label} 0 ile 100 arasında olmalıdır.")
    return amount


def _costs(
    purchase_cost: Decimal,
    vat_rate: Decimal,
    commission_rate: Decimal,
    shipping_cost: Decimal,
    packaging_cost: Decimal,
) -> _Costs:
    return _Costs(
        purchase_cost=_money(purchase_cost, "Alış maliyeti"),
        vat_rate=_rate(vat_rate, "KDV oranı"),
        commission_rate=_rate(commission_rate, "Komisyon oranı"),
        shipping_cost=_money(shipping_cost, "Kargo maliyeti"),
        packaging_cost=_money(packaging_cost, "Paketleme maliyeti"),
    )


def _included_vat(amount: Decimal, vat_rate: Decimal) -> Decimal:
    if amount == 0 or vat_rate == 0:
        return Decimal("0.00")
    return _q(amount * vat_rate / (_HUNDRED + vat_rate))


def _commission(sale_price: Decimal, commission_rate: Decimal) -> Decimal:
    if sale_price == 0 or commission_rate == 0:
        return Decimal("0.00")
    return _q(sale_price * commission_rate / _HUNDRED)


def _vat_share(vat_rate: Decimal) -> Decimal:
    if vat_rate == 0:
        return Decimal(0)
    ratio = vat_rate / _HUNDRED
    return ratio / (_ONE + ratio)


def _profit_line(costs: _Costs) -> tuple[Decimal, Decimal]:
    """Satış fiyatının kâra katkısı ve KDV hariç sabit gider yükü."""
    product_share = _vat_share(costs.vat_rate)
    service_share = _vat_share(SERVICE_VAT_RATE)
    commission_ratio = costs.commission_rate / _HUNDRED
    slope = _ONE - commission_ratio - product_share
    fixed = (
        costs.purchase_cost * (_ONE - product_share)
        + costs.shipping_cost * (_ONE - service_share)
        + costs.packaging_cost * (_ONE - service_share)
    )
    return slope, fixed


def classify_profit(net_profit: Decimal, net_margin_percent: Decimal) -> ProfitStatus:
    if net_profit < 0:
        return ProfitStatus.LOSS
    if net_margin_percent < CRITICAL_MARGIN_LIMIT:
        return ProfitStatus.CRITICAL_MARGIN
    return ProfitStatus.HEALTHY


def calculate_unit_economics(
    sale_price: Decimal,
    purchase_cost: Decimal,
    vat_rate: Decimal,
    commission_rate: Decimal,
    shipping_cost: Decimal = Decimal("0"),
    packaging_cost: Decimal = Decimal("0"),
) -> UnitEconomics:
    price = _money(sale_price, "Satış fiyatı")
    if price <= 0:
        raise ValueError("Satış fiyatı 0'dan büyük olmalıdır.")
    costs = _costs(purchase_cost, vat_rate, commission_rate, shipping_cost, packaging_cost)

    commission_amount = _commission(price, costs.commission_rate)
    commission_vat = _q(commission_amount * SERVICE_VAT_RATE / _HUNDRED)
    commission_total = _q(commission_amount + commission_vat)
    sales_vat = _included_vat(price, costs.vat_rate)
    purchase_vat = _included_vat(costs.purchase_cost, costs.vat_rate)
    shipping_vat = _included_vat(costs.shipping_cost, SERVICE_VAT_RATE)
    packaging_vat = _included_vat(costs.packaging_cost, SERVICE_VAT_RATE)
    input_vat = _q(purchase_vat + shipping_vat + packaging_vat + commission_vat)
    net_vat = _q(sales_vat - input_vat)
    net_profit = _q(
        price
        - costs.purchase_cost
        - commission_total
        - net_vat
        - costs.shipping_cost
        - costs.packaging_cost
    )
    net_margin_percent = _q(net_profit * _HUNDRED / price)
    status = classify_profit(net_profit, net_margin_percent)
    return UnitEconomics(
        sale_price=price,
        purchase_cost=costs.purchase_cost,
        commission_amount=commission_amount,
        commission_vat=commission_vat,
        commission_total=commission_total,
        sales_vat=sales_vat,
        purchase_vat=purchase_vat,
        shipping_vat=shipping_vat,
        packaging_vat=packaging_vat,
        input_vat=input_vat,
        net_vat=net_vat,
        shipping_cost=costs.shipping_cost,
        packaging_cost=costs.packaging_cost,
        net_profit=net_profit,
        net_margin_percent=net_margin_percent,
        profit_status=status,
        profit_status_label=_STATUS_LABELS[status],
    )


def _to_cents(amount: Decimal) -> int:
    return int(_q(amount) * 100)


def _from_cents(cents: int) -> Decimal:
    return _q(Decimal(cents) / _HUNDRED)


def _meets(price: Decimal, target_margin: Decimal, costs: _Costs) -> bool:
    eco = calculate_unit_economics(
        price,
        costs.purchase_cost,
        costs.vat_rate,
        costs.commission_rate,
        costs.shipping_cost,
        costs.packaging_cost,
    )
    if target_margin == 0:
        return eco.net_profit >= 0
    return eco.net_margin_percent >= target_margin


def _lowest_price(exact: Decimal, target_margin: Decimal, costs: _Costs) -> Decimal | None:
    if exact > _MONEY_MAX:
        return None
    guess = _q(exact)
    if guess < _CENT:
        guess = _CENT
    if guess > _MONEY_MAX:
        return None

    if _meets(guess, target_margin, costs):
        lo = 1
        hi = _to_cents(guess)
    else:
        span = _CENT
        hi_price = guess
        found = False
        for _ in range(48):
            hi_price = _q(min(_MONEY_MAX, guess + span))
            if _meets(hi_price, target_margin, costs):
                found = True
                break
            if hi_price >= _MONEY_MAX:
                return None
            span *= 2
        if not found:
            return None
        lo = _to_cents(guess) + 1
        hi = _to_cents(hi_price)

    best = hi
    while lo <= hi:
        mid = (lo + hi) // 2
        if _meets(_from_cents(mid), target_margin, costs):
            best = mid
            hi = mid - 1
        else:
            lo = mid + 1
    if best < 1 or best > _MAX_CENTS:
        return None
    price = _from_cents(best)
    # Kuruş yuvarlaması kârı bir-iki adım oynatabilir; taban, koşulu sağlayan en düşük fiyattır.
    for _ in range(500):
        lower = price - _CENT
        if lower < _CENT or not _meets(lower, target_margin, costs):
            break
        price = lower
    return price


def _target_price(costs: _Costs, target_margin: Decimal) -> MarginTarget:
    slope, fixed = _profit_line(costs)
    margin_ratio = target_margin / _HUNDRED
    denominator = slope - margin_ratio

    if costs.total == 0:
        if slope < margin_ratio:
            return MarginTarget(target_margin, None, _NOTE_IMPOSSIBLE)
        if target_margin == 0 and slope == 0:
            return MarginTarget(target_margin, Decimal("0.00"), _NOTE_ALWAYS_ZERO)
        if target_margin == 0:
            return MarginTarget(target_margin, Decimal("0.00"), _NOTE_ZERO_FLOOR)
        return MarginTarget(target_margin, None, _NOTE_ANY_PRICE)

    if denominator <= 0:
        return MarginTarget(target_margin, None, _NOTE_IMPOSSIBLE)

    exact = fixed / denominator
    price = _lowest_price(exact, target_margin, costs)
    if price is None:
        return MarginTarget(target_margin, None, _NOTE_TOO_HIGH)
    return MarginTarget(target_margin, price, None)


def calculate_breakeven_price(
    purchase_cost: Decimal,
    vat_rate: Decimal,
    commission_rate: Decimal,
    shipping_cost: Decimal = Decimal("0"),
    packaging_cost: Decimal = Decimal("0"),
) -> BreakEvenPlan:
    costs = _costs(purchase_cost, vat_rate, commission_rate, shipping_cost, packaging_cost)
    return BreakEvenPlan(
        floor=_target_price(costs, Decimal("0.00")),
        margin_15=_target_price(costs, TARGET_MARGIN_15),
        margin_25=_target_price(costs, TARGET_MARGIN_25),
    )
