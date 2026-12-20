"""Faz 16: kampanya, reklam ve iade giderleri ile toplu Excel/CSV içe aktarma."""

from decimal import Decimal

import pytest

from app.services.finance_engine import (
    calculate_breakeven_price,
    calculate_target_price,
    calculate_unit_economics,
    expected_return_cost,
)

D = Decimal
SAMPLE = {
    "name": "Çift Cidarlı Çelik Termos 750 ml",
    "marketplace": "Trendyol",
    "purchase_cost": "150.00",
    "current_price": "349.90",
    "vat_rate": "20",
    "commission_rate": "18",
    "shipping_cost": "35.00",
    "packaging_cost": "5.00",
}
CSV_HEADER = (
    "Ürün Adı;Pazaryeri;Stok Kodu;Kategori;Alış Maliyeti;Satış Fiyatı;KDV Oranı;Komisyon Oranı;"
    "Kargo Gideri;Paketleme Gideri;Kampanya İndirimi;Reklam Gideri;İade Oranı;İade Başına Gider"
)


def _econ(price, **options):
    return calculate_unit_economics(
        D(str(price)), D("150"), D("20"), D("18"), D("35"), D("5"), **options
    )


# --- Kâr motoru ---


def test_zero_options_keep_the_original_result():
    base = calculate_unit_economics(D("349.90"), D("150"), D("20"), D("18"), D("35"), D("5"))
    explicit = calculate_unit_economics(
        D("349.90"), D("150"), D("20"), D("18"), D("35"), D("5"),
        campaign_discount_percent=D("0"), ad_cost=D("0"), return_cost=D("0"),
    )
    assert base == explicit


def test_campaign_discount_reduces_the_paid_price_and_the_commission_base():
    plain = _econ("349.90")
    campaign = _econ("349.90", campaign_discount_percent=D("10"))
    assert campaign.sale_price == D("349.90")
    assert campaign.paid_price == D("314.91")
    assert campaign.commission_amount == D("56.68")  # 314,91 × %18
    assert campaign.net_profit < plain.net_profit


def test_ad_cost_is_kdv_inclusive_so_only_the_ex_vat_part_hits_profit():
    plain = _econ("349.90")
    with_ad = _econ("349.90", ad_cost=D("60"))
    # 60 TL KDV dahil reklam: 10 TL KDV indirime girer, net kâr 50 TL düşer.
    assert plain.net_profit - with_ad.net_profit == D("50.00")


def test_expected_return_cost_is_rate_times_cost_per_return():
    assert expected_return_cost(D("10"), D("100")) == D("10.00")
    assert expected_return_cost(D("0"), D("100")) == D("0.00")
    with pytest.raises(ValueError):
        expected_return_cost(D("150"), D("100"))


def test_campaign_of_one_hundred_percent_is_rejected():
    with pytest.raises(ValueError, match="%100'den küçük"):
        _econ("349.90", campaign_discount_percent=D("100"))


SCENARIOS = [
    {"campaign_discount_percent": D("10"), "ad_cost": D("20"), "return_cost": D("8")},
    {"campaign_discount_percent": D("0"), "ad_cost": D("12.50"), "return_cost": D("0")},
    {"campaign_discount_percent": D("25"), "ad_cost": D("0"), "return_cost": D("15")},
]


@pytest.mark.parametrize("options", SCENARIOS)
def test_breakeven_floor_is_the_lowest_price_with_no_loss_under_every_option(options):
    floor = calculate_breakeven_price(D("150"), D("20"), D("18"), D("35"), D("5"), **options).floor.sale_price
    assert floor is not None
    assert _econ(floor, **options).net_profit >= 0
    assert _econ(floor - D("0.01"), **options).net_profit < 0


@pytest.mark.parametrize("options", SCENARIOS)
def test_margin_targets_hold_with_options_and_fail_one_cent_below(options):
    target = calculate_target_price(
        D("150"), D("20"), D("18"), D("35"), D("5"), target_margin=D("15"), **options
    ).sale_price
    assert target is not None
    assert _econ(target, **options).net_margin_percent >= D("15")
    assert _econ(target - D("0.01"), **options).net_margin_percent < D("15")


