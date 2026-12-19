"""Oturum (401), kiracı izolasyonu (404) ve Freemium kota sınırı (403)."""

import base64
import json
import re
from datetime import timedelta

import pytest
from fastapi.routing import APIRoute
from jose import jwt
from sqlalchemy import func, select

from app.api import deps
from app.core.security import create_access_token
from app.main import app
from app.models.analysis import AnalysisReport
from app.models.competitor import CompetitorProduct, ReviewBatch
from app.models.product import Product
from app.models.user import PlanType, User
from app.services import marketplace_discovery

TEST_PASSWORD = "GucluSifre123"
PUBLIC_PATHS = {"/api/health", "/api/auth/register", "/api/auth/login"}
SESSION_ERROR = "Oturumunuz geçersiz veya süresi dolmuş. Lütfen tekrar giriş yapın."


def _protected_routes() -> list[tuple[str, str]]:
    """Uygulamadaki tüm /api uç noktaları; yeni eklenen her uç nokta otomatik denetlenir."""
    found = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api"):
            continue
        if route.path in PUBLIC_PATHS:
            continue
        path = re.sub(r"\{[^}]+\}", "1", route.path)
        found.extend((method, path) for method in sorted(route.methods))
    return sorted(found)


PROTECTED = _protected_routes()


def test_route_inventory_is_not_empty():
    assert len(PROTECTED) >= 17
    assert ("POST", "/api/analysis/run/1") in PROTECTED
    assert ("GET", "/api/reports/export/1/csv") in PROTECTED


# ---------------------------------------------------------------- 401


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_every_protected_route_requires_token(api, method, path):
    res = api.client.request(method, path, json={})
    assert res.status_code == 401, (method, path, res.text)
    assert res.json()["detail"] == SESSION_ERROR
    assert res.headers["WWW-Authenticate"] == "Bearer"


def _b64(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def _bad_tokens(user_id: int) -> dict[str, str]:
    future = 4_102_444_800  # 2100-01-01
    return {
        "bozuk": "bu-bir-jeton-degil",
        "süresi_dolmuş": create_access_token(str(user_id), timedelta(minutes=-1)),
        "yanlış_anahtar": jwt.encode({"sub": str(user_id), "exp": future}, "baska-anahtar", algorithm="HS256"),
        "imzasız_alg_none": f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64({'sub': str(user_id), 'exp': future})}.",
        "sayısal_olmayan_sub": create_access_token("admin"),
        "olmayan_kullanıcı": create_access_token("999999"),
        "imzası_kurcalanmış": create_access_token(str(user_id))[:-2] + "xx",
    }


