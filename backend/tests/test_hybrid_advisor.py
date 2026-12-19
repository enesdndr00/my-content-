import json
import random
import threading
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.schemas.ai_schemas import (
    ABSAModelResponse,
    ABSAStatus,
    CommercialActionPlan,
    CompetitorMatchResult,
    ReviewABSAOutput,
    StrategyType,
)
from app.services import gemini_absa, gemini_matcher
from app.services import hybrid_advisor as ha
from app.services.finance_engine import (
    ProfitStatus,
    apply_discount,
    calculate_breakeven_price,
    calculate_unit_economics,
    max_safe_discount_percent,
)

D = Decimal

TERMOS = ha.ProductInput(
    name="Çift Cidarlı Çelik Termos 750 ml",
    category="Mutfak",
    marketplace="Trendyol",
    current_price=D("349.90"),
    purchase_cost=D("150.00"),
    vat_rate=D("20"),
    commission_rate=D("18"),
    shipping_cost=D("35.00"),
    packaging_cost=D("5.00"),
)
LOSS = ha.ProductInput(
    name="Kablosuz Kulaklık",
    category="Elektronik",
    marketplace="Hepsiburada",
    current_price=D("200.00"),
    purchase_cost=D("300.00"),
    vat_rate=D("20"),
    commission_rate=D("15"),
)
IMPOSSIBLE = ha.ProductInput(
    name="Deneme Ürünü",
    category=None,
    marketplace="Trendyol",
    current_price=D("100.00"),
    purchase_cost=D("50.00"),
    vat_rate=D("20"),
    commission_rate=D("95"),
)
NO_REVIEWS = ReviewABSAOutput(
    status=ABSAStatus.NO_REVIEWS,
    message="Yorum yok.",
    total_review_count=0,
    meaningful_review_count=0,
    analyzed_review_count=0,
    complaint_review_ratio_pct=0,
    content_hash="x",
)


def _critical_product() -> ha.ProductInput:
    floor = calculate_breakeven_price(D("150.00"), D("20"), D("18"), D("35.00"), D("5.00")).floor.sale_price
    product = ha.ProductInput(**{**TERMOS.__dict__, "current_price": floor + D("5.00")})
    assert ha.build_financial_summary(product).profit_status == ProfitStatus.CRITICAL_MARGIN
    return product


def _card(title="Kaliteyi öne çıkarın", step="Ürün görsellerini yenileyin.", impact="Güven artar.", price=0.0):
    return {"title": title, "action_step": step, "expected_impact": impact, "suggested_price_tl": price}


def _plan(strategy="FIYAT_KORU_KALITE_VURGULA", cards=None, tips=None, summary="Ürününüz kârlı, fiyatı koruyun."):
    return CommercialActionPlan.model_validate(
        {
            "recommended_strategy": strategy,
            "strategy_summary": summary,
            "action_cards": cards
            if cards is not None
            else [_card("Birinci adım"), _card("İkinci adım"), _card("Üçüncü adım")],
            "listing_optimization_tips": tips
            if tips is not None
            else ["Başlıkta 'sızdırmaz kapak' güvencesini belirtin.", "Açıklamaya kutu içeriğini ekleyin."],
        }
    )


def _guard(product, plan, complaints=NO_REVIEWS):
    return ha.apply_plan_guards(plan, product, ha.build_financial_summary(product), complaints)


# --- Finansal özet ---


def test_financial_summary_matches_finance_engine():
    fin = ha.build_financial_summary(TERMOS)
    eco = calculate_unit_economics(D("349.90"), D("150.00"), D("20"), D("18"), D("35.00"), D("5.00"))
    plan = calculate_breakeven_price(D("150.00"), D("20"), D("18"), D("35.00"), D("5.00"))
    assert fin.net_profit == eco.net_profit and fin.net_margin_percent == eco.net_margin_percent
    assert fin.breakeven_price == plan.floor.sale_price
    assert fin.recommended_price_15 == plan.margin_15.sale_price


