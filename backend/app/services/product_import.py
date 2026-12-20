"""Toplu ürün içe aktarma (CSV).

Excel'den kaydedilen dosyalar için: `;` veya `,` ayırıcı, UTF-8 veya Windows Türkçe
(cp1254) kodlama, `1.299,90` ve `1299,90` gibi Türkçe sayılar kabul edilir.
Her satır ürün kurallarıyla (`ProductCreate`) ayrı doğrulanır. Geçerli satırlar
tek işlemde kaydedilir; hatalı ve mükerrer satırlar satır numarasıyla raporlanır.
"""

import csv
import io
import re
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.product import Product
from app.schemas.product import ProductCreate, ProductImportIssue, ProductImportResponse

MAX_BYTES = 300_000
MAX_ROWS = 500

# Sütun adları büyük/küçük harf, Türkçe karakter ve boşluk farkı gözetilmeden eşleşir.
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "name": ("urunadi", "urun", "name", "ad"),
    "marketplace": ("pazaryeri", "marketplace", "platform"),
    "sku": ("stokkodu", "sku", "kod"),
    "category": ("kategori", "category"),
    "purchase_cost": ("alismaliyeti", "maliyet", "alis", "purchasecost"),
    "current_price": ("satisfiyati", "satisfiyat", "fiyat", "currentprice"),
    "vat_rate": ("kdvorani", "kdv", "vatrate"),
    "commission_rate": ("komisyonorani", "komisyon", "commissionrate"),
    "shipping_cost": ("kargogideri", "kargo", "shippingcost"),
    "packaging_cost": ("paketlemegideri", "paketleme", "packagingcost"),
    "campaign_discount_percent": ("kampanyaindirimi", "kampanya", "campaigndiscount"),
    "ad_cost_per_unit": ("reklamgideri", "reklam", "adcost"),
    "return_rate_percent": ("iadeorani", "iade", "returnrate"),
    "return_cost_per_return": ("iadegideri", "iadebasinagider", "returncost"),
}
REQUIRED_COLUMNS = (
    "name",
    "marketplace",
    "purchase_cost",
    "current_price",
    "vat_rate",
    "commission_rate",
)
TEXT_COLUMNS = frozenset({"name", "marketplace", "sku", "category"})

COLUMN_LABELS = {
    "name": "Ürün adı",
    "marketplace": "Pazaryeri",
    "sku": "Stok kodu",
    "category": "Kategori",
    "purchase_cost": "Alış maliyeti",
    "current_price": "Satış fiyatı",
    "vat_rate": "KDV oranı",
    "commission_rate": "Komisyon oranı",
    "shipping_cost": "Kargo gideri",
    "packaging_cost": "Paketleme gideri",
    "campaign_discount_percent": "Kampanya indirimi",
    "ad_cost_per_unit": "Reklam gideri",
    "return_rate_percent": "İade oranı",
    "return_cost_per_return": "İade başına gider",
}

TEMPLATE_HEADER = (
    "Ürün Adı;Pazaryeri;Stok Kodu;Kategori;Alış Maliyeti;Satış Fiyatı;KDV Oranı;"
    "Komisyon Oranı;Kargo Gideri;Paketleme Gideri;Kampanya İndirimi;Reklam Gideri;"
    "İade Oranı;İade Başına Gider"
)
TEMPLATE_EXAMPLE = (
    "Çelik Termos 750 ml;Trendyol;TRM-750;Mutfak;150,00;349,90;20;18;35;5;;;;"
)

_TR_FOLD = str.maketrans("ığüşöç", "igusoc")
_NON_ALNUM = re.compile(r"[^a-z0-9]")


class ImportRejected(ValueError):
    """Dosyanın tamamı kabul edilmez (boş, çok büyük, sütun eksik vb.)."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def _fold(text: str) -> str:
    lowered = text.replace("I", "ı").replace("İ", "i").lower()
    return _NON_ALNUM.sub("", lowered.translate(_TR_FOLD))


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1254"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("cp1254", errors="replace")


def _column_index(header: list[str]) -> dict[str, int]:
    folded = [_fold(cell) for cell in header]
    found: dict[str, int] = {}
    for field, aliases in COLUMN_ALIASES.items():
        for index, name in enumerate(folded):
            if name and name in aliases:
                found.setdefault(field, index)
                break
    missing = [COLUMN_LABELS[field] for field in REQUIRED_COLUMNS if field not in found]
    if missing:
        raise ImportRejected(422, f"Dosyada şu sütunlar eksik: {', '.join(missing)}.")
    return found


def _clean_number(text: str) -> str:
    """Türkçe sayıyı Decimal'in okuyacağı biçime çevirir: `1.299,90` → `1299.90`."""
    value = text.replace(" ", "").replace("₺", "").replace("TL", "").replace("%", "")
    if "," in value:
        value = value.replace(".", "").replace(",", ".")
    return value