# --- Ürün API ---


def test_optional_costs_are_stored_and_change_the_saved_snapshot(api):
    headers, _ = api.register("kampanya@test.com")
    plain = api.create_product(headers, sku="A-1")
    loaded = api.create_product(
        headers,
        sku="A-2",
        campaign_discount_percent="10",
        ad_cost_per_unit="60",
        return_rate_percent="5",
        return_cost_per_return="100",
    )
    assert loaded["campaign_discount_percent"] == "10.00"
    assert loaded["return_cost_per_return"] == "100.00"
    assert loaded["finance"]["net_profit"] < plain["finance"]["net_profit"]


def test_product_snapshot_and_simulator_agree_on_the_floor_price(api):
    headers, _ = api.register("tutarli@test.com")
    options = {
        "campaign_discount_percent": "10",
        "ad_cost_per_unit": "60",
        "return_rate_percent": "5",
        "return_cost_per_return": "100",
    }
    product = api.create_product(headers, sku="T-1", **options)
    simulated = api.client.post(
        "/api/finance/simulate",
        json={
            "sale_price": "349.90",
            "purchase_cost": "150.00",
            "vat_rate": "20",
            "commission_rate": "18",
            "shipping_cost": "35.00",
            "packaging_cost": "5.00",
            **options,
        },
        headers=headers,
    )
    assert simulated.status_code == 200, simulated.text
    body = simulated.json()
    assert body["paid_price"] == "314.91"
    assert body["ad_cost"] == "60.00"
    assert body["return_cost"] == "5.00"
    assert body["breakeven_price"] == product["finance"]["breakeven_price"]


@pytest.mark.parametrize(
    "field, value, message",
    [
        ("campaign_discount_percent", "100", "Kampanya indirimi %100'den küçük olmalıdır."),
        ("return_rate_percent", "150", "İade oranı 0 ile 100 arasında olmalıdır."),
        ("ad_cost_per_unit", "-5", "Reklam gideri negatif olamaz."),
        ("return_cost_per_return", "abc", "İade başına gider geçerli bir sayı olmalıdır."),
    ],
)
def test_invalid_optional_costs_are_rejected(api, field, value, message):
    headers, _ = api.register(f"gecersiz-{field}@test.com")
    res = api.client.post("/api/products", json={**SAMPLE, field: value}, headers=headers)
    assert res.status_code == 422
    assert message in res.text