def test_min_recommended_price_is_lowest_price_with_ten_percent_margin():
    fin = ha.build_financial_summary(TERMOS)
    limit = fin.min_recommended_price
    assert limit >= fin.breakeven_price
    at = calculate_unit_economics(limit, D("150.00"), D("20"), D("18"), D("35.00"), D("5.00"))
    below = calculate_unit_economics(limit - D("0.01"), D("150.00"), D("20"), D("18"), D("35.00"), D("5.00"))
    assert at.net_margin_percent >= 10 and below.net_margin_percent < 10


def test_max_safe_discount_never_crosses_limit():
    fin = ha.build_financial_summary(TERMOS)
    pct = fin.max_safe_discount_pct
    assert pct >= 1
    assert apply_discount(fin.current_price, pct) >= fin.min_recommended_price
    assert apply_discount(fin.current_price, pct + 1) < fin.min_recommended_price


def test_max_safe_discount_zero_when_price_below_limit():
    assert max_safe_discount_percent(D("100"), D("120")) == 0
    assert ha.build_financial_summary(LOSS).max_safe_discount_pct == 0


def test_impossible_costs_have_no_recommendable_price():
    fin = ha.build_financial_summary(IMPOSSIBLE)
    assert fin.breakeven_price is None and fin.min_recommended_price is None
    assert ha.allowed_strategies(fin) == [StrategyType.MALIYET_REVIZYONU]


def test_allowed_strategies_by_profit_status():
    assert ha.allowed_strategies(ha.build_financial_summary(LOSS)) == [StrategyType.MALIYET_REVIZYONU]
    critical = ha.allowed_strategies(ha.build_financial_summary(_critical_product()))
    assert StrategyType.KONTROLLU_INDIRIM not in critical
    assert StrategyType.KONTROLLU_INDIRIM in ha.allowed_strategies(ha.build_financial_summary(TERMOS))


# --- Plan denetimi: taban fiyat koruması ---


def test_card_price_below_floor_is_raised_to_safe_limit():
    fin = ha.build_financial_summary(TERMOS)
    plan = _plan(cards=[_card("Fiyatı rakibe eşitleyin", price=150.0), _card("İki"), _card("Üç")])
    out = _guard(TERMOS, plan)
    card = out.action_cards[0]
    assert card.suggested_price == fin.min_recommended_price
    assert card.price_adjusted and "düzeltildi" in card.note
    assert card.price_check.net_profit >= 0
    assert card.price_check.net_margin_percent >= 10
    assert out.guard_notes


def test_card_price_below_limit_on_critical_product_is_replaced():
    product = _critical_product()
    fin = ha.build_financial_summary(product)
    plan = _plan(cards=[_card("Fiyat kır", price=float(fin.breakeven_price)), _card("İki"), _card("Üç")])
    out = _guard(product, plan)
    titles = [card.title for card in out.action_cards]
    assert "Fiyat kır" not in titles
    assert all(c.suggested_price is None or c.suggested_price >= fin.min_recommended_price for c in out.action_cards)
    assert any(c.suggested_price == fin.min_recommended_price for c in out.action_cards)


def test_valid_card_price_keeps_profit_check():
    plan = _plan(cards=[_card("Fiyatı koru", price=399.9), _card("İki"), _card("Üç")])
    card = _guard(TERMOS, plan).action_cards[0]
    assert card.suggested_price == D("399.90") and not card.price_adjusted
    assert card.price_check.profit_status == ProfitStatus.HEALTHY
    assert card.source == "ai"


@pytest.mark.parametrize(
    "text",
    [
        "Fiyatı 99 TL'ye indirin.",
        "Rakip gibi ₺120 seviyesine çekin.",
        "Fiyatı 150,50 TL yapın.",
        "Rakibin fiyatı 1.299,90 TL değil 89 lira.",
    ],
)
def test_text_with_amount_below_limit_replaces_card(text):
    plan = _plan(cards=[_card("Riskli adım", step=text), _card("İki"), _card("Üç")])
    out = _guard(TERMOS, plan)
    assert "Riskli adım" not in [c.title for c in out.action_cards]
    assert len(out.action_cards) == 3
    assert any("sistemin önerisiyle" in note for note in out.guard_notes)


def test_text_with_amount_above_limit_is_kept():
    plan = _plan(cards=[_card("Premium konum", step="Fiyatı 1.299,90 TL olan setle birlikte sunun."), _card("İki"), _card("Üç")])
    assert _guard(TERMOS, plan).action_cards[0].title == "Premium konum"


