"""Kâr motoru. Yapay zekâ çağırmaz.

Satış fiyatı ve alış maliyeti KDV dahildir; ürün KDV oranı ikisine uygulanır.
Kargo, paketleme, reklam ve iade giderleri hizmet faturasıdır, KDV'si %20'dir ve
KDV dahil girilir. Komisyon oranı KDV hariç tutardır; fatura KDV'si ayrıca gösterilir,
indirilecek KDV'ye girer ve net kâra ikinci kez yüklenmez.

Kampanya indirimi liste fiyatından düşer: komisyon ve KDV müşterinin ödediği
(indirimli) tutar üzerinden hesaplanır. Taban fiyat ve hedef fiyatlar da aynı
kampanya ve giderlerle çözülür; böylece uygulanan fiyat her zaman zarar etmez.
"""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from enum import Enum

_CENT = Decimal("0.01")
_HUNDRED = Decimal("100")
_ONE = Decimal("1")
_MONEY_MAX = Decimal("9999999999.99")
# Net kârdaki beş yuvarlanan kalem (komisyon, satış/alış/kargo/paketleme KDV'si) toplamda
# en fazla 2,5 kuruş sapar; doğrusal kâr bu payın üstündeyse hedef her fiyatta tutar.
_ROUNDING_SLACK = Decimal("0.05")
# Hedef, ulaşılabilir en yüksek marja çok yakınsa güvenli fiyattan inilecek yol uzar;
# tarama sınırında kalan fiyat yine güvenlidir, yalnızca en düşük olmayabilir.
_MAX_SCAN_STEPS = 5_000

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
    # Müşterinin ödediği tutar (kampanya sonrası). Komisyon ve KDV bunun üzerinden hesaplanır.
    paid_price: Decimal
    campaign_discount_percent: Decimal
    ad_cost: Decimal
    return_cost: Decimal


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
    campaign_discount: Decimal = Decimal("0")
    ad_cost: Decimal = Decimal("0")
    return_cost: Decimal = Decimal("0")

    @property
    def total(self) -> Decimal:
        return (
            self.purchase_cost
            + self.shipping_cost
            + self.packaging_cost
            + self.ad_cost
            + self.return_cost
        )

    @property
    def keep(self) -> Decimal:
        """Kampanya sonrası ödenen tutarın liste fiyatına oranı (1 = indirim yok)."""
        return _ONE - self.campaign_discount / _HUNDRED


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
    *,
    campaign_discount_percent: Decimal = Decimal("0"),
    ad_cost: Decimal = Decimal("0"),
    return_cost: Decimal = Decimal("0"),
) -> _Costs:
    discount = _rate(campaign_discount_percent, "Kampanya indirimi")
    if discount >= _HUNDRED:
        raise ValueError("Kampanya indirimi %100'den küçük olmalıdır.")
    return _Costs(
        purchase_cost=_money(purchase_cost, "Alış maliyeti"),
        vat_rate=_rate(vat_rate, "KDV oranı"),
        commission_rate=_rate(commission_rate, "Komisyon oranı"),
        shipping_cost=_money(shipping_cost, "Kargo maliyeti"),
        packaging_cost=_money(packaging_cost, "Paketleme maliyeti"),
        campaign_discount=discount,
        ad_cost=_money(ad_cost, "Reklam gideri"),
        return_cost=_money(return_cost, "Beklenen iade gideri"),
    )


