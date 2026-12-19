import math
import re
from decimal import Decimal
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.finance_engine import ProfitStatus

MAX_DIFFERENCES = 8
MAX_DIFFERENCE_LENGTH = 200
MAX_NOTE_LENGTH = 400
MAX_POINT_LENGTH = 200
MAX_POINTS_PER_ASPECT = 5


def _short_text(value: str, limit: int) -> str:
    text = " ".join(value.split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


class CompetitorMatchResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    is_direct_competitor: bool = Field(
        description="Rakip ürün, satıcının ürünüyle birebir muadil mi (aynı ürün tipi, gramaj, hacim, adet, kapasite ve materyal)?"
    )
    similarity_score: int = Field(
        ge=0,
        le=100,
        description="0-100 arası eşleşme puanı. Paket adedi, hacim, gramaj veya kapasite farkı varsa 75'i geçmemeli.",
    )
    key_differences: list[str] = Field(
        default_factory=list,
        description="Türkçe kısa farklar. Örn: 'Rakip ürün 500 ml, sizin ürününüz 750 ml'. Fark yoksa boş liste.",
    )
    price_comparison_note: str = Field(
        description="Birim veya adet farkını dikkate alan tek cümlelik Türkçe ticari not. Yeni fiyat hesaplama yapma.",
    )

    @field_validator("similarity_score", mode="before")
    @classmethod
    def score_in_range(cls, value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Eşleşme puanı sayı olmalıdır.")
        if value != value:
            raise ValueError("Eşleşme puanı geçerli bir sayı olmalıdır.")
        return int(round(min(max(value, 0), 100)))

    @field_validator("key_differences", mode="before")
    @classmethod
    def differences_clean(cls, value: object) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("Farklar liste olmalıdır.")
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str):
                continue
            text = _short_text(item, MAX_DIFFERENCE_LENGTH)
            key = text.casefold()
            if text and key not in seen:
                seen.add(key)
                cleaned.append(text)
        return cleaned[:MAX_DIFFERENCES]

    @field_validator("price_comparison_note", mode="before")
    @classmethod
    def note_clean(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Fiyat notu metin olmalıdır.")
        return _short_text(value, MAX_NOTE_LENGTH)


# --- Müşteri Şikâyet Analizi (özellik bazlı duygu analizi) ---


class ReviewAspect(str, Enum):
    SHIPPING = "Kargo & Paketleme"
    MATERIAL = "Malzeme Kalitesi"
    SIZE_FIT = "Beden/Ölçü Uyumu"
    VALUE = "Fiyat/Performans"
    DURABILITY = "Kullanım Ömrü"
    AS_DESCRIBED = "Ürün Açıklamasına Uygunluk"
    PERFORMANCE = "Kullanım & Performans"
    DESIGN = "Görünüm & Tasarım"
    SELLER = "Satıcı & Müşteri Hizmetleri"
    OTHER = "Diğer"


def _tr_fold(value: str) -> str:
    text = " ".join(value.split()).replace("İ", "i").replace("I", "ı")
    return text.casefold().replace("i\u0307", "i")


def _review_ids(value: object) -> list[int]:
    if not isinstance(value, list):
        return []
    ids: list[int] = []
    for item in value:
        if isinstance(item, bool):
            continue
        if isinstance(item, float) and item.is_integer():
            item = int(item)
        if isinstance(item, int):
            ids.append(item)
    return ids


def _dict_items(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, (dict, BaseModel))]


# Gemini'ye `response_schema` olarak giden şemalar. Gemini varsayılan değer kabul etmez;
# bu yüzden alanlarda `default` yoktur, eksik/bozuk değerler doğrulayıcılarda boşaltılır.


class ABSAEvidence(BaseModel):
    model_config = ConfigDict(extra="ignore")

    text: str = Field(
        description="Tek cümlelik Türkçe özet. Yorumlardaki ifadeye sadık kal; yorumda olmayan bilgi ekleme."
    )
    review_ids: list[int] = Field(
        description="Bu özeti doğrudan destekleyen yorumların 'id' numaraları. En az bir id zorunlu."
    )

    @field_validator("text", mode="before")
    @classmethod
    def text_clean(cls, value: object) -> str:
        return _short_text(value, MAX_POINT_LENGTH) if isinstance(value, str) else ""

    @field_validator("review_ids", mode="before")
    @classmethod
    def ids_clean(cls, value: object) -> list[int]:
        return _review_ids(value)


class ABSAModelAspect(BaseModel):
    model_config = ConfigDict(extra="ignore")

    aspect: ReviewAspect = Field(description="Yorumların değindiği ürün/hizmet başlığı.")
    positive_review_ids: list[int] = Field(
        description="Bu başlıkta olumlu görüş bildiren yorumların id numaraları."
    )
    negative_review_ids: list[int] = Field(
        description="Bu başlıkta şikâyet veya olumsuz görüş bildiren yorumların id numaraları."
    )
    complaints: list[ABSAEvidence] = Field(
        description="Bu başlıktaki somut müşteri şikâyetleri; her biri kanıt yorum id'leriyle."
    )
    strengths: list[ABSAEvidence] = Field(
        description="Bu başlıkta müşterilerin övdüğü özellikler; her biri kanıt yorum id'leriyle."
    )

    @field_validator("aspect", mode="before")
    @classmethod
    def aspect_known(cls, value: object) -> ReviewAspect:
        if isinstance(value, ReviewAspect):
            return value
        if isinstance(value, str):
            key = _tr_fold(value)
            for aspect in ReviewAspect:
                if _tr_fold(aspect.value) == key or aspect.name.casefold() == key:
                    return aspect
        return ReviewAspect.OTHER

    @field_validator("positive_review_ids", "negative_review_ids", mode="before")
    @classmethod
    def ids_clean(cls, value: object) -> list[int]:
        return _review_ids(value)

    @field_validator("complaints", "strengths", mode="before")
    @classmethod
    def points_clean(cls, value: object) -> list[object]:
        return _dict_items(value)


class ABSAModelResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    aspects: list[ABSAModelAspect] = Field(
        description="Yorumlarda geçen başlıklar. Yorumlarda hiç değinilmeyen başlığı ekleme."
    )

    @field_validator("aspects", mode="before")
    @classmethod
    def aspects_clean(cls, value: object) -> list[object]:
        return _dict_items(value)


# Arayüze ve rapora giden sonuç. Adetler ve oranlar Python'da hesaplanır.


class AspectSentimentItem(BaseModel):
    aspect: str
    positive_count: int = Field(ge=0)
    negative_count: int = Field(ge=0)
    complaint_ratio_pct: float = Field(ge=0, le=100)
    top_complaints: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)