def test_unsafe_discount_percent_is_rejected():
    fin = ha.build_financial_summary(TERMOS)
    too_much = int(fin.max_safe_discount_pct) + 5
    plan = _plan(
        "KONTROLLU_INDIRIM",
        cards=[
            _card("Büyük indirim", step=f"Hafta sonu %{too_much} indirim yapın."),
            _card("Yüzde ile", step=f"Fiyatı yüzde {too_much} düşürün."),
            _card("Güvenli indirim", step="Kısa süreli %1 indirim kampanyası yapın."),
        ],
    )
    titles = [c.title for c in _guard(TERMOS, plan).action_cards]
    assert "Büyük indirim" not in titles and "Yüzde ile" not in titles
    assert "Güvenli indirim" in titles


def test_percent_not_about_discount_is_ignored():
    plan = _plan(cards=[_card("Memnuniyet", step="Müşterilerin %95'i kaliteyi övüyor; bunu vurgulayın."), _card("İki"), _card("Üç")])
    assert _guard(TERMOS, plan).action_cards[0].title == "Memnuniyet"


def test_forbidden_strategy_is_overridden_on_loss():
    plan = _plan("KONTROLLU_INDIRIM", cards=[_card("İndirim yap"), _card("İki"), _card("Üç")], summary="İndirim yapın.")
    out = _guard(LOSS, plan)
    assert out.recommended_strategy == StrategyType.MALIYET_REVIZYONU
    assert out.strategy_overridden and out.strategy_label == "Maliyetleri Gözden Geçir"
    assert all(card.source == "system" for card in out.action_cards)
    assert "zarar" in out.strategy_summary
    fin = ha.build_financial_summary(LOSS)
    assert out.action_cards[0].suggested_price == fin.min_recommended_price


def test_loss_product_ai_cards_without_price_get_price_fix_card():
    plan = _plan("MALIYET_REVIZYONU")
    out = _guard(LOSS, plan)
    fin = ha.build_financial_summary(LOSS)
    assert len(out.action_cards) == 3
    assert out.action_cards[0].suggested_price == fin.min_recommended_price
    assert out.action_cards[0].price_check.profit_status == ProfitStatus.HEALTHY


def test_impossible_product_cards_have_no_price():
    plan = _plan("FIYAT_KORU_KALITE_VURGULA", cards=[_card("Fiyat", price=500.0), _card("İki"), _card("Üç")])
    out = _guard(IMPOSSIBLE, plan)
    assert out.recommended_strategy == StrategyType.MALIYET_REVIZYONU
    assert all(card.suggested_price is None for card in out.action_cards)
    assert out.price_floor is None


def test_cards_are_always_three_and_unique():
    few = _guard(TERMOS, _plan(cards=[_card("Tek adım")]))
    assert len(few.action_cards) == 3 and few.action_cards[0].title == "Tek adım"
    many = _guard(TERMOS, _plan(cards=[_card(f"Adım {i}") for i in range(6)]))
    assert [c.title for c in many.action_cards] == ["Adım 0", "Adım 1", "Adım 2"]
    dup = _guard(TERMOS, _plan(cards=[_card("Aynı Başlık"), _card("aynı başlık"), _card("Başka")]))
    assert len({c.title.casefold() for c in dup.action_cards}) == 3


def test_html_in_ai_text_is_stripped():
    plan = _plan(cards=[_card("<b>Kalın</b> başlık", step="<script>alert(1)</script>Görselleri yenileyin."), _card("İki"), _card("Üç")])
    card = _guard(TERMOS, plan).action_cards[0]
    assert "<" not in card.title + card.action_step and "Kalın başlık" == card.title