def expected_return_cost(return_rate_percent: Decimal, cost_per_return: Decimal) -> Decimal:
    """Adet başına beklenen iade gideri: iade oranı × iade başına gider."""
    rate = _rate(return_rate_percent, "İade oranı")
    cost = _money(cost_per_return, "İade başına gider")
    return _q(cost * rate / _HUNDRED)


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
    """Liste fiyatı P için net kâr = slope × P − fixed.

    Ödenen tutar P × keep olduğundan kampanya eğimi keep ile çarpılır.
    """
    product_share = _vat_share(costs.vat_rate)
    service_share = _vat_share(SERVICE_VAT_RATE)
    commission_ratio = costs.commission_rate / _HUNDRED
    slope = costs.keep * (_ONE - commission_ratio - product_share)
    fixed = (
        costs.purchase_cost * (_ONE - product_share)
        + (costs.shipping_cost + costs.packaging_cost + costs.ad_cost + costs.return_cost)
        * (_ONE - service_share)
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
    *,
    campaign_discount_percent: Decimal = Decimal("0"),
    ad_cost: Decimal = Decimal("0"),
    return_cost: Decimal = Decimal("0"),
) -> UnitEconomics:
    price = _money(sale_price, "Satış fiyatı")
    if price <= 0:
        raise ValueError("Satış fiyatı 0'dan büyük olmalıdır.")
    costs = _costs(
        purchase_cost,
        vat_rate,
        commission_rate,
        shipping_cost,
        packaging_cost,
        campaign_discount_percent=campaign_discount_percent,
        ad_cost=ad_cost,
        return_cost=return_cost,
    )
    paid = _q(price * costs.keep)
    if paid <= 0:
        raise ValueError("Kampanya indirimi sonrası satış fiyatı 0,00 TL olamaz. İndirim oranını düşürün.")

    commission_amount = _commission(paid, costs.commission_rate)
    commission_vat = _q(commission_amount * SERVICE_VAT_RATE / _HUNDRED)
    commission_total = _q(commission_amount + commission_vat)
    sales_vat = _included_vat(paid, costs.vat_rate)
    purchase_vat = _included_vat(costs.purchase_cost, costs.vat_rate)
    shipping_vat = _included_vat(costs.shipping_cost, SERVICE_VAT_RATE)
    packaging_vat = _included_vat(costs.packaging_cost, SERVICE_VAT_RATE)
    service_vat = _included_vat(costs.ad_cost + costs.return_cost, SERVICE_VAT_RATE)
    input_vat = _q(purchase_vat + shipping_vat + packaging_vat + commission_vat + service_vat)
    net_vat = _q(sales_vat - input_vat)
    net_profit = _q(
        paid
        - costs.purchase_cost
        - commission_total
        - net_vat
        - costs.shipping_cost
        - costs.packaging_cost
        - costs.ad_cost
        - costs.return_cost
    )
    net_margin_percent = _q(net_profit * _HUNDRED / paid)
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
        paid_price=paid,
        campaign_discount_percent=costs.campaign_discount,
        ad_cost=costs.ad_cost,
        return_cost=costs.return_cost,
    )


def _economics(price: Decimal, costs: _Costs) -> UnitEconomics:
    return calculate_unit_economics(
        price,
        costs.purchase_cost,
        costs.vat_rate,
        costs.commission_rate,
        costs.shipping_cost,
        costs.packaging_cost,
        campaign_discount_percent=costs.campaign_discount,
        ad_cost=costs.ad_cost,
        return_cost=costs.return_cost,
    )


def _meets(price: Decimal, target_margin: Decimal, costs: _Costs) -> bool:
    eco = _economics(price, costs)
    if target_margin == 0:
        return eco.net_profit >= 0
    return eco.net_margin_percent >= target_margin


def _lowest_price(
    exact: Decimal, denominator: Decimal, target_margin: Decimal, costs: _Costs
) -> Decimal | None:
    """Kendisi ve üzerindeki her kuruşta hedefi sağlayan en düşük liste fiyatı.

    Kuruş yuvarlaması net kârı fiyatla tekdüze artırmaz; eşiğin hemen üstünde hedefi
    kaçıran tekil fiyatlar olabilir. Bu yüzden kesin güvenli bir fiyattan aşağı inilir
    ve hedefi kaçıran ilk kuruşta durulur.
    """
    if exact > _MONEY_MAX:
        return None
    safe = exact + _ROUNDING_SLACK / denominator
    if safe >= _MONEY_MAX:
        price = _MONEY_MAX
        if not _meets(price, target_margin, costs):
            return None
    else:
        price = max(_CENT, safe.quantize(_CENT, rounding=ROUND_CEILING))
    for _ in range(_MAX_SCAN_STEPS):
        lower = price - _CENT
        if lower < _CENT or not _meets(lower, target_margin, costs):
            break
        price = lower
    return price


def _target_price(costs: _Costs, target_margin: Decimal) -> MarginTarget:
    slope, fixed = _profit_line(costs)
    margin_ratio = target_margin / _HUNDRED
    # Marj ödenen tutar üzerinden ölçülür: kâr = m × keep × P.
    margin_term = margin_ratio * costs.keep
    denominator = slope - margin_term

    if costs.total == 0:
        if slope < margin_term:
            return MarginTarget(target_margin, None, _NOTE_IMPOSSIBLE)
        if target_margin == 0 and slope == 0:
            return MarginTarget(target_margin, Decimal("0.00"), _NOTE_ALWAYS_ZERO)
        if target_margin == 0:
            return MarginTarget(target_margin, Decimal("0.00"), _NOTE_ZERO_FLOOR)
        return MarginTarget(target_margin, None, _NOTE_ANY_PRICE)

    if denominator <= 0:
        return MarginTarget(target_margin, None, _NOTE_IMPOSSIBLE)

    exact = fixed / denominator
    price = _lowest_price(exact, denominator, target_margin, costs)
    if price is None:
        return MarginTarget(target_margin, None, _NOTE_TOO_HIGH)
    return MarginTarget(target_margin, price, None)


