from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.orm import sessionmaker

from app.api import deps
from app.core.config import settings
from app.core.database import get_db, init_db
from app.main import app
from app.models.analysis import AnalysisReport
from app.models.competitor import CompetitorProduct
from app.models.user import PlanType, User
from app.schemas.ai_schemas import ABSAModelResponse, CommercialActionPlan, CompetitorMatchResult
from app.services import gemini_absa, gemini_matcher, hybrid_advisor
from app.services.gemini_client import GeminiServiceError

REVIEWS = [
    "Kutu ezik geldi, termosun kapağı çizilmişti.",
    "Kargo paketi çok kötüydü, ürün hasarlı geldi.",
    "Sıcak tutma süresi gayet iyi, çok beğendim.",
    "Teşekkürler",
    "hızlı kargo",
]
PRODUCT = {
    "name": "Çift Cidarlı Çelik Termos 750 ml",
    "category": "Mutfak",
    "marketplace": "Trendyol",
    "purchase_cost": "150.00",
    "current_price": "349.90",
    "vat_rate": "20",
    "commission_rate": "18",
    "shipping_cost": "35.00",
    "packaging_cost": "5.00",
}


class FakeGemini:
    def __init__(self):
        self.calls = []
        self.error: GeminiServiceError | None = None
        self.models = self

    def generate_content(self, *, model, contents, config):
        schema = config.response_schema
        self.calls.append(schema)
        if self.error is not None:
            raise self.error
        if schema is CompetitorMatchResult:
            parsed = CompetitorMatchResult(
                is_direct_competitor=True, similarity_score=82, key_differences=[], price_comparison_note="Benzer."
            )
        elif schema is ABSAModelResponse:
            parsed = ABSAModelResponse.model_validate(
                {
                    "aspects": [
                        {
                            "aspect": "Kargo & Paketleme",
                            "positive_review_ids": [],
                            "negative_review_ids": [1, 2],
                            "complaints": [{"text": "Kutu ezik geliyor", "review_ids": [1, 2]}],
                            "strengths": [],
                        }
                    ]
                }
            )
        else:
            parsed = CommercialActionPlan.model_validate(
                {
                    "recommended_strategy": "FIYAT_KORU_KALITE_VURGULA",
                    "strategy_summary": "Ürününüz kârlı; kaliteyi öne çıkarın.",
                    "action_cards": [
                        {"title": "Rakibe eşitle", "action_step": "Fiyatı güncelleyin.", "expected_impact": "Satış artar.", "suggested_price_tl": 120},
                        {"title": "Görselleri yenile", "action_step": "Yakın çekim ekleyin.", "expected_impact": "Güven artar.", "suggested_price_tl": 0},
                        {"title": "Paketlemeyi vurgula", "action_step": "Sağlam kutu fotoğrafı ekleyin.", "expected_impact": "İade azalır.", "suggested_price_tl": 0},
                    ],
                    "listing_optimization_tips": ["Başlığa 'darbeye dayanıklı kutu' ekleyin (ürününüzde varsa)."],
                }
            )
        return SimpleNamespace(
            parsed=parsed,
            text=parsed.model_dump_json(),
            candidates=[SimpleNamespace(finish_reason="STOP")],
            prompt_feedback=None,
        )