def test_unsafe_tips_dropped_and_fallback_tips_from_complaints():
    complaints = ReviewABSAOutput(
        status=ABSAStatus.OK,
        message="ok",
        total_review_count=3,
        meaningful_review_count=3,
        analyzed_review_count=3,
        complaint_review_ratio_pct=66.7,
        content_hash="h",
        aspects=[
            {
                "aspect": "Kargo & Paketleme",
                "positive_count": 1,
                "negative_count": 2,
                "complaint_ratio_pct": 66.7,
                "top_complaints": ["Kutu ezik geliyor"],
                "strengths": [],
            }
        ],
    )
    out = _guard(TERMOS, _plan(tips=["Fiyatı 50 TL yapın ve başlığa yazın."]), complaints)
    assert len(out.listing_optimization_tips) == 1
    assert "Kutu ezik geliyor" in out.listing_optimization_tips[0]


def test_unsafe_summary_replaced_by_system_text():
    out = _guard(TERMOS, _plan(summary="Fiyatı 100 TL'ye çekin."))
    assert "100 TL" not in out.strategy_summary and "kârlı" in out.strategy_summary


@pytest.mark.parametrize("product", [TERMOS, LOSS, IMPOSSIBLE])
def test_no_recommended_price_ever_below_floor(product):
    """Kabul kriteri: rastgele model çıktılarında hiçbir fiyat önerisi tabanın altına inmez."""
    rng = random.Random(42)
    fin = ha.build_financial_summary(product)
    strategies = [item.value for item in StrategyType]
    for _ in range(200):
        cards = [
            _card(
                f"Adım {i}",
                step=f"Fiyatı {rng.uniform(1, 600):.2f} TL yapın." if rng.random() < 0.3 else "Görselleri yenileyin.",
                price=rng.choice([0.0, rng.uniform(1, 600), -5.0, float("nan")]),
            )
            for i in range(rng.randint(0, 5))
        ]
        out = _guard(product, _plan(rng.choice(strategies), cards=cards))
        assert len(out.action_cards) == 3
        assert out.recommended_strategy in ha.allowed_strategies(fin)
        for card in out.action_cards:
            if card.suggested_price is None:
                continue
            assert fin.breakeven_price is not None
            assert card.suggested_price >= fin.breakeven_price
            assert card.suggested_price >= fin.min_recommended_price
            assert card.price_check.net_profit >= 0


# --- Yardımcılar ---


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1.299,90", D("1299.90")),
        ("1299.90", D("1299.90")),
        ("1.299", D("1299")),
        ("1,299.90", D("1299.90")),
        ("149,5", D("149.5")),
        ("89", D("89")),
    ],
)
def test_parse_amount(raw, expected):
    assert ha.parse_amount(raw) == expected


def test_format_tl():
    assert ha.format_tl(D("1299.9")) == "1.299,90 TL"
    assert ha.format_tl(D("5")) == "5,00 TL"


def test_input_hash_stable_and_sensitive():
    a = ha.CompetitorInput(1, "Rakip A", D("300.00"), review_hash="h1")
    b = ha.CompetitorInput(2, "Rakip B", D("320.00"))
    base = ha.analysis_input_hash(TERMOS, [a, b])
    assert base == ha.analysis_input_hash(TERMOS, [b, a])
    assert base == ha.analysis_input_hash(TERMOS, [ha.CompetitorInput(9, "rakip  a", D("300.00"), review_hash="h1"), b])
    assert base != ha.analysis_input_hash(TERMOS, [ha.CompetitorInput(1, "Rakip A", D("300.00"), review_hash="h2"), b])
    assert base != ha.analysis_input_hash(TERMOS, [a])
    cheaper = ha.ProductInput(**{**TERMOS.__dict__, "purchase_cost": D("140.00")})
    assert base != ha.analysis_input_hash(cheaper, [a, b])


def _insight(cid, price, direct):
    fin = ha.build_financial_summary(TERMOS)
    match = CompetitorMatchResult(
        is_direct_competitor=direct, similarity_score=90 if direct else 50, key_differences=[], price_comparison_note="Not."
    )
    return ha.build_competitor_insight(ha.CompetitorInput(cid, f"R{cid}", D(price)), match, fin)


def test_market_position_prefers_direct_competitors():
    fin = ha.build_financial_summary(TERMOS)
    market = ha.build_market_position(fin, [_insight(1, "200.00", False), _insight(2, "330.00", True)])
    assert market.basis == "direct" and market.cheapest_price == D("330.00")
    assert market.our_price_vs_cheapest_pct > 0 and not market.cheapest_below_floor


