import json
from types import SimpleNamespace

from test_analysis_api import PRODUCT, _register, env  # noqa: F401

from app.schemas.ai_schemas import CompetitorMatchResult
from app.services import marketplace_discovery
from app.services.gemini_client import GeminiServiceError


class _FakeResponse:
    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload


class _FakeHttpSession:
    def __init__(self, search_res: _FakeResponse, review_map: dict[int, _FakeResponse] | None = None):
        self.headers = {}
        self.search_res = search_res
        self.review_map = review_map or {}
        self.urls: list[str] = []

    def get(self, url, params=None, timeout=None):
        self.urls.append(url)
        if "/review/" in url:
            pid = int(url.rsplit("/", 1)[-1])
            return self.review_map.get(pid, _FakeResponse(404))
        return self.search_res


class _FakeDiscoveryGemini:
    def __init__(self, web_payload: dict | None = None, match_scores: dict[str, tuple[bool, int]] | None = None):
        self.web_payload = web_payload
        self.match_scores = match_scores or {}
        self.calls: list[str] = []
        self.models = self

    def generate_content(self, *, model, contents, config):
        schema = getattr(config, "response_schema", None)
        if schema is CompetitorMatchResult:
            self.calls.append("match")
            is_direct, score = True, 85
            for key, value in self.match_scores.items():
                if key in contents:
                    is_direct, score = value
                    break
            parsed = CompetitorMatchResult(
                is_direct_competitor=is_direct,
                similarity_score=score,
                key_differences=[],
                price_comparison_note="Benzer ürün.",
            )
            return SimpleNamespace(
                parsed=parsed,
                text=parsed.model_dump_json(),
                candidates=[SimpleNamespace(finish_reason="STOP")],
                prompt_feedback=None,
            )
        self.calls.append("web_search")
        text = json.dumps(self.web_payload or {"competitors": []}, ensure_ascii=False)
        return SimpleNamespace(text=text)


