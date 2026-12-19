"""Analiz raporunu Excel'in Türkçe ayarlarıyla doğrudan açılan CSV'ye çevirir.

Türkçe Excel ondalıkta virgül, sütun ayırıcıda noktalı virgül bekler. Dosya
UTF-8 BOM ile başlar; `sep=;` satırı eklenmez çünkü Excel o satırı görünce
BOM'u yok sayar ve Türkçe karakterler bozulur.
"""

import csv
import io
import re
import unicodedata
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import quote

from app.schemas.analysis import AnalysisRunResponse

CSV_HEADERS = ("Bölüm", "Başlık", "Değer", "Birim", "Açıklama")
_TR_TZ = timezone(timedelta(hours=3))
# Excel bu karakterlerle başlayan hücreyi formül olarak çalıştırabilir.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_SLUG_RE = re.compile(r"[^a-z0-9]+")
_ASCII_TABLE = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")

Row = tuple[str, str, str, str, str]


def _text(value: object) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).split())
    if text.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def _number(value: Decimal | float | int | None, places: int = 2) -> str:
    if value is None:
        return ""
    return f"{Decimal(str(value)):.{places}f}".replace(".", ",")


def _yes_no(value: bool) -> str:
    return "Evet" if value else "Hayır"


def _local_time(value: datetime) -> str:
    moment = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return moment.astimezone(_TR_TZ).strftime("%d.%m.%Y %H:%M")


def _row(section: str, title: str, value: str = "", unit: str = "", note: object = None) -> Row:
    return (section, _text(title), value, unit, _text(note))


