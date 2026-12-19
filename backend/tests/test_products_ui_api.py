from decimal import Decimal

from sqlalchemy import select
from test_analysis_api import PRODUCT, REVIEWS, _register, env  # noqa: F401

from app.models.competitor import ReviewBatch
from app.services.finance_engine import (
    CRITICAL_MARGIN_LIMIT,
    calculate_breakeven_price,
    calculate_unit_economics,
)

SIMULATE = {
    "sale_price": "349.90",
    "purchase_cost": "150.00",
    "vat_rate": "20",
    "commission_rate": "18",
    "shipping_cost": "35.00",
    "packaging_cost": "5.00",
}


def _product(env, headers, **overrides):
    res = env.client.post("/api/products", json={**PRODUCT, **overrides}, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


def _competitor(env, headers, product_id, reviews=REVIEWS):
    res = env.client.post(
        f"/api/products/{product_id}/competitors",
        json={"competitor_name": "Rakip Termos", "competitor_price": "329.90", "reviews": reviews},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return res.json()


def _simulate(env, headers, **overrides):
    res = env.client.post("/api/finance/simulate", json={**SIMULATE, **overrides}, headers=headers)
    assert res.status_code == 200, res.text
    return res.json()


def test_product_responses_carry_live_finance_from_engine(env):
    headers, _ = _register(env.client)
    created = _product(env, headers)
    eco = calculate_unit_economics(
        Decimal("349.90"), Decimal("150.00"), Decimal("20"), Decimal("18"), Decimal("35.00"), Decimal("5.00")
    )
    plan = calculate_breakeven_price(Decimal("150.00"), Decimal("20"), Decimal("18"), Decimal("35.00"), Decimal("5.00"))
    expected = {
        "net_profit": str(eco.net_profit),
        "net_margin_percent": str(eco.net_margin_percent),
        "profit_status": eco.profit_status.value,
        "profit_status_label": eco.profit_status_label,
        "breakeven_price": str(plan.floor.sale_price),
    }
    assert created["finance"] == expected
    assert created["competitor_count"] == 0

    listed = env.client.get("/api/products", headers=headers).json()
    assert listed[0]["finance"] == expected
    assert env.client.get(f"/api/products/{created['id']}", headers=headers).json()["finance"] == expected


def test_finance_follows_price_update_and_unpriced_has_none(env):
    headers, _ = _register(env.client)
    product = _product(env, headers)
    res = env.client.put(f"/api/products/{product['id']}", json={"current_price": "200.00"}, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["finance"]["profit_status"] == "LOSS"

    unpriced = _product(env, headers, name="Fiyatsız Ürün", current_price="0")
    assert unpriced["finance"] is None


def test_competitor_count_is_per_product_and_tenant(env):
    headers, _ = _register(env.client)
    first = _product(env, headers)
    second = _product(env, headers, name="İkinci Ürün")
    _competitor(env, headers, first["id"])
    _competitor(env, headers, first["id"], reviews=[])
    other_headers, _ = _register(env.client, "rakip@example.com")
    other = _product(env, other_headers)
    _competitor(env, other_headers, other["id"])

    counts = {item["id"]: item["competitor_count"] for item in env.client.get("/api/products", headers=headers).json()}
    assert counts == {first["id"]: 2, second["id"]: 0}
    assert env.client.get(f"/api/products/{first['id']}", headers=headers).json()["competitor_count"] == 2


def test_put_rejects_null_for_required_fields_with_clear_message(env):
    headers, _ = _register(env.client)
    product = _product(env, headers, sku="TRM-750")
    for field, label in [("purchase_cost", "Alış maliyeti"), ("name", "Ürün adı"), ("marketplace", "Pazaryeri")]:
        res = env.client.put(f"/api/products/{product['id']}", json={field: None}, headers=headers)
        assert res.status_code == 422, (field, res.text)
        assert res.json()["detail"] == f"{label} boş bırakılamaz."
    cleared = env.client.put(f"/api/products/{product['id']}", json={"sku": None, "category": None}, headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["sku"] is None and cleared.json()["category"] is None


def test_simulate_returns_lowest_price_reaching_critical_margin(env):
    headers, _ = _register(env.client)
    body = _simulate(env, headers)
    critical = Decimal(body["critical_margin_price"])
    assert body["critical_margin_note"] is None
    assert Decimal(body["breakeven_price"]) < critical < Decimal(body["recommended_price_15"])

    def margin(price: Decimal) -> Decimal:
        return calculate_unit_economics(
            price, Decimal("150.00"), Decimal("20"), Decimal("18"), Decimal("35.00"), Decimal("5.00")
        ).net_margin_percent

    assert margin(critical) >= CRITICAL_MARGIN_LIMIT
    assert margin(critical - Decimal("0.01")) < CRITICAL_MARGIN_LIMIT

    at_limit = _simulate(env, headers, sale_price=str(critical))
    assert at_limit["profit_status"] == "HEALTHY"
    below = _simulate(env, headers, sale_price=str(critical - Decimal("0.01")))
    assert below["profit_status"] == "CRITICAL_MARGIN"


def test_simulate_explains_when_critical_margin_is_impossible(env):
    headers, _ = _register(env.client)
    body = _simulate(env, headers, commission_rate="80")
    assert body["critical_margin_price"] is None
    assert body["critical_margin_note"]
    assert body["profit_status"] == "LOSS"


def test_simulate_requires_session_and_positive_price(env):
    assert env.client.post("/api/finance/simulate", json=SIMULATE).status_code == 401
    headers, _ = _register(env.client)
    res = env.client.post("/api/finance/simulate", json={**SIMULATE, "sale_price": "0"}, headers=headers)
    assert res.status_code == 422


def test_delete_competitor_removes_its_reviews(env):
    headers, _ = _register(env.client)
    product = _product(env, headers)
    kept = _competitor(env, headers, product["id"])
    removed = _competitor(env, headers, product["id"], reviews=["Kapak sızdırıyor, iade etmek zorunda kaldım."])

    res = env.client.delete(f"/api/products/{product['id']}/competitors/{removed['id']}", headers=headers)
    assert res.status_code == 204
    remaining = env.client.get(f"/api/products/{product['id']}/competitors", headers=headers).json()
    assert [item["id"] for item in remaining] == [kept["id"]]
    assert env.client.get(f"/api/products/{product['id']}", headers=headers).json()["competitor_count"] == 1
    with env.Session() as db:
        batches = db.scalars(select(ReviewBatch.competitor_product_id)).all()
    assert batches == [kept["id"]]

    again = env.client.delete(f"/api/products/{product['id']}/competitors/{removed['id']}", headers=headers)
    assert again.status_code == 404 and again.json()["detail"] == "Rakip bulunamadı."


def test_delete_competitor_is_tenant_and_product_scoped(env):
    headers, _ = _register(env.client)
    product = _product(env, headers)
    other_product = _product(env, headers, name="Başka Ürün")
    competitor = _competitor(env, headers, product["id"])

    wrong_product = env.client.delete(
        f"/api/products/{other_product['id']}/competitors/{competitor['id']}", headers=headers
    )
    assert wrong_product.status_code == 404

    intruder, _ = _register(env.client, "rakip@example.com")
    foreign = env.client.delete(f"/api/products/{product['id']}/competitors/{competitor['id']}", headers=intruder)
    assert foreign.status_code == 404 and foreign.json()["detail"] == "Ürün bulunamadı."
    assert len(env.client.get(f"/api/products/{product['id']}/competitors", headers=headers).json()) == 1