@pytest.mark.parametrize(
    "kind",
    ["bozuk", "süresi_dolmuş", "yanlış_anahtar", "imzasız_alg_none", "sayısal_olmayan_sub", "olmayan_kullanıcı", "imzası_kurcalanmış"],
)
def test_invalid_tokens_are_rejected(api, kind):
    _headers, user_id = api.register("kobi@example.com")
    token = _bad_tokens(user_id)[kind]
    for path in ("/api/auth/me", "/api/products", "/api/reports/dashboard-summary"):
        res = api.client.get(path, headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 401, (kind, path)
        assert res.json()["detail"] == SESSION_ERROR


def test_token_of_deleted_user_is_rejected(api):
    headers, user_id = api.register("kobi@example.com")
    with api.Session() as db:
        db.delete(db.get(User, user_id))
        db.commit()
    assert api.client.get("/api/auth/me", headers=headers).status_code == 401


def test_non_bearer_scheme_is_rejected(api):
    headers, _ = api.register("kobi@example.com")
    token = headers["Authorization"].removeprefix("Bearer ")
    assert api.client.get("/api/products", headers={"Authorization": f"Basic {token}"}).status_code == 401
    assert api.client.get("/api/products", headers={"Authorization": token}).status_code == 401


def test_login_does_not_reveal_whether_email_exists(api):
    api.register("kobi@example.com")
    wrong_password = api.client.post("/api/auth/login", json={"email": "kobi@example.com", "password": "YanlisSifre99"})
    unknown_email = api.client.post("/api/auth/login", json={"email": "yok@example.com", "password": TEST_PASSWORD})
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_password_is_hashed_and_never_returned(api):
    res = api.client.post(
        "/api/auth/register",
        json={"email": "kobi@example.com", "password": TEST_PASSWORD, "company_name": "Demo Ticaret"},
    )
    assert TEST_PASSWORD not in res.text and "hashed_password" not in res.text
    with api.Session() as db:
        stored = db.scalar(select(User.hashed_password))
    assert stored != TEST_PASSWORD and stored.startswith("$2")


# ---------------------------------------------------------------- 404 (kiracı izolasyonu)


@pytest.fixture
def tenants(api, monkeypatch):
    """A firması ürün, rakip ve rapor sahibi; B firması A'nın kayıtlarına ulaşmaya çalışır."""
    a_headers, a_id = api.register("firma-a@example.com")
    b_headers, b_id = api.register("firma-b@example.com")
    product = api.create_product(a_headers)
    competitor = api.add_competitor(a_headers, product["id"])
    run = api.client.post(f"/api/analysis/run/{product['id']}", headers=a_headers)
    assert run.status_code == 200, run.text
    b_product = api.create_product(b_headers, name="B Firması Kendi Ürünü 1 lt")

    def _no_discovery(**_kwargs):
        raise AssertionError("Başka firmanın ürünü için pazaryeri taraması başlatıldı.")

    monkeypatch.setattr(marketplace_discovery, "discover_competitors", _no_discovery)
    api.fake.calls.clear()
    return {
        "a": a_headers,
        "a_id": a_id,
        "b": b_headers,
        "b_id": b_id,
        "product_id": product["id"],
        "competitor_id": competitor["id"],
        "report_id": run.json()["report_id"],
        "b_product_id": b_product["id"],
    }


FOREIGN_REQUESTS = [
    ("GET", "/api/products/{product_id}", None),
    ("PUT", "/api/products/{product_id}", {"current_price": "1.00"}),
    ("DELETE", "/api/products/{product_id}", None),
    ("GET", "/api/products/{product_id}/competitors", None),
    ("POST", "/api/products/{product_id}/competitors", {"competitor_name": "Sızma Denemesi", "competitor_price": "10.00"}),
    ("POST", "/api/products/{product_id}/competitors/discover", {}),
    ("DELETE", "/api/products/{product_id}/competitors/{competitor_id}", None),
    # Kendi ürün kimliğiyle başkasının rakibini silme denemesi.
    ("DELETE", "/api/products/{b_product_id}/competitors/{competitor_id}", None),
    ("POST", "/api/analysis/run/{product_id}", None),
    ("GET", "/api/reports/{report_id}", None),
    ("GET", "/api/reports/export/{report_id}/csv", None),
]


@pytest.mark.parametrize(("method", "template", "body"), FOREIGN_REQUESTS)
def test_other_tenant_gets_404_and_data_is_untouched(api, tenants, method, template, body):
    path = template.format(**tenants)
    res = api.client.request(method, path, json=body, headers=tenants["b"])
    assert res.status_code == 404, (method, path, res.text)
    # Yanıt yalnızca "bulunamadı" der; A'nın verisinden hiçbir şey içermez.
    assert "Termos" not in res.text and "349" not in res.text
    assert api.fake.calls == []

    with api.Session() as db:
        product = db.get(Product, tenants["product_id"])
        assert product is not None and str(product.current_price) == "349.90"
        assert db.get(CompetitorProduct, tenants["competitor_id"]) is not None
        assert db.get(AnalysisReport, tenants["report_id"]) is not None
        assert db.scalar(select(func.count(CompetitorProduct.id)).where(CompetitorProduct.user_id == tenants["b_id"])) == 0
        assert db.get(User, tenants["b_id"]).monthly_analysis_count == 0


@pytest.mark.parametrize(("method", "template", "body"), FOREIGN_REQUESTS)
def test_foreign_and_missing_ids_look_identical(api, tenants, method, template, body):
    """Kimlik tahminiyle başka firmanın kaydının var olup olmadığı anlaşılamaz."""
    foreign = api.client.request(method, template.format(**tenants), json=body, headers=tenants["b"])
    missing_ids = {**tenants, "product_id": 987654, "competitor_id": 987654, "report_id": 987654}
    missing = api.client.request(method, template.format(**missing_ids), json=body, headers=tenants["b"])
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()


def test_lists_and_summaries_never_include_other_tenant_data(api, tenants):
    b = tenants["b"]
    products = api.client.get("/api/products", headers=b).json()
    assert [item["id"] for item in products] == [tenants["b_product_id"]]
    assert products[0]["competitor_count"] == 0

    history = api.client.get("/api/reports/history", headers=b).json()
    assert history["total"] == 0 and history["items"] == []
    filtered = api.client.get(f"/api/reports/history?product_id={tenants['product_id']}", headers=b).json()
    assert filtered["total"] == 0

    summary = api.client.get("/api/reports/dashboard-summary", headers=b).json()
    assert summary["total_products"] == 1 and summary["report_count"] == 0

    a_history = api.client.get("/api/reports/history", headers=tenants["a"]).json()
    assert a_history["total"] == 1


def test_same_review_text_in_other_tenant_is_not_marked_reused(api, tenants):
    created = api.add_competitor(tenants["b"], tenants["b_product_id"])
    assert created["reviews"]["fingerprint_reused"] is False
    with api.Session() as db:
        owners = db.scalars(select(ReviewBatch.user_id)).all()
    assert sorted(owners) == sorted([tenants["a_id"], tenants["b_id"]])


def test_owner_still_has_full_access(api, tenants):
    a = tenants["a"]
    assert api.client.get(f"/api/products/{tenants['product_id']}", headers=a).status_code == 200
    assert api.client.get(f"/api/reports/{tenants['report_id']}", headers=a).status_code == 200
    assert api.client.get(f"/api/reports/export/{tenants['report_id']}/csv", headers=a).status_code == 200


def test_deleting_product_removes_only_own_rows(api, tenants):
    api.add_competitor(tenants["b"], tenants["b_product_id"])
    assert api.client.delete(f"/api/products/{tenants['b_product_id']}", headers=tenants["b"]).status_code == 204
    with api.Session() as db:
        assert db.scalar(select(func.count(CompetitorProduct.id)).where(CompetitorProduct.user_id == tenants["b_id"])) == 0
        assert db.get(CompetitorProduct, tenants["competitor_id"]) is not None
        assert db.scalar(select(func.count(ReviewBatch.id)).where(ReviewBatch.user_id == tenants["a_id"])) == 1


# ---------------------------------------------------------------- 403 (Freemium kota)


def _prepare(api, email: str) -> tuple[dict[str, str], int, int]:
    headers, user_id = api.register(email)
    product = api.create_product(headers)
    api.add_competitor(headers, product["id"])
    return headers, user_id, product["id"]


def _run_with_price(api, headers, product_id: int, price: str):
    """Fiyat her seferinde değiştiği için önbellek devreye girmez; her çalıştırma yeni analizdir."""
    res = api.client.put(f"/api/products/{product_id}", json={"current_price": price}, headers=headers)
    assert res.status_code == 200, res.text
    return api.client.post(f"/api/analysis/run/{product_id}", headers=headers)


def _report_count(api, user_id: int) -> int:
    with api.Session() as db:
        return db.scalar(select(func.count(AnalysisReport.id)).where(AnalysisReport.user_id == user_id))


def test_freemium_sixth_analysis_is_blocked_with_403(api):
    headers, user_id, product_id = _prepare(api, "kobi@example.com")
    for index, price in enumerate(("349.90", "359.90", "369.90", "379.90", "389.90"), start=1):
        res = _run_with_price(api, headers, product_id, price)
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["cached"] is False
        assert body["quota"] == {"plan_type": "freemium", "used": index, "limit": 5, "remaining": 5 - index}

    calls_before = len(api.fake.calls)
    blocked = _run_with_price(api, headers, product_id, "399.90")
    assert blocked.status_code == 403
    assert blocked.headers["X-Quota-Exceeded"] == "true"
    assert "aylık 5 analiz" in blocked.json()["detail"] and "Pro" in blocked.json()["detail"]
    # Yapay zekâ çağrılmadı, rapor yazılmadı, sayaç 5'te kaldı.
    assert len(api.fake.calls) == calls_before
    assert _report_count(api, user_id) == 5
    with api.Session() as db:
        assert db.get(User, user_id).monthly_analysis_count == 5

    me = api.client.get("/api/auth/me", headers=headers).json()
    assert me["quota"] == {"plan_type": "freemium", "used": 5, "limit": 5, "remaining": 0}


def test_quota_full_still_serves_saved_report_and_free_tools(api):
    headers, user_id, product_id = _prepare(api, "kobi@example.com")
    first = _run_with_price(api, headers, product_id, "349.90").json()
    with api.Session() as db:
        user = db.get(User, user_id)
        user.monthly_analysis_count = 5
        db.commit()

    # Aynı veriyle tekrar: kayıtlı rapor döner, hak düşmez.
    again = api.client.post(f"/api/analysis/run/{product_id}", headers=headers)
    assert again.status_code == 200 and again.json()["cached"] is True
    assert again.json()["report_id"] == first["report_id"]
    # Kota dolu olsa da hesaplama ve geçmiş raporlar açık.
    simulate = api.client.post(
        "/api/finance/simulate",
        json={"sale_price": "349.90", "purchase_cost": "150", "vat_rate": "20", "commission_rate": "18"},
        headers=headers,
    )
    assert simulate.status_code == 200
    assert api.client.get(f"/api/reports/{first['report_id']}", headers=headers).status_code == 200
    with api.Session() as db:
        assert db.get(User, user_id).monthly_analysis_count == 5


def test_quota_is_per_tenant(api):
    a_headers, a_id, a_product = _prepare(api, "firma-a@example.com")
    b_headers, _b_id, b_product = _prepare(api, "firma-b@example.com")
    with api.Session() as db:
        user = db.get(User, a_id)
        user.monthly_analysis_count = 5
        user.quota_period = deps.current_quota_period()
        db.commit()
    assert api.client.post(f"/api/analysis/run/{a_product}", headers=a_headers).status_code == 403
    res = api.client.post(f"/api/analysis/run/{b_product}", headers=b_headers)
    assert res.status_code == 200 and res.json()["quota"]["used"] == 1


def test_pro_plan_is_not_blocked_after_five(api):
    headers, user_id, product_id = _prepare(api, "pro@example.com")
    with api.Session() as db:
        user = db.get(User, user_id)
        user.plan_type = PlanType.PRO
        user.monthly_analysis_count = 5
        user.quota_period = deps.current_quota_period()
        db.commit()
    res = _run_with_price(api, headers, product_id, "359.90")
    assert res.status_code == 200, res.text
    assert res.json()["quota"] == {"plan_type": "pro", "used": 6, "limit": None, "remaining": None}


def test_non_analysis_routes_never_consume_quota(api):
    headers, user_id, product_id = _prepare(api, "kobi@example.com")
    api.client.get("/api/products", headers=headers)
    api.client.get(f"/api/products/{product_id}/competitors", headers=headers)
    api.client.post("/api/reports/seed-demo", headers=headers)
    api.client.get("/api/reports/dashboard-summary", headers=headers)
    api.client.post(
        "/api/finance/simulate",
        json={"sale_price": "100", "purchase_cost": "50", "vat_rate": "20", "commission_rate": "18"},
        headers=headers,
    )
    assert api.fake.calls == []
    with api.Session() as db:
        assert db.get(User, user_id).monthly_analysis_count == 0
