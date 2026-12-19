"""Kâr motorunun kuruş doğruluğu.

Beklenen değerler motordan bağımsız olarak elle (ve aşağıdaki `_reference` ile)
hesaplanmıştır. Kural: satış ve alış KDV dahil; kargo, paketleme ve komisyon
faturası %20 KDV'li; her ara tutar kuruşa HALF_UP yuvarlanır.
"""

from decimal import ROUND_HALF_UP, Decimal
from itertools import product

import pytest

from app.services.finance_engine import (
    CRITICAL_MARGIN_LIMIT,
    ProfitStatus,
    calculate_breakeven_price,
    calculate_target_price,
    calculate_unit_economics,
    classify_profit,
)

D = Decimal
CENT = D("0.01")


def _r(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _reference(price, cost, vat, commission, shipping=D("0"), packaging=D("0")) -> dict[str, Decimal]:
    """Motorun formüllerini kullanmayan bağımsız muhasebe hesabı."""
    commission_amount = _r(price * commission / 100)
    commission_vat = _r(commission_amount * D("0.20"))
    sales_vat = _r(price * vat / (100 + vat))
    purchase_vat = _r(cost * vat / (100 + vat))
    shipping_vat = _r(shipping * 20 / 120)
    packaging_vat = _r(packaging * 20 / 120)
    net_vat = sales_vat - (purchase_vat + shipping_vat + packaging_vat + commission_vat)
    net_profit = price - cost - (commission_amount + commission_vat) - net_vat - shipping - packaging
    return {
        "commission_amount": commission_amount,
        "commission_vat": commission_vat,
        "sales_vat": sales_vat,
        "purchase_vat": purchase_vat,
        "net_vat": net_vat,
        "net_profit": net_profit,
        "net_margin_percent": _r(net_profit * 100 / price),
    }


# Elle hesaplanan üç senaryo: KDV %20, %1 ve %10.
HAND_CASES = [
    pytest.param(
        ("349.90", "150.00", "20", "18", "35.00", "5.00"),
        {
            "commission_amount": "62.98",  # 349,90 × %18 = 62,982
            "commission_vat": "12.60",  # 62,98 × %20 = 12,596
            "commission_total": "75.58",
            "sales_vat": "58.32",  # 349,90 × 20/120 = 58,3166
            "purchase_vat": "25.00",
            "shipping_vat": "5.83",
            "packaging_vat": "0.83",
            "input_vat": "44.26",
            "net_vat": "14.06",
            "net_profit": "70.26",  # 349,90 − 150 − 75,58 − 14,06 − 35 − 5
            "net_margin_percent": "20.08",
        },
        ProfitStatus.HEALTHY,
        {"floor": "242.35", "critical": "286.13", "m15": "314.56", "m25": "392.54"},
        id="kdv20-termos",
    ),
    pytest.param(
        ("100.00", "50.00", "1", "10", "0", "0"),
        {
            "commission_amount": "10.00",
            "commission_vat": "2.00",
            "commission_total": "12.00",
            "sales_vat": "0.99",  # 100 × 1/101 = 0,9901
            "purchase_vat": "0.50",  # 50 × 1/101 = 0,4950 → HALF_UP
            "shipping_vat": "0.00",
            "packaging_vat": "0.00",
            "input_vat": "2.50",
            "net_vat": "-1.51",  # devreden KDV kâra eklenir
            "net_profit": "39.51",
            "net_margin_percent": "39.51",
        },
        ProfitStatus.HEALTHY,
        {"floor": "55.61", "critical": "62.66", "m15": "66.88", "m25": "77.33"},
        id="kdv1-gida",
    ),
    pytest.param(
        ("250.00", "120.00", "10", "15", "30.00", "2.50"),
        {
            "commission_amount": "37.50",
            "commission_vat": "7.50",
            "commission_total": "45.00",
            "sales_vat": "22.73",  # 250 × 10/110 = 22,727
            "purchase_vat": "10.91",  # 120 × 10/110 = 10,909
            "shipping_vat": "5.00",
            "packaging_vat": "0.42",  # 2,50 × 20/120 = 0,4167
            "input_vat": "23.83",
            "net_vat": "-1.10",
            "net_profit": "53.60",
            "net_margin_percent": "21.44",
        },
        ProfitStatus.HEALTHY,
        {"floor": "179.39", "critical": "206.59", "m15": "223.54", "m25": "267.45"},
        id="kdv10-tekstil",
    ),
]


@pytest.mark.parametrize(("inputs", "expected", "status", "_prices"), HAND_CASES)
def test_hand_calculated_unit_economics(inputs, expected, status, _prices):
    eco = calculate_unit_economics(*map(D, inputs))
    for field, value in expected.items():
        assert getattr(eco, field) == D(value), field
    assert eco.profit_status is status


@pytest.mark.parametrize(("inputs", "_expected", "_status", "prices"), HAND_CASES)
def test_hand_calculated_floor_and_targets(inputs, _expected, _status, prices):
    costs = tuple(map(D, inputs[1:]))
    plan = calculate_breakeven_price(*costs)
    critical = calculate_target_price(*costs, target_margin=CRITICAL_MARGIN_LIMIT)
    assert plan.floor.sale_price == D(prices["floor"])
    assert critical.sale_price == D(prices["critical"])
    assert plan.margin_15.sale_price == D(prices["m15"])
    assert plan.margin_25.sale_price == D(prices["m25"])
    assert plan.floor.sale_price < critical.sale_price < plan.margin_15.sale_price < plan.margin_25.sale_price


GRID = list(
    product(
        ("1", "10", "20"),  # KDV
        ("0", "7.5", "18", "21.5"),  # komisyon
        ("0", "29.99", "54.90"),  # kargo
        ("0", "4.75"),  # paketleme
    )
)
PRICES = ("0.01", "9.99", "79.90", "249.95", "1299.90", "18499.99")


@pytest.mark.parametrize(("vat", "commission", "shipping", "packaging"), GRID)
def test_engine_matches_independent_reference(vat, commission, shipping, packaging):
    for price, cost in product(PRICES, ("0", "37.45", "612.30")):
        args = (D(price), D(cost), D(vat), D(commission), D(shipping), D(packaging))
        eco = calculate_unit_economics(*args)
        ref = _reference(*args)
        for field, value in ref.items():
            assert getattr(eco, field) == value, (args, field)
        # Muhasebe denklemi: her kalem kuruş, toplamlar birebir tutar.
        assert eco.commission_total == eco.commission_amount + eco.commission_vat
        assert eco.input_vat == eco.purchase_vat + eco.shipping_vat + eco.packaging_vat + eco.commission_vat
        assert eco.net_vat == eco.sales_vat - eco.input_vat
        assert eco.net_profit == (
            eco.sale_price - eco.purchase_cost - eco.commission_total - eco.net_vat
            - eco.shipping_cost - eco.packaging_cost
        )
        for field in ("net_profit", "net_margin_percent", "net_vat", "commission_total"):
            assert getattr(eco, field).as_tuple().exponent == -2, field
        assert eco.profit_status is classify_profit(eco.net_profit, eco.net_margin_percent)


def _meets(price: Decimal, costs: tuple[Decimal, ...], target: Decimal) -> bool:
    eco = calculate_unit_economics(price, *costs)
    return eco.net_profit >= 0 if target == 0 else eco.net_margin_percent >= target


@pytest.mark.parametrize(("vat", "commission", "shipping", "packaging"), GRID)
def test_floor_and_targets_are_stable_thresholds(vat, commission, shipping, packaging):
    """Önerilen fiyatın 1 kuruş altı hedefi kaçırır; kendisi ve üstündeki her kuruş tutturur.

    Kuruş yuvarlaması net kârı fiyatla tekdüze artırmaz; eşiğin hemen üstünde hedefi
    kaçıran tekil fiyatlar olabileceği için üst taraf 3 TL boyunca tek tek taranır.
    """
    for cost in ("0.01", "123.45", "1499.90"):
        costs = (D(cost), D(vat), D(commission), D(shipping), D(packaging))
        for target in (D("0"), CRITICAL_MARGIN_LIMIT, D("15"), D("25")):
            result = calculate_target_price(*costs, target_margin=target)
            price = result.sale_price
            assert price is not None and result.note is None, (costs, target)
            if price > CENT:
                assert not _meets(price - CENT, costs, target), (costs, target, price)
            for step in range(301):
                probe = price + CENT * step
                assert _meets(probe, costs, target), (costs, target, price, probe)


def test_breakeven_floor_has_no_loss_and_one_cent_below_loses():
    costs = (D("150.00"), D("20"), D("18"), D("35.00"), D("5.00"))
    floor = calculate_breakeven_price(*costs).floor.sale_price
    assert calculate_unit_economics(floor, *costs).net_profit >= 0
    below = calculate_unit_economics(floor - CENT, *costs)
    assert below.net_profit < 0 and below.profit_status is ProfitStatus.LOSS


def test_critical_margin_price_switches_status_exactly():
    costs = (D("150.00"), D("20"), D("18"), D("35.00"), D("5.00"))
    critical = calculate_target_price(*costs, target_margin=CRITICAL_MARGIN_LIMIT).sale_price
    at = calculate_unit_economics(critical, *costs)
    below = calculate_unit_economics(critical - CENT, *costs)
    assert at.net_margin_percent >= D("10.00") and at.profit_status is ProfitStatus.HEALTHY
    assert below.net_margin_percent < D("10.00") and below.profit_status is ProfitStatus.CRITICAL_MARGIN


@pytest.mark.parametrize(
    ("net_profit", "margin", "status"),
    [
        ("-0.01", "-0.01", ProfitStatus.LOSS),
        ("-250.00", "-75.00", ProfitStatus.LOSS),
        ("0.00", "0.00", ProfitStatus.CRITICAL_MARGIN),  # başabaş: zarar yok ama marj kritik
        ("0.01", "0.01", ProfitStatus.CRITICAL_MARGIN),
        ("9.99", "9.99", ProfitStatus.CRITICAL_MARGIN),
        ("10.00", "10.00", ProfitStatus.HEALTHY),  # sınır dahil sağlıklı
        ("50.00", "35.20", ProfitStatus.HEALTHY),
    ],
)
def test_classify_profit_boundaries(net_profit, margin, status):
    assert classify_profit(D(net_profit), D(margin)) is status


def test_half_up_rounding_not_bankers():
    # 0,50 × %1 = 0,005 → HALF_UP 0,01 (Python round() 0,00 verirdi).
    eco = calculate_unit_economics(D("0.50"), D("0"), D("0"), D("1"))
    assert eco.commission_amount == D("0.01")
    # 2,50 × %1 = 0,025 → 0,03 (bankacı yuvarlaması 0,02).
    assert calculate_unit_economics(D("2.50"), D("0"), D("0"), D("1")).commission_amount == D("0.03")


def test_no_float_drift_on_repeated_cents():
    # 0,10 + 0,20 ikili kayan noktada 0,30000000000000004 olur; Decimal'de kayma yok.
    eco = calculate_unit_economics(D("0.10") + D("0.20"), D("0"), D("0"), D("0"))
    assert eco.net_profit == D("0.30") and eco.net_margin_percent == D("100.00")


def test_zero_commission_and_zero_vat_is_simple_subtraction():
    eco = calculate_unit_economics(D("100.00"), D("60.00"), D("0"), D("0"), D("12.00"), D("3.00"))
    # Kargo ve paketlemenin %20 KDV'si indirilir: 12 + 3 = 15, içindeki KDV 2,50.
    assert eco.net_vat == D("-2.50")
    assert eco.net_profit == D("100.00") - D("60.00") - D("15.00") + D("2.50")


def test_loss_scenario_reports_negative_profit_and_loss_status():
    eco = calculate_unit_economics(D("199.90"), D("180.00"), D("20"), D("21.5"), D("45.00"), D("6.00"))
    ref = _reference(D("199.90"), D("180.00"), D("20"), D("21.5"), D("45.00"), D("6.00"))
    assert eco.net_profit == ref["net_profit"] < 0
    assert eco.profit_status is ProfitStatus.LOSS and eco.profit_status_label == "Zarar Ediyor"


def test_extreme_low_price_margin_is_exact_not_clamped():
    eco = calculate_unit_economics(D("0.01"), D("500.00"), D("20"), D("18"))
    assert eco.net_profit == D("-416.66")
    assert eco.net_margin_percent == D("-4166600.00")
    assert eco.profit_status is ProfitStatus.LOSS


def test_impossible_target_returns_none_with_note():
    # %90 komisyon + %20 KDV payı satışın tamamından fazlasını götürür.
    plan = calculate_breakeven_price(D("100"), D("20"), D("90"))
    for target in (plan.floor, plan.margin_15, plan.margin_25):
        assert target.sale_price is None and "imkânsız" in target.note


def test_target_above_reachable_margin_is_impossible_but_floor_exists():
    # Komisyon %60 + KDV payı %16,67: ulaşılabilir en yüksek marj %23,33.
    plan = calculate_breakeven_price(D("10"), D("20"), D("60"))
    assert plan.floor.sale_price is not None and plan.margin_15.sale_price is not None
    assert plan.margin_25.sale_price is None and "imkânsız" in plan.margin_25.note


def test_no_costs_floor_is_zero():
    plan = calculate_breakeven_price(D("0"), D("20"), D("18"))
    assert plan.floor.sale_price == D("0.00") and plan.floor.note
    assert plan.margin_15.sale_price is None and plan.margin_15.note


def test_high_value_product_keeps_cent_precision():
    costs = (D("845000.00"), D("20"), D("4.5"), D("1250.00"), D("0"))
    floor = calculate_breakeven_price(*costs).floor.sale_price
    assert calculate_unit_economics(floor, *costs).net_profit >= 0
    assert calculate_unit_economics(floor - CENT, *costs).net_profit < 0


def test_simulate_api_returns_exact_hand_values(api):
    headers, _ = api.register("kobi@example.com")
    res = api.client.post(
        "/api/finance/simulate",
        json={
            "sale_price": "349.90",
            "purchase_cost": "150.00",
            "vat_rate": "20",
            "commission_rate": "18",
            "shipping_cost": "35.00",
            "packaging_cost": "5.00",
        },
        headers=headers,
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["net_profit"] == "70.26" and body["net_margin_percent"] == "20.08"
    assert body["commission_total"] == "75.58" and body["net_vat"] == "14.06"
    assert body["breakeven_price"] == "242.35" and body["critical_margin_price"] == "286.13"
    assert body["recommended_price_15"] == "314.56" and body["recommended_price_25"] == "392.54"
    assert body["profit_status"] == "HEALTHY"


def test_extreme_low_price_does_not_break_screens(api):
    """Tek bir hatalı fiyat girişi ürün listesini ve genel bakışı kilitlememeli."""
    headers, _ = api.register("kobi@example.com")
    product = api.create_product(headers, current_price="0.01", purchase_cost="500.00", shipping_cost="0", packaging_cost="0")
    assert product["finance"]["net_margin_percent"] == "-4166600.00"
    assert product["finance"]["profit_status"] == "LOSS"
    assert api.client.get("/api/products", headers=headers).status_code == 200
    summary = api.client.get("/api/reports/dashboard-summary", headers=headers)
    assert summary.status_code == 200 and summary.json()["loss_count"] == 1
    simulate = api.client.post(
        "/api/finance/simulate",
        json={"sale_price": "0.01", "purchase_cost": "9999999999.99", "vat_rate": "0", "commission_rate": "0",
              "shipping_cost": "9999999999.99", "packaging_cost": "9999999999.99"},
        headers=headers,
    )
    assert simulate.status_code == 200, simulate.text


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"sale_price": D("0")}, "0'dan büyük"),
        ({"sale_price": D("-1")}, "negatif"),
        ({"purchase_cost": D("-0.01")}, "negatif"),
        ({"vat_rate": D("100.01")}, "0 ile 100"),
        ({"commission_rate": D("-1")}, "0 ile 100"),
        ({"shipping_cost": D("NaN")}, "geçerli bir sayı"),
        ({"packaging_cost": D("Infinity")}, "geçerli bir sayı"),
        ({"sale_price": 99.9}, "bir sayı olmalıdır"),  # float kabul edilmez
        ({"commission_rate": True}, "bir sayı olmalıdır"),
        ({"purchase_cost": D("10000000000.00")}, "çok yüksek"),
    ],
)
def test_invalid_inputs_raise_turkish_errors(kwargs, message):
    base = {
        "sale_price": D("100"),
        "purchase_cost": D("50"),
        "vat_rate": D("20"),
        "commission_rate": D("18"),
        "shipping_cost": D("0"),
        "packaging_cost": D("0"),
    }
    with pytest.raises(ValueError, match=message):
        calculate_unit_economics(**{**base, **kwargs})