def test_optional_costs_can_be_cleared_with_null(api):
    headers, _ = api.register("temizle@test.com")
    product = api.create_product(headers, ad_cost_per_unit="60", campaign_discount_percent="10")
    res = api.client.put(
        f"/api/products/{product['id']}",
        json={"ad_cost_per_unit": None, "campaign_discount_percent": None},
        headers=headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["ad_cost_per_unit"] is None
    assert res.json()["campaign_discount_percent"] is None


# --- Fazlar arası tutarlılık: analiz, Genel Bakış, önbellek ---

LOADED = {
    "campaign_discount_percent": "10",
    "ad_cost_per_unit": "60",
    "return_rate_percent": "5",
    "return_cost_per_return": "100",
}


def test_analysis_report_uses_the_same_floor_as_the_product_card(api):
    headers, _ = api.register("analiz-tutarli@test.com")
    product = api.create_product(headers, sku="AN-1", **LOADED)
    api.add_competitor(headers, product["id"])
    res = api.client.post(f"/api/analysis/run/{product['id']}", headers=headers)
    assert res.status_code == 200, res.text
    summary = res.json()["financial_summary"]
    assert summary["breakeven_price"] == product["finance"]["breakeven_price"]
    assert summary["net_profit"] == product["finance"]["net_profit"]


def test_dashboard_flags_a_product_that_ad_cost_pushes_into_loss(api):
    headers, _ = api.register("genel-bakis@test.com")
    api.create_product(headers, sku="GB-1")
    risky = api.create_product(headers, sku="GB-2", ad_cost_per_unit="150")
    assert risky["finance"]["profit_status"] == "LOSS"
    body = api.client.get("/api/reports/dashboard-summary", headers=headers).json()
    items = {item["product_id"]: item for item in body["risky_products"]}
    assert list(items) == [risky["id"]]
    assert items[risky["id"]]["breakeven_price"] == risky["finance"]["breakeven_price"]


def test_analysis_cache_key_changes_with_campaign_but_not_for_empty_options():
    from app.services.hybrid_advisor import ProductInput, analysis_input_hash

    base = dict(
        name="Termos", category=None, marketplace="Trendyol", current_price=D("349.90"),
        purchase_cost=D("150"), vat_rate=D("20"), commission_rate=D("18"),
    )
    plain = analysis_input_hash(ProductInput(**base), [])
    zero = analysis_input_hash(ProductInput(**base, campaign_discount_percent=D("0")), [])
    campaign = analysis_input_hash(ProductInput(**base, campaign_discount_percent=D("10")), [])
    assert plain == zero
    assert plain != campaign


# --- Toplu içe aktarma ---


def _csv(*lines: str) -> bytes:
    return ("\n".join((CSV_HEADER, *lines)) + "\n").encode("utf-8")


def _post_import(api, headers, raw: bytes, content_type: str = "text/csv; charset=utf-8"):
    return api.client.post(
        "/api/products/import",
        content=raw,
        headers={**headers, "Content-Type": content_type},
    )


def test_import_saves_valid_rows_and_reports_skipped_and_failed_rows(api):
    headers, _ = api.register("toplu@test.com")
    api.create_product(headers, sku="MEVCUT-1")
    raw = _csv(
        "Çelik Termos 750 ml;Trendyol;TRM-750;Mutfak;150,00;349,90;20;18;35;5;;;;",
        "Kulaklık;Hepsiburada;KLK-1;Elektronik;1.299,90;1.999,00;20;15;0;0;10;50;5;80",
        "Yanlış Pazar;Amazon;X-1;;100;200;20;10;0;0;;;;",
        "Mükerrer;Trendyol;MEVCUT-1;;100;200;20;10;0;0;;;;",
        "Dosya İçi;Trendyol;TRM-750;;100;200;20;10;0;0;;;;",
        "Eksik Fiyat;Trendyol;EKS-1;;100;;20;10;0;0;;;;",
    )
    res = _post_import(api, headers, raw)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total_rows"] == 6
    assert body["created"] == 2
    assert [item["line"] for item in body["skipped"]] == [5, 6]
    assert [item["line"] for item in body["errors"]] == [4, 7]
    assert "Pazaryeri" in body["errors"][0]["message"]
    assert body["errors"][1]["message"] == "Satış fiyatı boş bırakılamaz."

    skus = {item["sku"] for item in api.client.get("/api/products", headers=headers).json()}
    assert skus == {"MEVCUT-1", "TRM-750", "KLK-1"}


def test_turkish_decimals_and_optional_costs_are_read_from_the_file(api):
    headers, _ = api.register("ondalik@test.com")
    res = _post_import(
        api,
        headers,
        _csv("Kulaklık;Hepsiburada;KLK-2;;1.299,90;1.999,00;20;15;0;0;10;50;5;80"),
    )
    assert res.json()["created"] == 1
    product = api.client.get("/api/products", headers=headers).json()[0]
    assert product["purchase_cost"] == "1299.90"
    assert product["campaign_discount_percent"] == "10.00"
    assert product["return_cost_per_return"] == "80.00"


def test_comma_separated_english_headers_are_accepted(api):
    headers, _ = api.register("virgul@test.com")
    raw = (
        "name,marketplace,purchase_cost,current_price,vat_rate,commission_rate\n"
        "Basit Ürün,Trendyol,10,20,20,10\n"
    ).encode("utf-8")
    res = _post_import(api, headers, raw, content_type="text/csv")
    assert res.status_code == 200, res.text
    assert res.json()["created"] == 1


def test_windows_turkish_encoding_is_accepted(api):
    headers, _ = api.register("cp1254@test.com")
    raw = _csv("Çelik Termos;Trendyol;CP-1;;150,00;349,90;20;18;35;5;;;;").decode("utf-8").encode("cp1254")
    res = _post_import(api, headers, raw)
    assert res.status_code == 200, res.text
    assert res.json()["created"] == 1
    assert api.client.get("/api/products", headers=headers).json()[0]["name"] == "Çelik Termos"


def test_missing_required_column_rejects_the_whole_file(api):
    headers, _ = api.register("sutun@test.com")
    raw = "Ürün Adı;Pazaryeri\nTermos;Trendyol\n".encode("utf-8")
    res = _post_import(api, headers, raw)
    assert res.status_code == 422
    assert "Alış maliyeti" in res.json()["detail"]


def test_empty_file_is_rejected(api):
    headers, _ = api.register("bos@test.com")
    res = _post_import(api, headers, b"   \n  ")
    assert res.status_code == 422
    assert res.json()["detail"] == "Yüklenen dosya boş."


def test_oversized_file_is_rejected_before_parsing(api):
    headers, _ = api.register("buyuk@test.com")
    res = _post_import(api, headers, b"a" * 300_001)
    assert res.status_code == 413


def test_more_than_500_rows_are_rejected(api):
    headers, _ = api.register("cok@test.com")
    lines = [f"Ürün {i};Trendyol;S{i};;100;200;20;10;;;;;;" for i in range(501)]
    res = _post_import(api, headers, _csv(*lines))
    assert res.status_code == 422
    assert "500" in res.json()["detail"]


def test_import_requires_a_token(api):
    res = api.client.post("/api/products/import", content=_csv(), headers={"Content-Type": "text/csv"})
    assert res.status_code == 401


def test_same_sku_in_another_tenant_is_not_treated_as_duplicate(api):
    owner, _ = api.register("sahip@test.com")
    other, _ = api.register("diger@test.com")
    api.create_product(owner, sku="ORTAK-1")
    res = _post_import(
        api,
        other,
        _csv("Termos;Trendyol;ORTAK-1;;150,00;349,90;20;18;35;5;;;;"),
    )
    body = res.json()
    assert body["created"] == 1
    assert body["skipped"] == []


def test_valid_rows_are_saved_even_when_another_row_fails(api):
    headers, _ = api.register("tek-islem@test.com")
    res = _post_import(
        api,
        headers,
        _csv(
            "Termos;Trendyol;TI-1;;150,00;349,90;20;18;35;5;;;;",
            "Hatalı;Trendyol;TI-2;;150,00;;20;18;35;5;;;;",
        ),
    )
    assert res.json()["created"] == 1
    assert len(api.client.get("/api/products", headers=headers).json()) == 1


# --- Arayüz bağlantıları ---


def test_import_and_optional_cost_controls_are_wired_in_the_frontend():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "frontend"
    html = (root / "index.html").read_text(encoding="utf-8")
    for element_id in (
        "product-import", "import-dialog", "import-file", "import-template", "import-submit",
        "import-close", "import-result", "f-campaign", "f-campaign-error", "f-ad", "f-ad-error",
        "f-return-rate", "f-return-rate-error", "f-return-cost", "f-return-cost-error",
    ):
        assert f'id="{element_id}"' in html, element_id

    importer = (root / "js" / "product_import.js").read_text(encoding="utf-8")
    assert "/api/products/import" in importer and "rawBody" in importer
    # Kâr hesabı tarayıcıda yapılmaz.
    assert "* 0.2" not in importer and "commission_rate" not in importer

    products = (root / "js" / "products.js").read_text(encoding="utf-8")
    assert "initProductImport" in products
    for key in ("campaign_discount_percent", "ad_cost_per_unit", "return_rate_percent", "return_cost_per_return"):
        assert key in products, key
