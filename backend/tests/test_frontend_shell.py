import re
from html.parser import HTMLParser
from pathlib import Path

from test_analysis_api import PRODUCT, _register, _set_user, env  # noqa: F401

from app.api import deps
from app.main import FRONTEND_DIR
from app.models.user import PlanType

JARGON = re.compile(r"\b(ABSA|LLM|JSON|token|embedding|prompt|API)\b", re.IGNORECASE)
JS_STRING = re.compile(r"\"((?:[^\"\\\n]|\\.)*)\"|`((?:[^`\\]|\\.)*)`")


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self._skip += 1
        for name, value in attrs:
            if name in {"aria-label", "title", "placeholder", "alt"} and value:
                self.parts.append(value)

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _visible_html_text(path: Path) -> str:
    parser = _VisibleText()
    parser.feed(path.read_text(encoding="utf-8"))
    return " ".join(parser.parts)


def _user_facing_js_strings(path: Path) -> list[str]:
    strings = []
    for match in JS_STRING.finditer(path.read_text(encoding="utf-8")):
        value = match.group(1) if match.group(1) is not None else match.group(2)
        # Boşluk içeren ve Türkçe harf taşıyan metinler kullanıcıya gösterilir.
        if value.startswith("Bearer "):  # HTTP başlığı, ekranda görünmez
            continue
        if " " in value and re.search(r"[a-zçğıöşü]", value, re.IGNORECASE) and not value.startswith(("/", "#", "http")):
            if not re.fullmatch(r"[\w\-\[\]&>:/.%! ]+", value) or re.search(r"[çğıöşüÇĞİÖŞÜ]", value):
                strings.append(value)
    return strings


def test_index_and_login_pages_are_served(env):
    for path in ("/", "/login.html"):
        res = env.client.get(path)
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("text/html")
        assert res.headers["cache-control"] == "no-cache"
        assert res.headers["x-content-type-options"] == "nosniff"
        assert res.headers["x-frame-options"] == "DENY"
        assert "Content-Security-Policy" in res.text
        assert "/css/app.css" in res.text


def test_assets_are_served_with_correct_types(env):
    css = env.client.get("/css/app.css")
    assert css.status_code == 200 and css.headers["content-type"].startswith("text/css")
    assert "tailwindcss v3.4.16" in css.text
    for name in ("api", "auth", "layout", "ui", "dashboard", "products", "simulator", "analysis_view"):
        res = env.client.get(f"/js/{name}.js")
        assert res.status_code == 200, name
        assert "javascript" in res.headers["content-type"]
        assert res.headers["cache-control"] == "no-cache"
        etag = res.headers["etag"]
        assert env.client.get(f"/js/{name}.js", headers={"If-None-Match": etag}).status_code == 304


def test_api_routes_are_not_shadowed_by_frontend(env):
    health = env.client.get("/api/health")
    assert health.json() == {"status": "ok", "service": "FiyatRadar AI"}
    assert "x-frame-options" not in health.headers
    missing = env.client.get("/api/olmayan-uc")
    assert missing.status_code == 404
    assert "<html" not in missing.text.lower()
    assert env.client.get("/api/auth/me").status_code == 401


def test_me_includes_quota_for_top_bar(env):
    headers, user_id = _register(env.client)
    body = env.client.get("/api/auth/me", headers=headers).json()
    assert body["company_name"] == "Demo Ticaret"
    assert body["quota"] == {"plan_type": "freemium", "used": 0, "limit": 5, "remaining": 5}

    _set_user(env, user_id, monthly_analysis_count=5)
    assert env.client.get("/api/auth/me", headers=headers).json()["quota"]["remaining"] == 0

    _set_user(env, user_id, plan_type=PlanType.PRO)
    quota = env.client.get("/api/auth/me", headers=headers).json()["quota"]
    assert quota["plan_type"] == "pro" and quota["limit"] is None and quota["remaining"] is None


def test_quota_refusal_is_marked_for_upgrade_window(env):
    headers, user_id = _register(env.client)
    res = env.client.post("/api/products", json=PRODUCT, headers=headers)
    assert res.status_code == 201, res.text
    _set_user(env, user_id, monthly_analysis_count=5, quota_period=deps.current_quota_period())
    refused = env.client.post(f"/api/analysis/run/{res.json()['id']}", headers=headers)
    assert refused.status_code == 403
    assert refused.headers["x-quota-exceeded"] == "true"
    assert env.fake.calls == []


def test_frontend_has_the_four_menu_tabs_and_quota_indicator():
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    for route, label in [
        ("genel-bakis", "Genel Bakış"),
        ("urunler", "Ürünlerim &amp; Kâr Simülatörü"),
        ("rakip-analizi", "Rakip &amp; Yorum Analizi"),
        ("gecmis-raporlar", "Geçmiş Raporlar"),
    ]:
        assert f'data-nav="{route}"' in html and f'data-view="{route}"' in html
        assert label in html
    assert 'id="quota-indicator"' in html
    assert "Kalan Analiz Hakkı" in (FRONTEND_DIR / "js" / "layout.js").read_text(encoding="utf-8")


def test_user_facing_text_has_no_technical_jargon():
    offenders = []
    for page in FRONTEND_DIR.glob("*.html"):
        for hit in JARGON.findall(_visible_html_text(page)):
            offenders.append(f"{page.name}: {hit}")
    for script in (FRONTEND_DIR / "js").glob("*.js"):
        for text in _user_facing_js_strings(script):
            if JARGON.search(text):
                offenders.append(f"{script.name}: {text}")
    assert offenders == []