@pytest.fixture
def env(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _fk(dbapi_connection, _record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def _get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    fake = FakeGemini()
    monkeypatch.setattr(settings, "SECRET_KEY", "test-secret-key")
    monkeypatch.setattr(hybrid_advisor, "get_client", lambda: fake)
    gemini_matcher.clear_match_cache()
    gemini_absa.clear_absa_cache()
    app.dependency_overrides[get_db] = _get_db
    client = TestClient(app)
    yield SimpleNamespace(client=client, fake=fake, Session=Session, engine=engine)
    app.dependency_overrides.clear()
    gemini_matcher.clear_match_cache()
    gemini_absa.clear_absa_cache()
    engine.dispose()


def _register(client, email="kobi@example.com"):
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": "GucluSifre123", "company_name": "Demo Ticaret"},
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}, res.json()["user"]["id"]


def _setup(env, email="kobi@example.com"):
    headers, user_id = _register(env.client, email)
    res = env.client.post("/api/products", json=PRODUCT, headers=headers)
    assert res.status_code == 201, res.text
    product_id = res.json()["id"]
    res = env.client.post(
        f"/api/products/{product_id}/competitors",
        json={"competitor_name": "Rakip Termos 750 ml", "competitor_price": "329.90", "reviews": REVIEWS},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    return headers, user_id, product_id


def _run(env, product_id, headers):
    return env.client.post(f"/api/analysis/run/{product_id}", headers=headers)


def _user(env, user_id) -> User:
    with env.Session() as db:
        return db.get(User, user_id)


def _set_user(env, user_id, **values):
    with env.Session() as db:
        user = db.get(User, user_id)
        for key, value in values.items():
            setattr(user, key, value)
        db.commit()


def test_new_analysis_saves_report_and_increments_quota(env):
    headers, user_id, product_id = _setup(env)
    res = _run(env, product_id, headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["cached"] is False
    assert body["quota"] == {"plan_type": "freemium", "used": 1, "limit": 5, "remaining": 4}
    assert "kalan analiz hakkınız: 4" in body["message"]
    assert len(body["action_plan"]["action_cards"]) == 3
    assert body["complaint_analysis"]["status"] == "ok"
    assert body["competitors"][0]["is_direct_competitor"] is True
    assert len(env.fake.calls) == 3

    floor = float(body["financial_summary"]["breakeven_price"])
    first = body["action_plan"]["action_cards"][0]
    assert float(first["suggested_price"]) >= floor and first["price_adjusted"] is True
    assert float(first["price_check"]["net_profit"]) >= 0

    with env.Session() as db:
        reports = db.scalars(select(AnalysisReport)).all()
        assert len(reports) == 1 and reports[0].input_hash and reports[0].review_batch_id
        assert db.scalar(select(CompetitorProduct.similarity_score)) == 0.82
    assert _user(env, user_id).monthly_analysis_count == 1


def test_same_data_returns_cached_report_without_ai_or_quota(env):
    headers, user_id, product_id = _setup(env)
    first = _run(env, product_id, headers).json()
    calls = len(env.fake.calls)
    second = _run(env, product_id, headers)
    assert second.status_code == 200
    body = second.json()
    assert body["cached"] is True and body["report_id"] == first["report_id"]
    assert "düşülmedi" in body["message"]
    assert body["action_plan"] == first["action_plan"]
    assert body["financial_summary"] == first["financial_summary"]
    assert len(env.fake.calls) == calls
    assert body["quota"]["used"] == 1
    assert _user(env, user_id).monthly_analysis_count == 1


def test_changed_data_triggers_new_analysis(env):
    headers, user_id, product_id = _setup(env)
    _run(env, product_id, headers)
    res = env.client.put(f"/api/products/{product_id}", json={"purchase_cost": "140.00"}, headers=headers)
    assert res.status_code == 200
    body = _run(env, product_id, headers).json()
    assert body["cached"] is False and body["quota"]["used"] == 2

    env.client.post(
        f"/api/products/{product_id}/competitors",
        json={"competitor_name": "Yeni Rakip 750 ml", "competitor_price": "310.00"},
        headers=headers,
    )
    body = _run(env, product_id, headers).json()
    assert body["cached"] is False and body["quota"]["used"] == 3


def test_quota_full_blocks_new_analysis_before_ai(env):
    headers, user_id, product_id = _setup(env)
    _set_user(env, user_id, monthly_analysis_count=5, quota_period=deps.current_quota_period())
    res = _run(env, product_id, headers)
    assert res.status_code == 403 and "Pro" in res.json()["detail"]
    assert env.fake.calls == []
    with env.Session() as db:
        assert db.scalars(select(AnalysisReport)).all() == []


def test_cached_report_still_served_when_quota_full(env):
    headers, user_id, product_id = _setup(env)
    _run(env, product_id, headers)
    _set_user(env, user_id, monthly_analysis_count=5)
    res = _run(env, product_id, headers)
    assert res.status_code == 200 and res.json()["cached"] is True
    assert _user(env, user_id).monthly_analysis_count == 5


def test_new_month_resets_counter(env):
    headers, user_id, product_id = _setup(env)
    _set_user(env, user_id, monthly_analysis_count=5, quota_period="2000-01")
    res = _run(env, product_id, headers)
    assert res.status_code == 200, res.text
    user = _user(env, user_id)
    assert user.monthly_analysis_count == 1 and user.quota_period == deps.current_quota_period()


def test_me_shows_reset_counter_in_new_month(env):
    headers, user_id = _register(env.client)
    _set_user(env, user_id, monthly_analysis_count=5, quota_period="2000-01")
    assert env.client.get("/api/auth/me", headers=headers).json()["monthly_analysis_count"] == 0


def test_pro_plan_has_no_limit_but_is_counted(env):
    headers, user_id, product_id = _setup(env)
    _set_user(env, user_id, plan_type=PlanType.PRO, monthly_analysis_count=50, quota_period=deps.current_quota_period())
    body = _run(env, product_id, headers).json()
    assert body["cached"] is False
    assert body["quota"] == {"plan_type": "pro", "used": 51, "limit": None, "remaining": None}
    assert body["message"] == "Analiz tamamlandı."


def test_ai_failure_does_not_consume_quota(env):
    headers, user_id, product_id = _setup(env)
    env.fake.error = GeminiServiceError("Servis yoğun.", code="quota", status_code=429)
    res = _run(env, product_id, headers)
    assert res.status_code == 429
    assert "düşülmedi" in res.json()["detail"]
    assert _user(env, user_id).monthly_analysis_count == 0
    with env.Session() as db:
        assert db.scalars(select(AnalysisReport)).all() == []


def test_other_tenant_cannot_analyze_product(env):
    _headers, _uid, product_id = _setup(env)
    other_headers, other_id = _register(env.client, "rakip@example.com")
    res = _run(env, product_id, other_headers)
    assert res.status_code == 404
    assert env.fake.calls == []
    assert _user(env, other_id).monthly_analysis_count == 0


def test_requires_login(env):
    assert env.client.post("/api/analysis/run/1").status_code == 401


def test_zero_price_product_rejected(env):
    headers, _uid = _register(env.client)
    res = env.client.post("/api/products", json={**PRODUCT, "current_price": "0"}, headers=headers)
    product_id = res.json()["id"]
    res = _run(env, product_id, headers)
    assert res.status_code == 422 and "satış fiyatı" in res.json()["detail"]
    assert env.fake.calls == []


def test_quota_consumption_is_atomic(env):
    _headers, user_id, _pid = _setup(env)
    period = deps.current_quota_period()
    _set_user(env, user_id, monthly_analysis_count=4, quota_period=period)
    with env.Session() as db:
        user = db.get(User, user_id)
        assert deps.consume_analysis_quota(db, user) is True
        assert deps.consume_analysis_quota(db, user) is False
        db.commit()
    assert _user(env, user_id).monthly_analysis_count == 5


def test_init_db_adds_missing_columns_without_data_loss(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(255), hashed_password VARCHAR(255), "
                "company_name VARCHAR(255), plan_type VARCHAR(8), monthly_analysis_count INTEGER, created_at DATETIME)"
            )
        )
        conn.execute(text("INSERT INTO users (id, email, monthly_analysis_count) VALUES (1, 'a@b.co', 3)"))
    init_db(engine)
    columns = {c["name"] for c in inspect(engine).get_columns("users")}
    assert "quota_period" in columns
    assert "input_hash" in {c["name"] for c in inspect(engine).get_columns("analysis_reports")}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT monthly_analysis_count FROM users WHERE id=1")).scalar() == 3
    init_db(engine)
    engine.dispose()
