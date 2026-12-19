"""Yorum ön-filtresi. Yapay zekâ çağırmaz.

HTML, emoji ve fazla boşluk temizlenir. Aynı metin tekilleştirilir.
15 karakterden kısa yorumlar ile yalnızca dolgu ifadelerden oluşanlar elenir.
Kalan listeden SHA-256 parmak izi üretilir; aynı veri seti tekrar işlenmesin diye.
"""

import hashlib
import html
import re
import unicodedata
from dataclasses import dataclass

MIN_REVIEW_LENGTH = 15
_HASH_VERSION = "v1"

_SCRIPT_RE = re.compile(
    r"<(script|style)\b[^>]*>.*?(</\1>|$)",
    re.IGNORECASE | re.DOTALL,
)
_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ZW_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff\u00ad\u2066-\u2069]")
_EMOJI_RE = re.compile(
    "["
    "\U0001F1E0-\U0001F1FF"
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\U00002600-\U000026FF"
    "\U00002700-\U000027BF"
    "\U00002B00-\U00002BFF"
    "\U0000FE00-\U0000FE0F"
    "\U0001F3FB-\U0001F3FF"
    "\u200d"
    "\u20e3"
    "]+",
    flags=re.UNICODE,
)
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_FOLD_TABLE = str.maketrans("ışğüöç", "isguoc")

# Yalnızca bu sözcüklerden (ve bağlaçlardan) oluşan yorum bilgi taşımaz.
_FILLER_TOKENS = frozenset(
    {
        "tesekkurler",
        "tesekkur",
        "tesekkurlerim",
        "tsk",
        "tskr",
        "ederim",
        "ederiz",
        "cok",
        "guzel",
        "guzeldi",
        "guzelmis",
        "guzeldir",
        "guzeller",
        "hizli",
        "hizliydi",
        "hizlica",
        "kargo",
        "kargom",
        "kargonuz",
        "harika",
        "harikaydi",
        "harikalar",
        "harikamis",
        "harikadir",
        "begendim",
        "begendik",
        "begendi",
        "urun",
        "urunler",
        "urununuz",
        "iyi",
        "iyiydi",
        "geldi",
        "ulasti",
        "elime",
        "elimize",
        "zamaninda",
        "sorunsuz",
        "sorunsuzdu",
        "elinize",
        "saglik",
        "satici",
        "saticiya",
        "saticiyi",
    }
)
_NEUTRAL_TOKENS = frozenset(
    {
        "ve",
        "ile",
        "bir",
        "bu",
        "su",
        "de",
        "da",
        "ki",
        "mi",
        "mu",
        "ama",
        "fakat",
        "ancak",
        "icin",
        "gibi",
        "daha",
        "gayet",
        "gercekten",
        "pek",
        "en",
        "o",
        "tam",
    }
)
# Puan ve övgü kalıpları. Şikâyet cümlesinin içinde geçerlerse cümle durur;
# yorum yalnızca bunlardan oluşuyorsa elenir.
_RATING_TOKENS = frozenset(
    {
        "numara",
        "puan",
        "yildiz",
        "yildizli",
        "tavsiye",
        "herkese",
        "memnunum",
        "memnun",
        "super",
        "mukemmel",
        "muhtesem",
        "begendigim",
        "begeniyorum",
    }
)


@dataclass(frozen=True)
class ReviewFilterResult:
    cleaned_reviews: list[str]
    total_count: int
    kept_count: int
    dropped_count: int
    duplicate_count: int
    short_count: int
    filler_count: int
    empty_count: int
    content_hash: str


def clean_review_text(value: str) -> str:
    """HTML, emoji, görünmez karakter ve fazla boşluğu temizler."""
    text = unicodedata.normalize("NFKC", value)
    text = text.replace("\u00a0", " ").replace("\u2007", " ").replace("\u202f", " ")
    text = _SCRIPT_RE.sub(" ", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = _SCRIPT_RE.sub(" ", text)
    text = _TAG_RE.sub(" ", text)
    text = _EMOJI_RE.sub(" ", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "So")
    text = _ZW_RE.sub("", text)
    text = _CONTROL_RE.sub(" ", text)
    return " ".join(text.split())


def content_hash_for_reviews(cleaned_reviews: list[str]) -> str:
    """Sıra ve büyük/küçük harf farkını yok sayan SHA-256 parmak izi."""
    keys = sorted(_normalize(review) for review in cleaned_reviews)
    payload = _HASH_VERSION + "\n" + "\n".join(keys)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def filter_meaningful_reviews(reviews: list[str]) -> ReviewFilterResult:
    """Dolgu, kısa ve mükerrer yorumları eler. Toplam ve elenen sayıyı döndürür."""
    total = len(reviews)
    duplicate_count = 0
    short_count = 0
    filler_count = 0
    empty_count = 0
    cleaned: list[str] = []
    seen: set[str] = set()

    for review in reviews:
        if not isinstance(review, str):
            empty_count += 1
            continue
        display = clean_review_text(review)
        key = _normalize(display)
        if not key:
            empty_count += 1
            continue
        if key in seen:
            duplicate_count += 1
            continue
        seen.add(key)
        if _is_filler(key):
            filler_count += 1
            continue
        if len(display) < MIN_REVIEW_LENGTH:
            short_count += 1
            continue
        cleaned.append(display)

    dropped = duplicate_count + short_count + filler_count + empty_count
    return ReviewFilterResult(
        cleaned_reviews=cleaned,
        total_count=total,
        kept_count=len(cleaned),
        dropped_count=dropped,
        duplicate_count=duplicate_count,
        short_count=short_count,
        filler_count=filler_count,
        empty_count=empty_count,
        content_hash=content_hash_for_reviews(cleaned),
    )


def _match_key(text: str) -> str:
    """Türkçe büyük harf ve klavye farkını (ı/i, ş, ğ) tek anahtara indirger."""
    folded = text.replace("İ", "i").replace("I", "ı").casefold()
    folded = folded.replace("i\u0307", "i")
    return folded.translate(_FOLD_TABLE)


def _normalize(text: str) -> str:
    return " ".join(_TOKEN_RE.findall(_match_key(text)))


def text_match_key(text: str) -> str:
    """Büyük harf, Türkçe karakter ve noktalama farkını yok sayan karşılaştırma anahtarı."""
    return _normalize(text)


def _is_filler(normalized: str) -> bool:
    for token in normalized.split():
        if len(token) <= 1 or token.isdigit():
            continue
        if token in _FILLER_TOKENS or token in _NEUTRAL_TOKENS or token in _RATING_TOKENS:
            continue
        return False
    return True