def _payload(cells: list[str], index: dict[str, int]) -> dict[str, str | None]:
    values: dict[str, str | None] = {}
    for field, position in index.items():
        raw = cells[position].strip() if position < len(cells) else ""
        if not raw:
            values[field] = None
        elif field in TEXT_COLUMNS:
            values[field] = raw
        else:
            values[field] = _clean_number(raw)
    return values


def _message(exc: ValidationError | ValueError) -> str:
    if isinstance(exc, ValidationError):
        raw = str(exc.errors()[0].get("msg", "geçersiz değer"))
    else:
        raw = str(exc)
    return raw.removeprefix("Value error, ")


def _parse_row(values: dict[str, str | None]) -> ProductCreate:
    for field in REQUIRED_COLUMNS:
        if values.get(field) is None:
            raise ValueError(f"{COLUMN_LABELS[field]} boş bırakılamaz.")
    clean = {key: value for key, value in values.items() if value is not None}
    return ProductCreate.model_validate(clean)


@dataclass
class _Row:
    line: int
    cells: list[str]


def _rows(text: str) -> tuple[list[str], list[_Row]]:
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = ";" if first_line.count(";") >= first_line.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header: list[str] | None = None
    rows: list[_Row] = []
    for cells in reader:
        line = reader.line_num
        if not any(cell.strip() for cell in cells):
            continue
        if header is None:
            header = cells
            continue
        rows.append(_Row(line=line, cells=cells))
    if header is None:
        raise ImportRejected(422, "Yüklenen dosya boş.")
    return header, rows


def import_products_csv(db: Session, user_id: int, raw: bytes) -> ProductImportResponse:
    if not raw.strip():
        raise ImportRejected(422, "Yüklenen dosya boş.")
    if len(raw) > MAX_BYTES:
        raise ImportRejected(413, "Dosya en fazla 300 KB olabilir.")

    header, rows = _rows(_decode(raw))
    index = _column_index(header)
    if len(rows) > MAX_ROWS:
        raise ImportRejected(422, f"Tek seferde en fazla {MAX_ROWS} ürün içe aktarılabilir.")

    existing = {
        (marketplace.value, sku.casefold())
        for marketplace, sku in db.execute(
            select(Product.marketplace, Product.sku).where(
                Product.user_id == user_id,
                Product.sku.is_not(None),
            )
        )
    }
    seen: set[tuple[str, str]] = set()
    created: list[Product] = []
    skipped: list[ProductImportIssue] = []
    errors: list[ProductImportIssue] = []

    for row in rows:
        values = _payload(row.cells, index)
        label = values.get("name")
        try:
            data = _parse_row(values)
        except (ValidationError, ValueError) as exc:
            errors.append(ProductImportIssue(line=row.line, name=label, message=_message(exc)))
            continue

        key = (data.marketplace.value, data.sku.casefold()) if data.sku else None
        if key is not None and key in existing:
            skipped.append(
                ProductImportIssue(
                    line=row.line,
                    name=data.name,
                    message="Bu pazaryerinde aynı stok koduyla kayıtlı bir ürününüz zaten var.",
                )
            )
            continue
        if key is not None and key in seen:
            skipped.append(
                ProductImportIssue(
                    line=row.line,
                    name=data.name,
                    message="Dosyada aynı pazaryeri ve stok koduyla daha önce bir satır var.",
                )
            )
            continue
        if key is not None:
            seen.add(key)
        created.append(Product(user_id=user_id, **data.model_dump()))

    if created:
        db.add_all(created)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise ImportRejected(
                409,
                "İçe aktarma sırasında çakışan bir stok kodu bulundu. Dosyayı kontrol edip tekrar deneyin.",
            )

    return ProductImportResponse(
        total_rows=len(rows),
        created=len(created),
        skipped=skipped,
        errors=errors,
    )
