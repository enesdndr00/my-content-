"""Ürün adından paket adedi, hacim, gramaj ve kapasite çıkarır. Yapay zekâ çağırmaz.

Bir boyutta birden fazla farklı değer bulunursa (ör. "500 ml + 250 ml hediye")
o boyut belirsiz sayılır ve karşılaştırmaya girmez.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from app.services.finance_engine import calculate_unit_price, percent_difference

VOLUME = "volume"
WEIGHT = "weight"
BATTERY = "battery"
STORAGE = "storage"

_LETTER = "a-zçğıöşüâîû"
# "4G" / "5G" bağlantı türüdür, gram değil.
_MIN_BARE_GRAM = Decimal("10")
_NUMBER = r"(\d{1,3}(?:\.\d{3})+|\d+(?:[.,]\d+)?)"

_UNITS: dict[str, tuple[str, Decimal]] = {
    "ml": (VOLUME, Decimal("1")),
    "cl": (VOLUME, Decimal("10")),
    "lt": (VOLUME, Decimal("1000")),
    "litre": (VOLUME, Decimal("1000")),
    "lıtre": (VOLUME, Decimal("1000")),
    "l": (VOLUME, Decimal("1000")),
    "mg": (WEIGHT, Decimal("0.001")),
    "gram": (WEIGHT, Decimal("1")),
    "gr": (WEIGHT, Decimal("1")),
    "g": (WEIGHT, Decimal("1")),
    "kilogram": (WEIGHT, Decimal("1000")),
    "kılogram": (WEIGHT, Decimal("1000")),
    "kilo": (WEIGHT, Decimal("1000")),
    "kılo": (WEIGHT, Decimal("1000")),
    "kg": (WEIGHT, Decimal("1000")),
    "mah": (BATTERY, Decimal("1")),
    "gb": (STORAGE, Decimal("1")),
    "tb": (STORAGE, Decimal("1000")),
}
_UNIT_ALT = "|".join(sorted(_UNITS, key=len, reverse=True))
_AMOUNT_RE = re.compile(rf"(?<![\d.,]){_NUMBER}\s*({_UNIT_ALT})(?![{_LETTER}])")

_PACK_PATTERNS = (
    re.compile(rf"(?<![\d.,])(\d{{1,3}})\s*['’`]?\s*(?:li|lı|lu|lü)(?![{_LETTER}])"),
    re.compile(rf"(?<![\d.,])(\d{{1,3}})\s*(?:adet|parça|pcs|paket)(?![{_LETTER}])"),
    re.compile(
        rf"(?<![\d.,])(\d{{1,3}})\s*[x×*]\s*(?={_NUMBER}\s*(?:{_UNIT_ALT})(?![{_LETTER}]))"
    ),
    re.compile(rf"(?:{_UNIT_ALT})\s*[x×*]\s*(\d{{1,3}})(?![\d.,])"),
)

_UNIT_PRICE_BASES: dict[str, tuple[Decimal, str]] = {
    VOLUME: (Decimal("1000"), "litre"),
    WEIGHT: (Decimal("1000"), "kilogram"),
}


@dataclass(frozen=True)
class ProductMeasure:
    pack_count: int | None = None
    amounts: dict[str, Decimal] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return self.pack_count is None and not self.amounts


@dataclass(frozen=True)
class UnitPriceComparison:
    basis: str
    my_unit_price: Decimal
    competitor_unit_price: Decimal
    difference_percent: Decimal
    note: str


def _normalize(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _to_decimal(raw: str) -> Decimal | None:
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
        raw = raw.replace(".", "")
    try:
        value = Decimal(raw.replace(",", "."))
    except InvalidOperation:
        return None
    return value if value.is_finite() and value > 0 else None


def parse_measure(name: str) -> ProductMeasure:
    text = _normalize(name or "")
    found: dict[str, set[Decimal]] = {}
    for match in _AMOUNT_RE.finditer(text):
        value = _to_decimal(match.group(1))
        unit = match.group(2)
        if value is None or (unit == "g" and value < _MIN_BARE_GRAM):
            continue
        dimension, factor = _UNITS[unit]
        found.setdefault(dimension, set()).add((value * factor).normalize())
    amounts = {dim: next(iter(values)) for dim, values in found.items() if len(values) == 1}

    packs: set[int] = set()
    for pattern in _PACK_PATTERNS:
        for match in pattern.finditer(text):
            count = int(match.group(1))
            if count > 0:
                packs.add(count)
    pack_count = next(iter(packs)) if len(packs) == 1 else None
    return ProductMeasure(pack_count=pack_count, amounts=amounts)


def _tr_number(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def format_amount(dimension: str, value: Decimal) -> str:
    if dimension == VOLUME:
        return f"{_tr_number(value / 1000)} L" if value >= 1000 else f"{_tr_number(value)} ml"
    if dimension == WEIGHT:
        return f"{_tr_number(value / 1000)} kg" if value >= 1000 else f"{_tr_number(value)} g"
    if dimension == STORAGE:
        return f"{_tr_number(value / 1000)} TB" if value >= 1000 else f"{_tr_number(value)} GB"
    return f"{_tr_number(value)} mAh"


def _pack_pair(mine: ProductMeasure, theirs: ProductMeasure) -> tuple[int, int] | None:
    if mine.pack_count is None and theirs.pack_count is None:
        return None
    return mine.pack_count or 1, theirs.pack_count or 1


def measure_differences(mine: ProductMeasure, theirs: ProductMeasure) -> list[str]:
    differences: list[str] = []
    packs = _pack_pair(mine, theirs)
    if packs is not None and packs[0] != packs[1]:
        differences.append(
            f"Rakip ürün {packs[1]}'li paket, sizin ürününüz {packs[0]}'li paket"
        )
    for dimension in (VOLUME, WEIGHT, BATTERY, STORAGE):
        my_value = mine.amounts.get(dimension)
        their_value = theirs.amounts.get(dimension)
        if my_value is None or their_value is None or my_value == their_value:
            continue
        differences.append(
            f"Rakip ürün {format_amount(dimension, their_value)}, "
            f"sizin ürününüz {format_amount(dimension, my_value)}"
        )
    return differences


def _tr_money(value: Decimal) -> str:
    whole, _, cents = f"{value:.2f}".partition(".")
    grouped = f"{int(whole):,}".replace(",", ".")
    return f"{grouped},{cents} TL"


def compare_unit_prices(
    mine: ProductMeasure,
    theirs: ProductMeasure,
    my_price: Decimal | None,
    competitor_price: Decimal | None,
) -> UnitPriceComparison | None:
    if my_price is None or competitor_price is None or my_price <= 0 or competitor_price <= 0:
        return None
    packs = _pack_pair(mine, theirs) or (1, 1)

    basis: tuple[Decimal, str] | None = None
    my_qty = their_qty = None
    for dimension, (per, label) in _UNIT_PRICE_BASES.items():
        if dimension in mine.amounts and dimension in theirs.amounts:
            basis = (per, label)
            my_qty = mine.amounts[dimension] * packs[0]
            their_qty = theirs.amounts[dimension] * packs[1]
            break
    if basis is None:
        if packs[0] == packs[1]:
            return None
        basis = (Decimal("1"), "adet")
        my_qty, their_qty = Decimal(packs[0]), Decimal(packs[1])
    if my_qty == their_qty:
        return None

    per, label = basis
    my_unit = calculate_unit_price(my_price, my_qty, per)
    their_unit = calculate_unit_price(competitor_price, their_qty, per)
    if my_unit <= 0:
        return None
    diff = percent_difference(my_unit, their_unit)
    if diff < 0:
        verdict = f"rakip {label} başına %{_tr_number(-diff)} daha ucuz"
    elif diff > 0:
        verdict = f"rakip {label} başına %{_tr_number(diff)} daha pahalı"
    else:
        verdict = f"{label} başına fiyatlar eşit"
    note = (
        f"Paket büyüklüğü farklı. {label.capitalize()} fiyatı: rakip {_tr_money(their_unit)}, "
        f"siz {_tr_money(my_unit)}; {verdict}."
    )
    return UnitPriceComparison(
        basis=label,
        my_unit_price=my_unit,
        competitor_unit_price=their_unit,
        difference_percent=diff,
        note=note,
    )
