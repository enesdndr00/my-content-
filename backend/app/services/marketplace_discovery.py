"""Otomatik rakip bulma, en başarılı ürünü seçme ve müşteri yorumu okuma servisi.

Önce pazaryerinin (Trendyol / Hepsiburada) arama ve yorum uç noktalarına doğrudan
erişmeyi dener. Bot koruması (403/429) veya erişim engeli varsa otomatik olarak
Google Arama destekli Gemini ile pazaryerindeki en başarılı rakipleri ve müşteri
yorumlarını derler. Ardından her adayı `gemini_matcher` ile ürün eşleştirmesinden
geçirip en başarılı doğrudan rakibi işaretler.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal

import requests
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field

from app.models.product import Marketplace
from app.services.gemini_client import GEMINI_MODEL, GeminiServiceError, GeminiTask, get_client
from app.services.gemini_matcher import match_competitor, similarity_ratio

_HTTP_TIMEOUT_S = 10
_MAX_DISCOVER = 5
_MAX_REVIEWS_PER_COMPETITOR = 30
_TRENDYOL_SEARCH_URL = (
    "https://apigw.trendyol.com/discovery-web-searchgw-service/v2/api/infinite-scroll/sr"
)
_TRENDYOL_REVIEW_URL = (
    "https://apigw.trendyol.com/discovery-web-socialgw-service/api/review/{product_id}"
)
_HEPSIBURADA_SEARCH_URL = "https://www.hepsiburada.com/ara"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8",
}

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
_JSON_LD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>',
    re.IGNORECASE,
)


@dataclass
class DiscoveredCompetitor:
    competitor_name: str
    competitor_price: Decimal
    rating: float | None = None
    review_count: int | None = None
    is_best_seller: bool = False
    source_url: str | None = None
    reviews: list[str] = field(default_factory=list)
    similarity_score: float | None = None
    is_direct_competitor: bool | None = None
    key_differences: list[str] = field(default_factory=list)
    price_comparison_note: str | None = None


@dataclass(frozen=True)
class DiscoveryResult:
    source: Literal["marketplace_direct", "web_search"]
    competitors: list[DiscoveredCompetitor]
    best_seller_name: str | None
    note: str


class _WebCompetitorModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    competitor_name: str
    competitor_price: float
    rating: float | None = None
    review_count: int | None = None
    is_best_seller: bool = False
    reviews: list[str] = Field(default_factory=list)


class _WebDiscoveryModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    competitors: list[_WebCompetitorModel] = Field(default_factory=list)


_WEB_SEARCH_TASK = GeminiTask(
    service="marketplace_discovery",
    system_instruction=(
        "Sen Türkiye e-ticaret pazarında (Trendyol ve Hepsiburada) çalışan bir ürün araştırma asistanısın. "
        "Google Arama kullanarak verilen ürünün hedef pazaryerindeki gerçek rakip ürünlerini, "
        "özellikle en çok satan ve en yüksek puanlı (en başarılı) rakip ürünleri, güncel TL fiyatlarını "
        "ve bu ürünlere yapılmış gerçek müşteri yorumlarını/şikâyetlerini bul. "
        "Yalnızca geçerli bir JSON nesnesi döndür; başka açıklama yazma."
    ),
    schema=_WebDiscoveryModel,
    timeout_ms=45_000,
)


def _to_price(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount <= 0:
        return None
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _clean_name(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.replace("<", " ").replace(">", " ").split())
    return cleaned[:255]


def _clean_reviews(items: Any) -> list[str]:
    if not isinstance(items, list):
        return []
    out: list[str] = []
    for item in items:
        if not isinstance(item, str):
            continue
        text = " ".join(item.split())
        if text:
            out.append(text[:2000])
        if len(out) >= _MAX_REVIEWS_PER_COMPETITOR:
            break
    return out


# --- 1. Doğrudan pazaryeri erişimi ---


def _fetch_trendyol_reviews(session: requests.Session, product_id: Any) -> list[str]:
    if not product_id:
        return []
    try:
        res = session.get(
            _TRENDYOL_REVIEW_URL.format(product_id=product_id),
            params={
                "page": 0,
                "size": _MAX_REVIEWS_PER_COMPETITOR,
                "orderByDirection": "DESC",
                "orderByField": "Score",
            },
            timeout=_HTTP_TIMEOUT_S,
        )
        if res.status_code != 200:
            return []
        data = res.json()
    except Exception:
        return []
    content = data.get("result", {}).get("productReviews", {}).get("content", [])
    if not isinstance(content, list):
        return []
    comments = [
        item.get("comment", "")
        for item in content
        if isinstance(item, dict) and isinstance(item.get("comment"), str)
    ]
    return _clean_reviews(comments)


def _fetch_trendyol(
    query: str, max_items: int, *, session: requests.Session | None = None
) -> list[DiscoveredCompetitor] | None:
    http = session or requests.Session()
    http.headers.update(_HEADERS)
    try:
        res = http.get(
            _TRENDYOL_SEARCH_URL,
            params={
                "q": query,
                "sst": "BEST_SELLER",
                "pi": 1,
                "culture": "tr-TR",
                "storefrontId": 1,
            },
            timeout=_HTTP_TIMEOUT_S,
        )
        if res.status_code != 200:
            return None
        payload = res.json()
    except Exception:
        return None

    products = payload.get("result", {}).get("products", [])
    if not isinstance(products, list) or not products:
        return None

    found: list[DiscoveredCompetitor] = []
    for item in products:
        if not isinstance(item, dict):
            continue
        name = _clean_name(item.get("name"))
        price_obj = item.get("price") if isinstance(item.get("price"), dict) else {}
        price = _to_price(price_obj.get("sellingPrice") or price_obj.get("discountedPrice"))
        if not name or price is None:
            continue
        rating_obj = item.get("ratingScore") if isinstance(item.get("ratingScore"), dict) else {}
        avg = rating_obj.get("averageRating")
        cnt = rating_obj.get("totalCount")
        url_path = item.get("url")
        source_url = (
            f"https://www.trendyol.com{url_path}"
            if isinstance(url_path, str) and url_path.startswith("/")
            else None
        )
        reviews = _fetch_trendyol_reviews(http, item.get("id"))
        found.append(
            DiscoveredCompetitor(
                competitor_name=name,
                competitor_price=price,
                rating=float(avg) if isinstance(avg, (int, float)) else None,
                review_count=int(cnt) if isinstance(cnt, int) else None,
                source_url=source_url,
                reviews=reviews,
            )
        )
        if len(found) >= max_items:
            break
    return found or None


def _parse_json_ld_products(html: str, max_items: int) -> list[DiscoveredCompetitor]:
    found: list[DiscoveredCompetitor] = []
    for match in _JSON_LD_RE.finditer(html):
        try:
            data = json.loads(match.group(1))
        except Exception:
            continue
        nodes = data if isinstance(data, list) else [data]
        for node in nodes:
            if not isinstance(node, dict):
                continue
            elements = node.get("itemListElement")
            if isinstance(elements, list):
                for entry in elements:
                    product = entry.get("item") if isinstance(entry, dict) else None
                    if not isinstance(product, dict):
                        continue
                    name = _clean_name(product.get("name"))
                    offers = product.get("offers") if isinstance(product.get("offers"), dict) else {}
                    price = _to_price(offers.get("price"))
                    if not name or price is None:
                        continue
                    agg = (
                        product.get("aggregateRating")
                        if isinstance(product.get("aggregateRating"), dict)
                        else {}
                    )
                    rating = agg.get("ratingValue")
                    count = agg.get("reviewCount") or agg.get("ratingCount")
                    found.append(
                        DiscoveredCompetitor(
                            competitor_name=name,
                            competitor_price=price,
                            rating=float(rating) if rating is not None else None,
                            review_count=int(count) if count is not None else None,
                            source_url=product.get("url") if isinstance(product.get("url"), str) else None,
                        )
                    )
                    if len(found) >= max_items:
                        return found
    return found


def _fetch_hepsiburada(
    query: str, max_items: int, *, session: requests.Session | None = None
) -> list[DiscoveredCompetitor] | None:
    http = session or requests.Session()
    http.headers.update(_HEADERS)
    try:
        res = http.get(
            _HEPSIBURADA_SEARCH_URL,
            params={"q": query, "siralama": "coksatan"},
            timeout=_HTTP_TIMEOUT_S,
        )
        if res.status_code != 200:
            return None
    except Exception:
        return None
    items = _parse_json_ld_products(res.text, max_items)
    return items or None


def _fetch_direct(
    marketplace: Marketplace,
    query: str,
    max_items: int,
    *,
    session: requests.Session | None = None,
) -> list[DiscoveredCompetitor] | None:
    if marketplace == Marketplace.TRENDYOL:
        return _fetch_trendyol(query, max_items, session=session)
    if marketplace == Marketplace.HEPSIBURADA:
        return _fetch_hepsiburada(query, max_items, session=session)
    return None


# --- 2. Google Arama destekli Gemini yedek keşfi ---


def _extract_json_text(raw: str) -> str:
    text = raw.strip()
    block = _JSON_BLOCK_RE.search(text)
    if block:
        return block.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return text[start : end + 1]
    return text


def _discover_via_web_search(
    *,
    product_name: str,
    marketplace: Marketplace,
    category: str | None,
    max_items: int,
    client: Any = None,
) -> list[DiscoveredCompetitor]:
    active_client = client if client is not None else get_client(_WEB_SEARCH_TASK)
    category_line = f"Kategori: {category}\n" if category else ""
    prompt = (
        f"Hedef pazaryeri: {marketplace.value}\n"
        f"Satıcının ürünü: {product_name}\n"
        f"{category_line}"
        f"Görev: {marketplace.value} üzerinde bu ürünle rekabet eden en fazla {max_items} gerçek ürünü bul. "
        "İlk sıraya bu kategorideki en çok satan / en yüksek değerlendirme sayısına sahip en başarılı ürünü koy "
        "(is_best_seller: true). Her rakip için gerçek TL fiyatını, ortalama puanını (0-5), "
        "yorum sayısını ve bu ürüne ait gerçek müşteri yorumlarını/şikâyetlerini (her rakip için en az 5-10 anlamlı yorum) "
        "aşağıdaki JSON şemasında döndür:\n"
        '{"competitors": [{"competitor_name": "...", "competitor_price": 349.90, "rating": 4.6, '
        '"review_count": 1240, "is_best_seller": true, "reviews": ["...", "..."]}]}'
    )
    config = types.GenerateContentConfig(
        system_instruction=_WEB_SEARCH_TASK.system_instruction,
        temperature=0.0,
        tools=[types.Tool(google_search=types.GoogleSearch())],
    )
    try:
        response = active_client.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=config,
        )
    except GeminiServiceError:
        raise
    except Exception as exc:
        raise GeminiServiceError(
            "Otomatik rakip araması sırasında servise ulaşılamadı. Lütfen biraz sonra tekrar deneyin.",
            code="network",
            status_code=503,
            retryable=True,
        ) from exc

    raw_text = getattr(response, "text", None) or ""
    if not raw_text.strip():
        raise GeminiServiceError(
            "Otomatik rakip aramasından yanıt alınamadı.",
            code="empty_response",
            status_code=502,
            retryable=True,
        )
    try:
        parsed = _WebDiscoveryModel.model_validate_json(_extract_json_text(raw_text))
    except Exception as exc:
        raise GeminiServiceError(
            "Otomatik rakip araması beklenmeyen bir yanıt döndürdü.",
            code="invalid_response",
            status_code=502,
            retryable=False,
        ) from exc

    results: list[DiscoveredCompetitor] = []
    for item in parsed.competitors:
        name = _clean_name(item.competitor_name)
        price = _to_price(item.competitor_price)
        if not name or price is None:
            continue
        rating = item.rating if item.rating is not None and 0 <= item.rating <= 5 else None
        count = item.review_count if item.review_count is not None and item.review_count >= 0 else None
        results.append(
            DiscoveredCompetitor(
                competitor_name=name,
                competitor_price=price,
                rating=rating,
                review_count=count,
                is_best_seller=bool(item.is_best_seller),
                reviews=_clean_reviews(item.reviews),
            )
        )
        if len(results) >= max_items:
            break
    return results


# --- 3. Ürün eşleştirme ve en başarılı rakibi seçme ---


def _success_score(item: DiscoveredCompetitor) -> float:
    """Doğrudan rakip olma, benzerlik, puan ve yorum hacmine göre başarı puanı."""
    direct_bonus = 100.0 if item.is_direct_competitor else 0.0
    sim = (item.similarity_score or 0.0) * 50.0
    rating = (item.rating or 0.0) * 6.0
    volume = math.log10((item.review_count or 0) + 1) * 10.0
    best_hint = 8.0 if item.is_best_seller else 0.0
    return direct_bonus + sim + rating + volume + best_hint


def discover_competitors(
    *,
    product_name: str,
    marketplace: Marketplace,
    product_price: Decimal | None = None,
    category: str | None = None,
    max_competitors: int = 3,
    http_session: requests.Session | None = None,
    client: Any = None,
) -> DiscoveryResult:
    """Ürünü pazaryerinde eşleştirir, en başarılı rakibi bulur ve yorumlarını okur."""
    limit = max(1, min(max_competitors, _MAX_DISCOVER))
    source: Literal["marketplace_direct", "web_search"] = "marketplace_direct"

    candidates = _fetch_direct(marketplace, product_name, limit, session=http_session)
    if not candidates:
        source = "web_search"
        candidates = _discover_via_web_search(
            product_name=product_name,
            marketplace=marketplace,
            category=category,
            max_items=limit,
            client=client,
        )

    if not candidates:
        return DiscoveryResult(
            source=source,
            competitors=[],
            best_seller_name=None,
            note="Bu ürün için otomatik rakip bulunamadı. Aşağıdan elle ekleyebilirsiniz.",
        )

    for candidate in candidates:
        try:
            matched = match_competitor(
                product_name,
                candidate.competitor_name,
                product_price=product_price if product_price and product_price > 0 else None,
                competitor_price=candidate.competitor_price,
                category=category,
                client=client,
            )
            candidate.similarity_score = similarity_ratio(matched)
            candidate.is_direct_competitor = matched.is_direct_competitor
            candidate.key_differences = list(matched.key_differences)
            candidate.price_comparison_note = matched.price_comparison_note
        except GeminiServiceError:
            # Eşleştirme geçici olarak başarısız olursa bulunan rakip yine de kaydedilsin.
            candidate.similarity_score = None

    candidates.sort(key=_success_score, reverse=True)
    for idx, candidate in enumerate(candidates):
        candidate.is_best_seller = idx == 0

    best_name = candidates[0].competitor_name
    source_label = (
        f"{marketplace.value} üzerinden doğrudan"
        if source == "marketplace_direct"
        else f"{marketplace.value} web aramasıyla"
    )
    note = f"{len(candidates)} rakip {source_label} bulundu. En başarılı rakip: {best_name}."
    return DiscoveryResult(
        source=source,
        competitors=candidates,
        best_seller_name=best_name,
        note=note,
    )
