import csv
import io
from decimal import Decimal

from sqlalchemy import func, select
from test_analysis_api import PRODUCT, _register, _run, _set_user, _user, env  # noqa: F401

from app.api import deps
from app.models.competitor import CompetitorProduct, ReviewBatch
from app.models.product import Product
from app.services import report_csv
from app.services.finance_engine import calculate_unit_economics
from app.services.seed_demo_data import DEMO_PRODUCTS

DEMO_NAMES = [item.name for item in DEMO_PRODUCTS]


def _seed(env, headers):
    return env.client.post("/api/reports/seed-demo", headers=headers)


def _products(env, headers):
    res = env.client.get("/api/products", headers=headers)
    assert res.status_code == 200
    return {item["name"]: item for item in res.json()}


def _csv_rows(content: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(content.decode("utf-8-sig")), delimiter=";"))


def _count(env, model, user_id):
    with env.Session() as db:
        return db.scalar(select(func.count()).select_from(model).where(model.user_id == user_id))


# --- Demo veri ---


def test_seed_demo_adds_three_products_with_reviews(env):
    headers, user_id = _register(env.client)
    res = _seed(env, headers)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["created_count"] == 3 and body["skipped_count"] == 0
    assert [item["name"] for item in body["products"]] == DEMO_NAMES
    assert "düşülmedi" in body["message"]
    for item in body["products"]:
        assert item["review_total"] == 15
        assert item["review_kept"] >= 3
        assert item["review_dropped"] == item["review_total"] - item["review_kept"]
        assert item["review_dropped"] > 0

    assert set(_products(env, headers)) == set(DEMO_NAMES)
    assert _count(env, CompetitorProduct, user_id) == 6
    assert _count(env, ReviewBatch, user_id) == 3
    with env.Session() as db:
        batches = db.scalars(select(ReviewBatch).where(ReviewBatch.user_id == user_id)).all()
        assert all(len(batch.raw_reviews) == 15 and len(batch.content_hash) == 64 for batch in batches)
    assert env.fake.calls == []
    assert _user(env, user_id).monthly_analysis_count == 0


def test_seed_demo_statuses_are_varied(env):
    statuses = []
    for item in DEMO_PRODUCTS:
        eco = calculate_unit_economics(
            item.current_price, item.purchase_cost, item.vat_rate,
            item.commission_rate, item.shipping_cost, item.packaging_cost,
        )
        statuses.append(eco.profit_status.value)
    assert statuses == ["HEALTHY", "CRITICAL_MARGIN", "LOSS"]


def test_seed_demo_is_idempotent_and_restores_deleted(env):
    headers, user_id = _register(env.client)
    _seed(env, headers)
    again = _seed(env, headers)
    assert again.status_code == 200
    assert again.json()["created_count"] == 0 and again.json()["skipped_count"] == 3
    assert _count(env, Product, user_id) == 3

    pillow = _products(env, headers)[DEMO_NAMES[2]]
    assert env.client.delete(f"/api/products/{pillow['id']}", headers=headers).status_code == 204
    restored = _seed(env, headers)
    assert restored.status_code == 201
    assert restored.json()["created_count"] == 1 and restored.json()["skipped_count"] == 2
    assert _count(env, Product, user_id) == 3
    assert _count(env, CompetitorProduct, user_id) == 6


def test_seed_demo_is_per_tenant(env):
    first, first_id = _register(env.client)
    second, second_id = _register(env.client, "rakip@example.com")
    _seed(env, first)
    assert _seed(env, second).json()["created_count"] == 3
    assert _count(env, Product, first_id) == 3 and _count(env, Product, second_id) == 3