def test_market_position_flags_competitor_below_floor():
    fin = ha.build_financial_summary(TERMOS)
    market = ha.build_market_position(fin, [_insight(1, "150.00", False)])
    assert market.basis == "similar" and market.cheapest_below_floor
    assert "zarar" in market.note and "benzer" in market.note
    assert ha.build_market_position(fin, []).basis == "none"


# --- Uçtan uca akış (sahte Gemini) ---


class SchemaFakeClient:
    """Paralel çağrılarda sıra yerine yanıt şemasına göre cevap veren sahte istemci."""

    def __init__(self, plan=None):
        self.calls = []
        self.lock = threading.Lock()
        self.plan = plan or _plan()
        self.models = self

    def generate_content(self, *, model, contents, config):
        with self.lock:
            self.calls.append({"schema": config.response_schema, "contents": contents})
        schema = config.response_schema
        if schema is CompetitorMatchResult:
            parsed = CompetitorMatchResult(
                is_direct_competitor=True, similarity_score=88, key_differences=[], price_comparison_note="Benzer ürün."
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
            parsed = self.plan
        return SimpleNamespace(
            parsed=parsed,
            text=parsed.model_dump_json(),
            candidates=[SimpleNamespace(finish_reason="STOP")],
            prompt_feedback=None,
        )

    def count(self, schema):
        return sum(1 for call in self.calls if call["schema"] is schema)


@pytest.fixture(autouse=True)
def _fresh_caches():
    gemini_matcher.clear_match_cache()
    gemini_absa.clear_absa_cache()
    yield
    gemini_matcher.clear_match_cache()
    gemini_absa.clear_absa_cache()


REVIEWS = (
    "Kutu ezik geldi, termosun kapağı çizilmişti.",
    "Kargo paketi çok kötüydü, ürün hasarlı geldi.",
    "Sıcak tutma süresi gayet iyi, beğendim.",
)


def test_run_hybrid_analysis_prompt_carries_floor_constraint():
    client = SchemaFakeClient()
    competitors = [
        ha.CompetitorInput(1, "Rakip Termos 750 ml", D("329.90"), REVIEWS, "h1"),
        ha.CompetitorInput(2, "Başka Termos 750 ml", D("299.90")),
    ]
    result = ha.run_hybrid_analysis(TERMOS, competitors, client=client, sleep=lambda _s: None)
    assert client.count(CompetitorMatchResult) == 2
    assert client.count(ABSAModelResponse) == 1
    assert client.count(CommercialActionPlan) == 1

    prompt = next(c["contents"] for c in client.calls if c["schema"] is CommercialActionPlan)
    floor_tl = ha.format_tl(result.financial.breakeven_price)
    assert f"Zarar etmeme taban fiyatı {floor_tl}'dir; kesinlikle {floor_tl} altında fiyat önerme" in prompt
    data = json.loads(prompt.split("<veri>\n", 1)[1].rsplit("\n</veri>", 1)[0])
    assert data["kisitlar"]["zarar_etmeme_taban_fiyati_tl"] == f"{result.financial.breakeven_price:.2f}"
    assert "alis_maliyeti" not in prompt and "150.00" not in prompt
    assert data["rakip_musteri_sikayetleri"]["basliklar"][0]["sikayetler"] == ["Kutu ezik geliyor"]
    assert len(result.plan.action_cards) == 3
    assert result.market.basis == "direct"


def test_run_without_competitors_calls_only_plan():
    client = SchemaFakeClient()
    result = ha.run_hybrid_analysis(TERMOS, [], client=client, sleep=lambda _s: None)
    assert [c["schema"] for c in client.calls] == [CommercialActionPlan]
    assert result.complaints.status == ABSAStatus.NO_REVIEWS
    assert result.market.basis == "none"


def test_only_five_most_recent_competitors_used():
    client = SchemaFakeClient()
    competitors = [ha.CompetitorInput(i, f"Rakip {i}", D("300.00")) for i in range(8)]
    result = ha.run_hybrid_analysis(TERMOS, competitors, client=client, sleep=lambda _s: None)
    assert client.count(CompetitorMatchResult) == ha.MAX_COMPETITORS
    assert len(result.competitors) == ha.MAX_COMPETITORS