def calculate_unit_price(price: Decimal, quantity: Decimal, per: Decimal = _ONE) -> Decimal:
    """`per` birim miktar başına fiyat (ör. 1000 ml için litre fiyatı)."""
    amount = _money(price, "Fiyat")
    qty = _decimal(quantity, "Miktar")
    unit = _decimal(per, "Birim")
    if qty <= 0 or unit <= 0:
        raise ValueError("Miktar 0'dan büyük olmalıdır.")
    return _q(amount * unit / qty)


def percent_difference(base: Decimal, other: Decimal) -> Decimal:
    """`other` değerinin `base` değerine göre yüzde farkı; pozitifse `other` daha pahalı."""
    reference = _decimal(base, "Karşılaştırma değeri")
    value = _decimal(other, "Değer")
    if reference <= 0:
        raise ValueError("Karşılaştırma değeri 0'dan büyük olmalıdır.")
    return _q((value - reference) * _HUNDRED / reference)


def share_percent(part: int, whole: int) -> Decimal:
    """`part` adedinin `whole` içindeki yüzde payı, tek ondalık; `whole` 0 ise 0.0."""
    for value, label in ((part, "Parça"), (whole, "Toplam")):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{label} negatif olmayan tam sayı olmalıdır.")
    if part > whole:
        raise ValueError("Parça toplamdan büyük olamaz.")
    if whole == 0:
        return Decimal("0.0")
    return (Decimal(part) * _HUNDRED / Decimal(whole)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def average_amount(values: list[Decimal]) -> Decimal:
    """Tutarların kuruşa yuvarlanmış ortalaması."""
    amounts = [_money(value, "Tutar") for value in values]
    if not amounts:
        raise ValueError("Ortalama için en az bir tutar gerekir.")
    return _q(sum(amounts, Decimal(0)) / Decimal(len(amounts)))


def apply_discount(price: Decimal, percent: Decimal) -> Decimal:
    """`price` üzerine `percent` yüzde indirim uygulanmış fiyat."""
    amount = _money(price, "Fiyat")
    rate = _rate(percent, "İndirim oranı")
    return _q(amount * (_HUNDRED - rate) / _HUNDRED)


def max_safe_discount_percent(current_price: Decimal, min_price: Decimal) -> Decimal:
    """`min_price` altına inmeden verilebilecek en yüksek tam sayı indirim yüzdesi."""
    price = _money(current_price, "Satış fiyatı")
    limit = _money(min_price, "Alt fiyat sınırı")
    if price <= 0 or limit >= price:
        return Decimal("0")
    return ((price - limit) * _HUNDRED / price).to_integral_value(rounding=ROUND_FLOOR)


def calculate_target_price(
    purchase_cost: Decimal,
    vat_rate: Decimal,
    commission_rate: Decimal,
    shipping_cost: Decimal = Decimal("0"),
    packaging_cost: Decimal = Decimal("0"),
    *,
    target_margin: Decimal,
    campaign_discount_percent: Decimal = Decimal("0"),
    ad_cost: Decimal = Decimal("0"),
    return_cost: Decimal = Decimal("0"),
) -> MarginTarget:
    """Net kâr marjı `target_margin` yüzdesine ulaşan en düşük liste fiyatı."""
    costs = _costs(
        purchase_cost,
        vat_rate,
        commission_rate,
        shipping_cost,
        packaging_cost,
        campaign_discount_percent=campaign_discount_percent,
        ad_cost=ad_cost,
        return_cost=return_cost,
    )
    return _target_price(costs, _rate(target_margin, "Hedef kâr oranı"))


def calculate_breakeven_price(
    purchase_cost: Decimal,
    vat_rate: Decimal,
    commission_rate: Decimal,
    shipping_cost: Decimal = Decimal("0"),
    packaging_cost: Decimal = Decimal("0"),
    *,
    campaign_discount_percent: Decimal = Decimal("0"),
    ad_cost: Decimal = Decimal("0"),
    return_cost: Decimal = Decimal("0"),
) -> BreakEvenPlan:
    costs = _costs(
        purchase_cost,
        vat_rate,
        commission_rate,
        shipping_cost,
        packaging_cost,
        campaign_discount_percent=campaign_discount_percent,
        ad_cost=ad_cost,
        return_cost=return_cost,
    )
    return BreakEvenPlan(
        floor=_target_price(costs, Decimal("0.00")),
        margin_15=_target_price(costs, TARGET_MARGIN_15),
        margin_25=_target_price(costs, TARGET_MARGIN_25),
    )