def _create_product(env, headers):
    res = env.client.post("/api/products", json=PRODUCT, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_direct_trendyol_discovery_matches_picks_best_seller_and_filters_reviews(env, monkeypatch):
    headers, _ = _register(env.client)
    product_id = _create_product(env, headers)

    search_payload = {
        "result": {
            "products": [
                {
                    "id": 101,
                    "name": "Zirve Çelik Termos 750 ml",
                    "price": {"sellingPrice": 329.90},
                    "ratingScore": {"averageRating": 4.8, "totalCount": 2400},
                    "url": "/zirve/termos-p-101",
                },
                {
                    "id": 102,
                    "name": "Ekonomik Termos 750 ml",
                    "price": {"sellingPrice": 289.90},
                    "ratingScore": {"averageRating": 4.1, "totalCount": 120},
                    "url": "/ekonomik/termos-p-102",
                },
            ]
        }
    }
    reviews_101 = {
        "result": {
            "productReviews": {
                "content": [
                    {"comment": "Teşekkürler"},
                    {"comment": "Kapağı sızdırmıyor ama kargo kutusu ezik geldi."},
                    {"comment": "Sıcak tutma süresi 12 saati rahat geçiyor, çok memnunum."},
                    {"comment": "Kapağı sızdırmıyor ama kargo kutusu ezik geldi."},
                ]
            }
        }
    }
    fake_http = _FakeHttpSession(
        _FakeResponse(200, search_payload),
        review_map={101: _FakeResponse(200, reviews_101), 102: _FakeResponse(200, {"result": {"productReviews": {"content": []}}})},
    )
    fake_ai = _FakeDiscoveryGemini(match_scores={"Zirve": (True, 92), "Ekonomik": (True, 78)})
    monkeypatch.setattr(marketplace_discovery, "_fetch_direct", lambda m, q, lim, session=None: marketplace_discovery._fetch_trendyol(q, lim, session=fake_http))
    monkeypatch.setattr(marketplace_discovery, "get_client", lambda _task=None: fake_ai)
    monkeypatch.setattr(
        marketplace_discovery,
        "match_competitor",
        lambda *args, **kwargs: CompetitorMatchResult(
            is_direct_competitor=True,
            similarity_score=92 if "Zirve" in args[1] else 78,
            key_differences=[],
            price_comparison_note="Benzer.",
        ),
    )

    res = env.client.post(f"/api/products/{product_id}/competitors/discover", json={"max_competitors": 3}, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "marketplace_direct"
    assert body["created_count"] == 2
    assert body["skipped_count"] == 0
    assert body["best_seller_name"] == "Zirve Çelik Termos 750 ml"
    assert body["best_seller_id"] == body["competitors"][0]["id"]
    assert body["total_reviews_fetched"] == 4
    assert body["meaningful_reviews_kept"] == 2
    assert body["competitors"][0]["similarity_score"] == 0.92

    # İkinci kez çağrılınca aynı rakipler tekrar eklenmez.
    again = env.client.post(f"/api/products/{product_id}/competitors/discover", headers=headers)
    assert again.status_code == 200
    assert again.json()["created_count"] == 0
    assert again.json()["skipped_count"] == 2


def test_blocked_marketplace_falls_back_to_web_search_automatically(env, monkeypatch):
    headers, _ = _register(env.client)
    product_id = _create_product(env, headers)

    fake_ai = _FakeDiscoveryGemini(
        web_payload={
            "competitors": [
                {
                    "competitor_name": "Lider Çelik Termos 750 ml",
                    "competitor_price": 359.90,
                    "rating": 4.7,
                    "review_count": 1850,
                    "is_best_seller": True,
                    "reviews": [
                        "Hızlı kargo",
                        "Vakumu çok iyi, kahve akşama kadar sıcak kalıyor.",
                        "Dış boyası iki hafta sonra çizilmeye başladı, dikkatli kullanın.",
                    ],
                }
            ]
        },
        match_scores={"Lider": (True, 90)},
    )
    monkeypatch.setattr(marketplace_discovery, "_fetch_direct", lambda *args, **kwargs: None)
    monkeypatch.setattr(marketplace_discovery, "get_client", lambda _task=None: fake_ai)
    monkeypatch.setattr(
        marketplace_discovery,
        "match_competitor",
        lambda *args, **kwargs: CompetitorMatchResult(
            is_direct_competitor=True,
            similarity_score=90,
            key_differences=[],
            price_comparison_note="Benzer.",
        ),
    )

    res = env.client.post(f"/api/products/{product_id}/competitors/discover", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["source"] == "web_search"
    assert body["created_count"] == 1
    assert body["best_seller_name"] == "Lider Çelik Termos 750 ml"
    assert body["total_reviews_fetched"] == 3
    assert body["meaningful_reviews_kept"] == 2
    assert "web_search" in fake_ai.calls


def test_missing_key_after_blocked_direct_fetch_returns_clear_turkish_503(env, monkeypatch):
    headers, _ = _register(env.client)
    product_id = _create_product(env, headers)
    monkeypatch.setattr(marketplace_discovery, "_fetch_direct", lambda *args, **kwargs: None)

    def _no_key(_task=None):
        raise GeminiServiceError("Anahtar eksik.", code="missing_key", status_code=503)

    monkeypatch.setattr(marketplace_discovery, "get_client", _no_key)

    res = env.client.post(f"/api/products/{product_id}/competitors/discover", headers=headers)
    assert res.status_code == 503
    assert "elle ekleyebilirsiniz" in res.json()["detail"]


def test_discover_is_tenant_isolated(env):
    headers, _ = _register(env.client)
    product_id = _create_product(env, headers)
    intruder, _ = _register(env.client, "baska@example.com")
    res = env.client.post(f"/api/products/{product_id}/competitors/discover", headers=intruder)
    assert res.status_code == 404
