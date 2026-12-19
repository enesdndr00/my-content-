from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import get_db, init_db
from app.main import app
from app.schemas.ai_schemas import ABSAModelResponse, CommercialActionPlan, CompetitorMatchResult
from app.services import gemini_absa, gemini_matcher, hybrid_advisor
from app.services.gemini_client import GeminiServiceError

TEST_PASSWORD = "GucluSifre123"

SAMPLE_PRODUCT = {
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

SAMPLE_REVIEWS = [
    "Kutu ezik geldi, termosun kapağı çizilmişti.",
    "Kargo paketi çok kötüydü, ürün hasarlı geldi.",
    "Sıcak tutma süresi gayet iyi, çok beğendim.",
    "Teşekkürler",
    "hızlı kargo",
]


class FakeGemini:
    """Gerçek ağ çağrısı yapmadan üç yapay zekâ adımına sabit, geçerli yanıt verir."""

    def __init__(self):
        self.calls: list[type] = []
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
                        {"title": "Fiyatı koru", "action_step": "Fiyatı aynı tutun.", "expected_impact": "Kâr korunur.", "suggested_price_tl": 0},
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


class ApiEnv(SimpleNamespace):
    """Geçici SQLite veritabanı, sahte yapay zekâ ve kısa yardımcılar."""

    def register(self, email: str) -> tuple[dict[str, str], int]:
        res = self.client.post(
            "/api/auth/register",
            json={"email": email, "password": TEST_PASSWORD, "company_name": "Demo Ticaret"},
        )
        assert res.status_code == 201, res.text
        body = res.json()
        return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"]

    def create_product(self, headers: dict[str, str], **overrides) -> dict:
        res = self.client.post("/api/products", json={**SAMPLE_PRODUCT, **overrides}, headers=headers)
        assert res.status_code == 201, res.text
        return res.json()

    def add_competitor(self, headers: dict[str, str], product_id: int, **overrides) -> dict:
        payload = {
            "competitor_name": "Rakip Termos 750 ml",
            "competitor_price": "329.90",
            "reviews": SAMPLE_REVIEWS,
            **overrides,
        }
        res = self.client.post(f"/api/products/{product_id}/competitors", json=payload, headers=headers)
        assert res.status_code == 201, res.text
        return res.json()


@pytest.fixture
def api(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'api.db'}", connect_args={"check_same_thread": False})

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
    yield ApiEnv(client=TestClient(app), fake=fake, Session=Session)
    app.dependency_overrides.clear()
    gemini_matcher.clear_match_cache()
    gemini_absa.clear_absa_cache()
    engine.dispose()