def build_report_rows(report: AnalysisRunResponse, marketplace: str | None, category: str | None) -> list[Row]:
    rows: list[Row] = []
    fin = report.financial_summary
    market = report.market_position
    complaints = report.complaint_analysis
    plan = report.action_plan

    section = "Rapor Bilgisi"
    rows += [
        _row(section, "Rapor No", str(report.report_id)),
        _row(section, "Ürün", _text(report.product_name)),
        _row(section, "Pazaryeri", _text(marketplace)),
        _row(section, "Kategori", _text(category)),
        _row(section, "Analiz Tarihi", _local_time(report.created_at), "Türkiye saati"),
    ]

    section = "Kârlılık"
    rows += [
        _row(section, "Satış Fiyatı", _number(fin.current_price), "TL"),
        _row(section, "Net Kâr (adet başı)", _number(fin.net_profit), "TL"),
        _row(section, "Net Kâr Marjı", _number(fin.net_margin_percent), "%"),
        _row(section, "Kârlılık Durumu", _text(fin.profit_status_label)),
        _row(section, "Pazaryeri Komisyonu (KDV dahil)", _number(fin.commission_total), "TL"),
        _row(section, "Ödenecek KDV", _number(fin.net_vat), "TL"),
        _row(section, "Zarar Etmeme Sınırı", _number(fin.breakeven_price), "TL", fin.breakeven_note),
        _row(
            section,
            "En Düşük Önerilen Fiyat",
            _number(fin.min_recommended_price),
            "TL",
            fin.min_recommended_note or "Kritik marj sınırının (%10) altına düşmeyen en düşük fiyat.",
        ),
        _row(section, "%15 Kâr İçin Fiyat", _number(fin.recommended_price_15), "TL"),
        _row(section, "%25 Kâr İçin Fiyat", _number(fin.recommended_price_25), "TL"),
        _row(section, "Güvenli İndirim Payı", _number(fin.max_safe_discount_pct, 0), "%"),
    ]

    section = "Pazar Konumu"
    rows += [
        _row(section, "Rakip Sayısı", str(market.competitor_count), "adet", market.note),
        _row(section, "Birebir Muadil Rakip", str(market.direct_competitor_count), "adet"),
        _row(section, "En Ucuz Rakip Fiyatı", _number(market.cheapest_price), "TL"),
        _row(section, "Ortalama Rakip Fiyatı", _number(market.average_price), "TL"),
        _row(
            section,
            "Fiyatınızın En Ucuz Rakibe Göre Farkı",
            _number(market.our_price_vs_cheapest_pct),
            "%",
            "Pozitifse sizin fiyatınız daha yüksek.",
        ),
    ]

    section = "Rakipler"
    for item in report.competitors:
        parts = [
            f"Eşleşme puanı: {item.similarity_score}/100",
            f"Birebir muadil: {_yes_no(item.is_direct_competitor)}",
            f"Fiyat farkınız: %{_number(item.our_price_difference_pct)}",
        ]
        if item.below_our_floor:
            parts.append("Rakip fiyatı zarar etmeme sınırınızın altında")
        if item.key_differences:
            parts.append("Farklar: " + "; ".join(item.key_differences))
        if item.price_comparison_note:
            parts.append(item.price_comparison_note)
        rows.append(_row(section, item.competitor_name, _number(item.competitor_price), "TL", " | ".join(parts)))

    section = "Müşteri Şikâyet Analizi"
    filtered_out = max(complaints.total_review_count - complaints.meaningful_review_count, 0)
    rows += [
        _row(section, "Toplam Yorum", str(complaints.total_review_count), "adet", complaints.message),
        _row(section, "Elenen Yorum", str(filtered_out), "adet", "Kısa, tekrar veya yalnızca teşekkür içeren yorumlar."),
        _row(section, "Anlamlı Yorum", str(complaints.meaningful_review_count), "adet"),
        _row(section, "İncelenen Yorum", str(complaints.analyzed_review_count), "adet"),
        _row(section, "Şikâyet İçeren Yorum Oranı", _number(complaints.complaint_review_ratio_pct, 1), "%"),
    ]
    for aspect in complaints.aspects:
        parts = [f"Olumlu: {aspect.positive_count}", f"Olumsuz: {aspect.negative_count}"]
        if aspect.top_complaints:
            parts.append("Şikâyetler: " + "; ".join(aspect.top_complaints))
        if aspect.strengths:
            parts.append("Övülenler: " + "; ".join(aspect.strengths))
        rows.append(_row(section, aspect.aspect, _number(aspect.complaint_ratio_pct, 1), "% şikâyet", " | ".join(parts)))

    section = "Ticari Strateji"
    rows.append(_row(section, "Önerilen Strateji", _text(plan.strategy_label), "", plan.strategy_summary))
    for index, card in enumerate(plan.action_cards, start=1):
        note = f"{card.action_step} Beklenen etki: {card.expected_impact}"
        if card.price_check is not None:
            note += (
                f" Bu fiyatta net kâr {_number(card.price_check.net_profit)} TL"
                f" (%{_number(card.price_check.net_margin_percent)})."
            )
        if card.note:
            note += f" {card.note}"
        unit = "TL" if card.suggested_price is not None else ""
        rows.append(_row(section, f"Aksiyon {index}: {card.title}", _number(card.suggested_price), unit, note))
    for index, tip in enumerate(plan.listing_optimization_tips, start=1):
        rows.append(_row("İlan Önerileri", f"Öneri {index}", "", "", tip))
    for note in plan.guard_notes:
        rows.append(_row("Güvenlik Kontrolleri", "Fiyat Koruması", "", "", note))
    return rows


def build_report_csv(report: AnalysisRunResponse, marketplace: str | None, category: str | None) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(CSV_HEADERS)
    writer.writerows(build_report_rows(report, marketplace, category))
    return buffer.getvalue().encode("utf-8-sig")


def _ascii_slug(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value.translate(_ASCII_TABLE))
    ascii_text = folded.encode("ascii", "ignore").decode("ascii").lower()
    return _SLUG_RE.sub("-", ascii_text).strip("-")[:60].rstrip("-") or "urun"


def report_filename(report_id: int, product_name: str) -> str:
    return f"fiyatradar-rapor-{report_id}-{_ascii_slug(product_name)}.csv"


def content_disposition(report_id: int, product_name: str) -> str:
    """ASCII yedek adı + Türkçe karakterli UTF-8 adı (RFC 6266)."""
    fallback = report_filename(report_id, product_name)
    readable = f"FiyatRadar Rapor {report_id} - {' '.join(product_name.split())[:80]}.csv"
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(readable, safe='')}"