class ABSAStatus(str, Enum):
    OK = "ok"
    NO_REVIEWS = "no_reviews"
    INSUFFICIENT_REVIEWS = "insufficient_reviews"


class ReviewABSAOutput(BaseModel):
    status: ABSAStatus
    message: str
    total_review_count: int = Field(ge=0)
    meaningful_review_count: int = Field(ge=0)
    analyzed_review_count: int = Field(ge=0)
    complaint_review_ratio_pct: float = Field(ge=0, le=100)
    content_hash: str
    aspects: list[AspectSentimentItem] = Field(default_factory=list)


# --- Ticari aksiyon planı (hibrit karar motoru) ---

ACTION_CARD_COUNT = 3
MAX_LISTING_TIPS = 5
MAX_TITLE_LENGTH = 90
MAX_STEP_LENGTH = 400
MAX_IMPACT_LENGTH = 300
MAX_SUMMARY_LENGTH = 400
MAX_TIP_LENGTH = 300

_TAG_RE = re.compile(r"<[^>]*>")
_TEXT_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def plain_text(value: object, limit: int) -> str:
    """HTML etiketi ve kontrol karakteri içermeyen, kısaltılmış düz metin."""
    if not isinstance(value, str):
        return ""
    text = _TAG_RE.sub(" ", value)
    text = _TEXT_CONTROL_RE.sub(" ", text).replace("<", " ").replace(">", " ")
    return _short_text(text, limit)


class StrategyType(str, Enum):
    FIYAT_KORU_KALITE_VURGULA = "FIYAT_KORU_KALITE_VURGULA"
    KONTROLLU_INDIRIM = "KONTROLLU_INDIRIM"
    PAKET_AVANTAJI_OLUSTUR = "PAKET_AVANTAJI_OLUSTUR"
    MALIYET_REVIZYONU = "MALIYET_REVIZYONU"


STRATEGY_LABELS: dict[StrategyType, str] = {
    StrategyType.FIYAT_KORU_KALITE_VURGULA: "Fiyatı Koru, Kaliteyi Öne Çıkar",
    StrategyType.KONTROLLU_INDIRIM: "Kontrollü İndirim",
    StrategyType.PAKET_AVANTAJI_OLUSTUR: "Paket Avantajı Oluştur",
    StrategyType.MALIYET_REVIZYONU: "Maliyetleri Gözden Geçir",
}


class ActionCardModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(description="Kısa ve net kart başlığı (en fazla 8 kelime).")
    action_step: str = Field(
        description="Satıcının bu hafta uygulayabileceği somut adım. Yalnızca verideki tutarları kullan."
    )
    expected_impact: str = Field(
        description="Beklenen ticari etki. Yeni kâr, marj veya yüzde hesabı uydurma."
    )
    suggested_price_tl: float = Field(
        description=(
            "Bu adım fiyat değişikliği içeriyorsa önerilen satış fiyatı (TL). "
            "En düşük önerilebilir fiyatın altında olamaz. Fiyat değişmiyorsa 0."
        )
    )

    @field_validator("title", mode="before")
    @classmethod
    def title_clean(cls, value: object) -> str:
        return plain_text(value, MAX_TITLE_LENGTH)

    @field_validator("action_step", mode="before")
    @classmethod
    def step_clean(cls, value: object) -> str:
        return plain_text(value, MAX_STEP_LENGTH)

    @field_validator("expected_impact", mode="before")
    @classmethod
    def impact_clean(cls, value: object) -> str:
        return plain_text(value, MAX_IMPACT_LENGTH)

    @field_validator("suggested_price_tl", mode="before")
    @classmethod
    def price_clean(cls, value: object) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return 0.0
        if not math.isfinite(value) or value <= 0:
            return 0.0
        return float(value)


class CommercialActionPlan(BaseModel):
    """Gemini'ye `response_schema` olarak giden ticari aksiyon planı."""

    model_config = ConfigDict(extra="ignore")

    recommended_strategy: StrategyType = Field(
        description="Yalnızca verideki 'izin_verilen_stratejiler' listesinden bir strateji."
    )
    strategy_summary: str = Field(
        description="Stratejinin neden seçildiğini anlatan 1-2 cümlelik sade Türkçe özet."
    )
    action_cards: list[ActionCardModel] = Field(
        description="Tam olarak 3 aksiyon kartı; en önemli adım ilk sırada."
    )
    listing_optimization_tips: list[str] = Field(
        description=(
            "Rakip şikâyetlerini fırsata çeviren 3-5 ürün başlığı/açıklama önerisi. "
            "Satıcının ürününde olduğu doğrulanmamış özelliği kesin vaat olarak yazma."
        )
    )

    @field_validator("recommended_strategy", mode="before")
    @classmethod
    def strategy_known(cls, value: object) -> StrategyType:
        if isinstance(value, StrategyType):
            return value
        if isinstance(value, str):
            key = value.strip().upper()
            for item in StrategyType:
                if item.value == key:
                    return item
        return StrategyType.FIYAT_KORU_KALITE_VURGULA

    @field_validator("strategy_summary", mode="before")
    @classmethod
    def summary_clean(cls, value: object) -> str:
        return plain_text(value, MAX_SUMMARY_LENGTH)

    @field_validator("action_cards", mode="before")
    @classmethod
    def cards_clean(cls, value: object) -> list[object]:
        return _dict_items(value)

    @field_validator("listing_optimization_tips", mode="before")
    @classmethod
    def tips_clean(cls, value: object) -> list[str]:
        if not isinstance(value, list):
            return []
        return [text for item in value if (text := plain_text(item, MAX_TIP_LENGTH))]


# Arayüze ve rapora giden plan. Fiyatlar ve kârlılık kontrolü Python'da yapılır.


class PriceCheck(BaseModel):
    sale_price: Decimal = Field(max_digits=12, decimal_places=2)
    net_profit: Decimal = Field(max_digits=14, decimal_places=2)
    net_margin_percent: Decimal = Field(max_digits=18, decimal_places=2)
    profit_status: ProfitStatus
    profit_status_label: str


class ActionCard(BaseModel):
    title: str
    action_step: str
    expected_impact: str
    suggested_price: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    price_check: PriceCheck | None = None
    price_adjusted: bool = False
    source: Literal["ai", "system"] = "ai"
    note: str | None = None


class CommercialActionPlanOutput(BaseModel):
    recommended_strategy: StrategyType
    strategy_label: str
    strategy_summary: str
    strategy_overridden: bool = False
    action_cards: list[ActionCard]
    listing_optimization_tips: list[str] = Field(default_factory=list)
    price_floor: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    min_recommended_price: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    max_safe_discount_pct: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    guard_notes: list[str] = Field(default_factory=list)
