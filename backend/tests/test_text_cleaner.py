"""Yorum ön-filtresi: dolgu ve kısa yorum elenir, şikâyet korunur, tekrar tekilleşir."""

import pytest

from app.services.text_cleaner import (
    MIN_REVIEW_LENGTH,
    clean_review_text,
    content_hash_for_reviews,
    filter_meaningful_reviews,
)

FILLER_REVIEWS = [
    "Teşekkürler",
    "hızlı kargo",
    "TEŞEKKÜRLER!!!",
    "Çok güzel ürün tavsiye ederim",
    "Kargo hızlıydı, teşekkürler 🙏",
    "Çok iyi teşekkürler",
    "Hızlı geldi teşekkürler",
    "Sorunsuz elime ulaştı",
    "Elinize sağlık güzel ürün",
    "Ürün elime ulaştı teşekkür ederim",
    "Gayet iyi, tavsiye ederim",
    "Teşekkürler satıcıya",
    "10 numara 5 yıldız",
    "Süper ürün, herkese tavsiye ederim. Teşekkürler.",
    "Tam zamanında geldi, teşekkürler",
]

COMPLAINT_REVIEWS = [
    "Ürün kırık geldi, kutu ezikti",
    "Hızlı kargo ama ürün kırık geldi",
    "Kargo çok geç geldi, iki hafta bekledim",
    "Paketleme çok kötüydü kutu yırtık",
    "İyi değil, hiç beğenmedim açıkçası",
    "Beden küçük geldi bir büyük alın",
    "Teşekkürler ama kapak sızdırıyor",
    "Tavsiye etmem, şarjı yarım gün gidiyor",
    "Satıcı iade talebime cevap vermedi",
    "Güzel görünüyor fakat kumaşı çok ince",
]


@pytest.mark.parametrize("review", FILLER_REVIEWS)
def test_filler_reviews_are_dropped(review):
    result = filter_meaningful_reviews([review])
    assert result.kept_count == 0 and result.cleaned_reviews == []
    assert result.filler_count + result.short_count == 1


@pytest.mark.parametrize("review", COMPLAINT_REVIEWS)
def test_complaints_are_kept_even_with_filler_words(review):
    result = filter_meaningful_reviews([review])
    assert result.cleaned_reviews == [review]
    assert result.dropped_count == 0


def test_short_reviews_are_dropped_by_length():
    short = "Kırık geldi"  # 11 karakter, bilgi var ama sınırın altında
    exactly = "Kapak kırıktı!!"  # 15 karakter
    assert len(short) < MIN_REVIEW_LENGTH == len(exactly)
    result = filter_meaningful_reviews([short, exactly])
    assert result.short_count == 1
    assert result.cleaned_reviews == [exactly]


def test_length_is_measured_after_cleaning():
    padded = "   Kötü    ürün  😡😡😡😡😡  "
    assert len(padded) >= MIN_REVIEW_LENGTH
    result = filter_meaningful_reviews([padded])
    assert result.short_count == 1 and result.kept_count == 0


def test_duplicates_are_deduplicated_case_and_punctuation_insensitive():
    reviews = [
        "Ürün kırık geldi, kutu ezikti",
        "ürün kırık geldi kutu ezikti",
        "ÜRÜN KIRIK GELDİ, KUTU EZİKTİ!!!",
        "Urun kirik geldi kutu ezikti",  # Türkçe karaktersiz klavye
        "<b>Ürün kırık geldi</b>, kutu ezikti 😡",
    ]
    result = filter_meaningful_reviews(reviews)
    assert result.cleaned_reviews == ["Ürün kırık geldi, kutu ezikti"]
    assert result.duplicate_count == 4
    assert result.total_count == 5 and result.dropped_count == 4


def test_counts_add_up_on_mixed_batch():
    reviews = [
        *COMPLAINT_REVIEWS[:3],
        COMPLAINT_REVIEWS[0],
        "Teşekkürler",
        "hızlı kargo",
        "Kötü",
        "",
        "   ",
        None,
        "<script>alert(1)</script>",
    ]
    result = filter_meaningful_reviews(reviews)
    assert result.total_count == len(reviews)
    assert result.kept_count == 3
    assert result.duplicate_count == 1
    assert result.empty_count == 4  # boş, boşluk, None, yalnız betik
    assert result.kept_count + result.dropped_count == result.total_count
    assert result.dropped_count == (
        result.duplicate_count + result.short_count + result.filler_count + result.empty_count
    )


def test_order_is_preserved_and_first_occurrence_wins():
    reviews = [COMPLAINT_REVIEWS[2], COMPLAINT_REVIEWS[0], COMPLAINT_REVIEWS[2].upper()]
    assert filter_meaningful_reviews(reviews).cleaned_reviews == [COMPLAINT_REVIEWS[2], COMPLAINT_REVIEWS[0]]


def test_html_and_scripts_are_stripped():
    text = clean_review_text('<p onclick="x()">Kapak <i>sızdırıyor</i></p><script>alert("x")</script>&amp; leke')
    assert text == "Kapak sızdırıyor & leke"
    assert "<" not in text and "script" not in text


def test_encoded_html_cannot_smuggle_tags():
    assert clean_review_text("&lt;img src=x onerror=alert(1)&gt;Kutu yırtık geldi") == "Kutu yırtık geldi"


def test_invisible_and_control_characters_are_removed():
    assert clean_review_text("Kutu\u200b ez\u00adik\x07 geldi\u00a0bugün") == "Kutu ezik geldi bugün"


def test_content_hash_ignores_order_and_case_but_not_content():
    a = ["Kapak sızdırıyor maalesef", "Kutu ezik geldi bugün"]
    b = ["kutu ezik geldi bugün", "KAPAK SIZDIRIYOR MAALESEF"]
    assert content_hash_for_reviews(a) == content_hash_for_reviews(b)
    assert content_hash_for_reviews(a) != content_hash_for_reviews(a[:1])
    assert len(content_hash_for_reviews(a)) == 64


def test_filler_only_batch_hashes_like_empty_batch():
    """Tamamı elenen iki farklı dolgu seti aynı (boş) parmak izini üretir; tekrar analiz edilmez."""
    first = filter_meaningful_reviews(["Teşekkürler", "hızlı kargo"])
    second = filter_meaningful_reviews(["Çok güzel ürün", "Tavsiye ederim"])
    assert first.content_hash == second.content_hash == content_hash_for_reviews([])