def test_products_view_has_form_simulator_and_competitor_inputs():
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    assert '<script type="module" src="/js/products.js"></script>' in html
    for element_id in (
        "product-form", "product-list", "f-name", "f-purchase", "f-price", "f-commission",
        "f-shipping", "f-packaging", "sim-slider", "sim-result", "competitor-discover",
        "competitor-form", "c-price", "c-reviews", "confirm-dialog",
    ):
        assert f'id="{element_id}"' in html, element_id
    for vat in ("1", "10", "20"):
        assert f'name="vat_choice" value="{vat}"' in html
    assert "Hazırlanıyor</span>" not in html


def test_analysis_view_and_demo_buttons_are_wired():
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    assert '<script type="module" src="/js/analysis_view.js"></script>' in html
    for element_id in ("analysis-product", "analysis-run", "analysis-output", "analysis-status", "overview-demo", "overview-demo-notice"):
        assert f'id="{element_id}"' in html, element_id
    # Genel Bakış üst alanı, boş durum ve analiz ekranı
    assert html.count("data-demo-seed") >= 3
    assert "Örnek Veri Yükle (Demo)" in html

    source = (FRONTEND_DIR / "js" / "analysis_view.js").read_text(encoding="utf-8")
    assert "Yorumlar ayıklanıyor ve pazar verileri değerlendiriliyor..." in source
    for endpoint in ("/api/analysis/run/", "/api/reports/seed-demo", "/api/reports/export/", "/api/reports/history?product_id="):
        assert endpoint in source, endpoint
    for heading in ("Rakip Eşleşme Puanı ve Farklar", "Müşteri Şikâyet Dağılımı", "Ticari Aksiyon İpuçları", "CSV İndir"):
        assert heading in source, heading
    assert "içeriksiz yorum elendi" in source and "anlamlı yorum incelendi" in source
    # Kâr ve marj tarayıcıda hesaplanmaz.
    assert "* 0.2" not in source and "/ 1.2" not in source and "commission_rate" not in source

    dashboard = (FRONTEND_DIR / "js" / "dashboard.js").read_text(encoding="utf-8")
    assert "openReport(" in dashboard and "downloadReportCsv(" in dashboard


def test_demo_seed_then_analysis_returns_everything_the_screen_draws(env):
    headers, _uid = _register(env.client)
    seeded = env.client.post("/api/reports/seed-demo", headers=headers)
    assert seeded.status_code == 201, seeded.text
    products = env.client.get("/api/products", headers=headers).json()
    termos = next(item for item in products if item["sku"] == "DEMO-TRM-750")
    assert termos["competitor_count"] == 2 and termos["finance"]["profit_status"] == "HEALTHY"

    run = env.client.post(f"/api/analysis/run/{termos['id']}", headers=headers)
    assert run.status_code == 200, run.text
    body = run.json()
    complaints = body["complaint_analysis"]
    # Ekrandaki cümle: "15 yorumdan 5 içeriksiz yorum elendi, 10 anlamlı yorum incelendi."
    assert complaints["status"] == "ok"
    assert (complaints["total_review_count"], complaints["meaningful_review_count"], complaints["analyzed_review_count"]) == (15, 10, 10)
    aspect = complaints["aspects"][0]
    assert {"aspect", "positive_count", "negative_count", "complaint_ratio_pct", "top_complaints", "strengths"} <= aspect.keys()
    assert len(body["competitors"]) == 2
    assert {"similarity_score", "key_differences", "our_price_difference_pct", "below_our_floor"} <= body["competitors"][0].keys()
    plan = body["action_plan"]
    assert len(plan["action_cards"]) == 3 and plan["strategy_label"]
    floor = float(plan["min_recommended_price"])
    for card in plan["action_cards"]:
        if card["suggested_price"] is not None:
            assert float(card["suggested_price"]) >= floor

    # Ürün seçilince ekran son raporu geçmişten bulur ve hak düşürmeden açar.
    history = env.client.get(f"/api/reports/history?product_id={termos['id']}&limit=1", headers=headers).json()
    assert history["total"] == 1 and history["items"][0]["report_id"] == body["report_id"]
    saved = env.client.get(f"/api/reports/{body['report_id']}", headers=headers).json()
    assert saved["complaint_analysis"] == complaints and saved["quota"]["used"] == 1
    csv = env.client.get(f"/api/reports/export/{body['report_id']}/csv", headers=headers)
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")


def test_simulator_uses_server_engine_and_shows_margin_badges():
    source = (FRONTEND_DIR / "js" / "simulator.js").read_text(encoding="utf-8")
    assert '"/api/finance/simulate"' in source
    assert "Kritik Marj Uyarısı (Tehlike Bölgesi)" in source and "Kârlı Satış" in source
    assert "Zarar Etmeme Taban Fiyatı" in source
    # Rozet yalnızca sunucunun kâr durumuna bakar; tarayıcı marj hesaplamaz.
    assert 'result.profit_status === "HEALTHY"' in source
    for script in ("simulator.js", "products.js"):
        text = (FRONTEND_DIR / "js" / script).read_text(encoding="utf-8")
        assert "* 0.2" not in text and "/ 1.2" not in text and "commission_rate /" not in text, script


def test_frontend_never_injects_html_strings():
    for script in (FRONTEND_DIR / "js").glob("*.js"):
        source = script.read_text(encoding="utf-8")
        assert "innerHTML" not in source and "insertAdjacentHTML" not in source, script.name
        assert "eval(" not in source and "new Function" not in source, script.name