def test_seed_demo_then_analysis_runs(env):
    headers, user_id = _register(env.client)
    kept = _seed(env, headers).json()["products"][0]["review_kept"]
    termos = _products(env, headers)[DEMO_NAMES[0]]
    res = _run(env, termos["id"], headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["complaint_analysis"]["status"] == "ok"
    assert body["complaint_analysis"]["total_review_count"] == 15
    assert body["complaint_analysis"]["meaningful_review_count"] == kept
    assert len(body["competitors"]) == 2
    assert body["competitors"][0]["competitor_name"] == DEMO_PRODUCTS[0].competitors[0].name


def test_price_fix_card_comes_first_for_critical_and_loss_products(env):
    headers, _uid = _register(env.client)
    _seed(env, headers)
    products = _products(env, headers)
    for name in DEMO_NAMES[1:]:
        body = _run(env, products[name]["id"], headers).json()
        first = body["action_plan"]["action_cards"][0]
        floor = Decimal(body["financial_summary"]["min_recommended_price"])
        assert first["suggested_price"] is not None and Decimal(first["suggested_price"]) >= floor
        assert first["price_check"]["profit_status"] == "HEALTHY"


def test_all_filler_reviews_reported_as_filtered_not_missing(env):
    headers, _uid = _register(env.client)
    product_id = env.client.post("/api/products", json=PRODUCT, headers=headers).json()["id"]
    env.client.post(
        f"/api/products/{product_id}/competitors",
        json={"competitor_name": "Rakip Termos 750 ml", "competitor_price": "329.90",
              "reviews": ["Teşekkürler", "hızlı kargo", "Süper", "çok güzel"]},
        headers=headers,
    )
    body = _run(env, product_id, headers).json()
    complaints = body["complaint_analysis"]
    assert complaints["status"] == "insufficient_reviews"
    assert complaints["total_review_count"] == 4 and complaints["meaningful_review_count"] == 0
    assert "4 yorumun tamamı" in complaints["message"]


# --- Yönetici özeti ---


def test_dashboard_summary_after_seed(env):
    headers, _uid = _register(env.client)
    _seed(env, headers)
    res = env.client.get("/api/reports/dashboard-summary", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total_products"] == 3 and body["priced_product_count"] == 3
    assert body["healthy_count"] == 1
    assert body["critical_margin_count"] == 1 and body["loss_count"] == 1
    assert body["critical_alert_count"] == 2
    assert Decimal(body["average_margin_percent"]) == Decimal("9.03")
    assert [item["name"] for item in body["risky_products"]] == [DEMO_NAMES[2], DEMO_NAMES[1]]
    pillow = body["risky_products"][0]
    assert pillow["profit_status"] == "LOSS" and pillow["profit_status_label"] == "Zarar Ediyor"
    assert Decimal(pillow["breakeven_price"]) > Decimal(pillow["current_price"])
    assert Decimal(pillow["min_recommended_price"]) >= Decimal(pillow["breakeven_price"])
    assert body["quota"] == {"plan_type": "freemium", "used": 0, "limit": 5, "remaining": 5}
    assert body["report_count"] == 0 and body["last_analysis_at"] is None
    assert "2 tanesi" in body["message"]


def test_dashboard_summary_empty_account(env):
    headers, _uid = _register(env.client)
    body = env.client.get("/api/reports/dashboard-summary", headers=headers).json()
    assert body["total_products"] == 0 and body["average_margin_percent"] is None
    assert body["risky_products"] == [] and "örnek" in body["message"]


def test_dashboard_counts_unpriced_and_reflects_quota(env):
    headers, user_id = _register(env.client)
    env.client.post("/api/products", json=PRODUCT, headers=headers)
    env.client.post("/api/products", json={**PRODUCT, "name": "Fiyatsız", "current_price": "0"}, headers=headers)
    _set_user(env, user_id, monthly_analysis_count=3, quota_period=deps.current_quota_period())
    body = env.client.get("/api/reports/dashboard-summary", headers=headers).json()
    assert body["total_products"] == 2 and body["priced_product_count"] == 1
    assert body["unpriced_product_count"] == 1
    assert body["quota"]["remaining"] == 2
    assert "fiyatı girilmemiş" in body["message"]


def test_dashboard_is_tenant_isolated(env):
    owner, _ = _register(env.client)
    _seed(env, owner)
    other, _ = _register(env.client, "rakip@example.com")
    body = env.client.get("/api/reports/dashboard-summary", headers=other).json()
    assert body["total_products"] == 0 and body["risky_products"] == []


# --- Geçmiş ve rapor detayı ---


def _seed_and_analyze(env, headers, count=2):
    _seed(env, headers)
    products = _products(env, headers)
    report_ids = []
    for name in DEMO_NAMES[:count]:
        res = _run(env, products[name]["id"], headers)
        assert res.status_code == 200, res.text
        report_ids.append(res.json()["report_id"])
    return products, report_ids


def test_history_lists_newest_first_with_summary_fields(env):
    headers, _uid = _register(env.client)
    products, report_ids = _seed_and_analyze(env, headers)
    res = env.client.get("/api/reports/history", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 2
    assert [item["report_id"] for item in body["items"]] == list(reversed(report_ids))
    latest = body["items"][0]
    assert latest["product_name"] == DEMO_NAMES[1]
    assert latest["profit_status"] == "CRITICAL_MARGIN"
    assert latest["strategy_label"] and latest["competitor_count"] == 2
    assert latest["complaint_review_ratio_pct"] is not None

    one = env.client.get(
        "/api/reports/history", params={"product_id": products[DEMO_NAMES[0]]["id"]}, headers=headers
    ).json()
    assert one["total"] == 1 and one["items"][0]["report_id"] == report_ids[0]
    page = env.client.get("/api/reports/history", params={"limit": 1, "offset": 1}, headers=headers).json()
    assert page["total"] == 2 and [item["report_id"] for item in page["items"]] == [report_ids[0]]

    summary = env.client.get("/api/reports/dashboard-summary", headers=headers).json()
    assert summary["report_count"] == 2 and summary["last_analysis_at"] is not None


def test_history_and_detail_are_tenant_isolated(env):
    owner, _ = _register(env.client)
    _products_, report_ids = _seed_and_analyze(env, owner, count=1)
    other, _ = _register(env.client, "rakip@example.com")
    assert env.client.get("/api/reports/history", headers=other).json() == {
        "items": [], "total": 0, "limit": 50, "offset": 0
    }
    assert env.client.get(f"/api/reports/{report_ids[0]}", headers=other).status_code == 404
    assert env.client.get(f"/api/reports/export/{report_ids[0]}/csv", headers=other).status_code == 404


def test_report_detail_returns_saved_report_without_quota(env):
    headers, user_id = _register(env.client)
    _products_, report_ids = _seed_and_analyze(env, headers, count=1)
    used = _user(env, user_id).monthly_analysis_count
    calls = len(env.fake.calls)
    res = env.client.get(f"/api/reports/{report_ids[0]}", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["report_id"] == report_ids[0] and body["message"] == "Kayıtlı rapor gösteriliyor."
    assert len(body["action_plan"]["action_cards"]) == 3
    assert _user(env, user_id).monthly_analysis_count == used and len(env.fake.calls) == calls


def test_history_validates_paging(env):
    headers, _uid = _register(env.client)
    assert env.client.get("/api/reports/history", params={"limit": 0}, headers=headers).status_code == 422
    assert env.client.get("/api/reports/history", params={"limit": 101}, headers=headers).status_code == 422


# --- CSV ---


def test_csv_export_is_excel_turkish_ready(env):
    headers, user_id = _register(env.client)
    _products_, report_ids = _seed_and_analyze(env, headers, count=3)
    used = _user(env, user_id).monthly_analysis_count
    res = env.client.get(f"/api/reports/export/{report_ids[2]}/csv", headers=headers)
    assert res.status_code == 200
    assert res.headers["content-type"] == "text/csv; charset=utf-8"
    disposition = res.headers["content-disposition"]
    assert disposition.startswith("attachment;")
    assert f'filename="fiyatradar-rapor-{report_ids[2]}-visco-ortopedik-boyun-yastigi.csv"' in disposition
    assert "filename*=UTF-8''" in disposition and "Yast%C4%B1%C4%9F%C4%B1" in disposition
    assert res.headers["cache-control"] == "no-store"

    content = res.content
    assert content.startswith(b"\xef\xbb\xbf")
    assert not content.decode("utf-8-sig").startswith("sep=")
    assert b"\r\n" in content
    rows = _csv_rows(content)
    assert rows[0] == ["Bölüm", "Başlık", "Değer", "Birim", "Açıklama"]
    assert all(len(row) == 5 for row in rows)
    by_title = {row[1]: row for row in rows}
    assert by_title["Ürün"][2] == "Visco Ortopedik Boyun Yastığı"
    assert by_title["Pazaryeri"][2] == "Trendyol"
    assert by_title["Satış Fiyatı"][2:4] == ["299,90", "TL"]
    assert by_title["Net Kâr (adet başı)"][2] == "-25,29"
    assert by_title["Kârlılık Durumu"][2] == "Zarar Ediyor"
    assert "," in by_title["Zarar Etmeme Sınırı"][2]
    assert by_title["Toplam Yorum"][2] == "15" and by_title["Elenen Yorum"][2] == "5"
    assert by_title["Anlamlı Yorum"][2] == "10"
    sections = {row[0] for row in rows[1:]}
    assert {"Kârlılık", "Pazar Konumu", "Rakipler", "Müşteri Şikâyet Analizi", "Ticari Strateji"} <= sections
    assert sum(1 for row in rows if row[1].startswith("Aksiyon ")) == 3
    assert _user(env, user_id).monthly_analysis_count == used


def test_csv_export_unknown_report_and_login(env):
    headers, _uid = _register(env.client)
    res = env.client.get("/api/reports/export/999/csv", headers=headers)
    assert res.status_code == 404 and res.json()["detail"] == "Rapor bulunamadı."
    assert env.client.get("/api/reports/export/1/csv").status_code == 401


def test_reports_require_login(env):
    for path in ("/api/reports/dashboard-summary", "/api/reports/history", "/api/reports/1"):
        assert env.client.get(path).status_code == 401
    assert env.client.post("/api/reports/seed-demo").status_code == 401


def test_csv_cells_cannot_run_formulas():
    assert report_csv._text("=HYPERLINK(\"http://x\")") == "'=HYPERLINK(\"http://x\")"
    assert report_csv._text("+90 555") == "'+90 555"
    assert report_csv._text("@SUM(A1)") == "'@SUM(A1)"
    assert report_csv._text("-5 TL indirim") == "'-5 TL indirim"
    assert report_csv._text("Normal metin") == "Normal metin"
    assert report_csv._number(Decimal("-25.29")) == "-25,29"
    assert report_csv._number(None) == ""


def test_csv_filename_fallback_is_ascii():
    name = report_csv.report_filename(7, "Çift Cidarlı Çelik Termos 750ml")
    assert name == "fiyatradar-rapor-7-cift-cidarli-celik-termos-750ml.csv"
    assert report_csv.report_filename(8, "!!!") == "fiyatradar-rapor-8-urun.csv"
    header = report_csv.content_disposition(7, 'Kötü "ad"\r\nX-Header: 1')
    assert "\r" not in header and "\n" not in header
