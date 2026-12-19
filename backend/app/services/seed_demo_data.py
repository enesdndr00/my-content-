"""Tek tıkla örnek veri. Yapay zekâ çağırmaz, analiz hakkı düşmez.

Üç ürün bilinçli olarak farklı kârlılık durumlarında kurulur (Kârlı, Kritik Marj,
Zarar) ki yönetici özeti ilk açılışta anlamlı görünsün. Ürünler `DEMO-` stok
koduyla tanınır; tekrar çağrıda var olanlar atlanır, silinenler yeniden eklenir.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.competitor import CompetitorProduct, ReviewBatch
from app.models.product import Marketplace, Product
from app.services.text_cleaner import filter_meaningful_reviews

DEMO_SKU_PREFIX = "DEMO-"


@dataclass(frozen=True)
class DemoCompetitor:
    name: str
    price: Decimal
    reviews: tuple[str, ...] = ()


@dataclass(frozen=True)
class DemoProduct:
    sku: str
    name: str
    category: str
    marketplace: Marketplace
    purchase_cost: Decimal
    current_price: Decimal
    vat_rate: Decimal
    commission_rate: Decimal
    shipping_cost: Decimal
    packaging_cost: Decimal
    competitors: tuple[DemoCompetitor, ...]


DEMO_PRODUCTS: tuple[DemoProduct, ...] = (
    DemoProduct(
        sku="DEMO-TRM-750",
        name="Çift Cidarlı Çelik Termos 750ml",
        category="Ev & Mutfak",
        marketplace=Marketplace.TRENDYOL,
        purchase_cost=Decimal("145.00"),
        current_price=Decimal("399.90"),
        vat_rate=Decimal("20"),
        commission_rate=Decimal("18"),
        shipping_cost=Decimal("34.90"),
        packaging_cost=Decimal("6.00"),
        competitors=(
            DemoCompetitor(
                name="Paslanmaz Çelik Vakumlu Termos 750 ml",
                price=Decimal("359.90"),
                reviews=(
                    "Teşekkürler",
                    "hızlı kargo",
                    "Çok güzel ürün",
                    "Süper",
                    "Teşekkürler",
                    "Kutu ezik geldi, termosun kapağında derin bir çizik vardı.",
                    "Çayı sabah koydum akşam hâlâ ılıktı, 12 saat sıcak tutma iddiası doğru değil.",
                    "Kapak contası ilk haftada gevşedi, çantada su sızdırdı.",
                    "Rengi fotoğraftakinden koyu, açıklamada mat yazıyordu ama parlak geldi.",
                    "Sıcak tutması gerçekten iyi, kamp için aldım memnun kaldım.",
                    "Kargo paketi çok özensizdi, balonlu naylon bile yoktu ve ürün göçük geldi.",
                    "Fiyatına göre kalitesi iyi, çelik kalınlığı tatmin edici.",
                    "İçinden metal kokusu geliyor, iki kez yıkamama rağmen geçmedi.",
                    "Satıcıya iade için yazdım, üç gündür cevap yok.",
                    "Ağzı geniş olduğu için temizlemesi kolay, buz da rahat giriyor.",
                ),
            ),
            DemoCompetitor(name="Çelik Termos 500 ml", price=Decimal("249.90")),
        ),
    ),
    DemoProduct(
        sku="DEMO-ANC-TWS",
        name="ANC Kablosuz Kulaklık",
        category="Elektronik",
        marketplace=Marketplace.HEPSIBURADA,
        purchase_cost=Decimal("925.00"),
        current_price=Decimal("1299.00"),
        vat_rate=Decimal("20"),
        commission_rate=Decimal("12"),
        shipping_cost=Decimal("39.90"),
        packaging_cost=Decimal("8.00"),
        competitors=(
            DemoCompetitor(
                name="ANC Bluetooth Kablosuz Kulak İçi Kulaklık",
                price=Decimal("1149.00"),
                reviews=(
                    "Teşekkür ederim",
                    "Hızlı kargo, teşekkürler",
                    "Güzel",
                    "Gürültü engelleme metroda işe yarıyor ama rüzgârda uğultu yapıyor.",
                    "Sol kulaklık iki hafta sonra bağlantıyı kesmeye başladı.",
                    "Şarjı ilanda 30 saat yazıyor, gürültü engelleme açıkken ancak 18 saat gidiyor.",
                    "Mikrofonu çok kötü, görüşmede karşı taraf sesimi duymuyor.",
                    "Ses kalitesi fiyatına göre çok iyi, baslar dolgun.",
                    "Kulak içi silikonları küçük geldi, bir saatten sonra kulağımı acıtıyor.",
                    "Kutu açılmıştı, ikinci el ürün gönderilmiş gibi hissettim.",
                    "Telefonla eşleşmesi çok kolay, uygulaması da sade ve anlaşılır.",
                    "Şarj kutusunun kapağı gevşek, cebimde kendi kendine açılıyor.",
                    "Fatura ürünle gelmedi, satıcıdan istedim hâlâ göndermediler.",
                    "hızlı kargo",
                    "5 yıldız",
                ),
            ),
            DemoCompetitor(name="Aktif Gürültü Önleyici TWS Kulaklık", price=Decimal("1249.00")),
        ),
    ),
    DemoProduct(
        sku="DEMO-VSC-BOY",
        name="Visco Ortopedik Boyun Yastığı",
        category="Ev Tekstili",
        marketplace=Marketplace.TRENDYOL,
        purchase_cost=Decimal("215.00"),
        current_price=Decimal("299.90"),
        vat_rate=Decimal("10"),
        commission_rate=Decimal("20"),
        shipping_cost=Decimal("42.00"),
        packaging_cost=Decimal("9.00"),
        competitors=(
            DemoCompetitor(
                name="Visco Ortopedik Boyun Yastığı Hafızalı Sünger",
                price=Decimal("279.90"),
                reviews=(
                    "Teşekkürler 🙏",
                    "harika",
                    "Ürün güzel",
                    "İlk açtığımda ağır bir kimyasal koku vardı, üç gün havalandırdım.",
                    "Boyun ağrım azaldı, sabahları daha dinç kalkıyorum.",
                    "Yastık beklediğimden çok sert, alışmak zor oldu.",
                    "Kılıfının fermuarı ilk yıkamada bozuldu.",
                    "Ölçüsü açıklamada yazandan küçük, 60 cm yazıyor ama 55 cm geldi.",
                    "Vakumlu paket açıldıktan sonra iki günde ancak eski formuna döndü.",
                    "Yüksekliği yan yatanlar için ideal, boynu tam destekliyor.",
                    "Kargo dört gün gecikti, ulaştığında da poşeti yırtıktı.",
                    "Fiyatı biraz yüksek ama kalitesi hissediliyor, tavsiye ederim.",
                    "Altı ay içinde ortası çöktü, eski desteği kalmadı.",
                    "çok güzel",
                    "Teşekkürler",
                ),
            ),
            DemoCompetitor(name="Ortopedik Boyun Yastığı 2 Adet", price=Decimal("499.90")),
        ),
    ),
)


@dataclass(frozen=True)
class SeededProduct:
    product_id: int
    name: str
    competitor_count: int
    review_total: int
    review_kept: int
    review_dropped: int


@dataclass
class SeedResult:
    created: list[SeededProduct] = field(default_factory=list)
    skipped_names: list[str] = field(default_factory=list)


def _existing_skus(db: Session, user_id: int) -> set[tuple[Marketplace, str]]:
    rows = db.execute(
        select(Product.marketplace, Product.sku).where(
            Product.user_id == user_id,
            Product.sku.in_([item.sku for item in DEMO_PRODUCTS]),
        )
    ).all()
    return {(marketplace, sku) for marketplace, sku in rows}


def _add_product(db: Session, user_id: int, demo: DemoProduct) -> SeededProduct:
    product = Product(
        user_id=user_id,
        name=demo.name,
        sku=demo.sku,
        category=demo.category,
        marketplace=demo.marketplace,
        purchase_cost=demo.purchase_cost,
        current_price=demo.current_price,
        vat_rate=demo.vat_rate,
        commission_rate=demo.commission_rate,
        shipping_cost=demo.shipping_cost,
        packaging_cost=demo.packaging_cost,
    )
    db.add(product)
    db.flush()

    total = kept = 0
    # Listeler en yeni rakibi önce gösterir; yorumlu ana rakip başta görünsün.
    for item in reversed(demo.competitors):
        competitor = CompetitorProduct(
            user_id=user_id,
            product_id=product.id,
            competitor_name=item.name,
            competitor_price=item.price,
        )
        db.add(competitor)
        db.flush()
        if not item.reviews:
            continue
        stats = filter_meaningful_reviews(list(item.reviews))
        db.add(
            ReviewBatch(
                user_id=user_id,
                product_id=product.id,
                competitor_product_id=competitor.id,
                raw_reviews=list(item.reviews),
                cleaned_reviews=stats.cleaned_reviews,
                content_hash=stats.content_hash,
            )
        )
        total += stats.total_count
        kept += stats.kept_count

    return SeededProduct(
        product_id=product.id,
        name=demo.name,
        competitor_count=len(demo.competitors),
        review_total=total,
        review_kept=kept,
        review_dropped=total - kept,
    )


def seed_demo_data(db: Session, user_id: int) -> SeedResult:
    """Eksik demo ürünlerini ekler ve `flush` eder. Commit çağırana aittir."""
    existing = _existing_skus(db, user_id)
    result = SeedResult()
    for demo in DEMO_PRODUCTS:
        if (demo.marketplace, demo.sku) in existing:
            result.skipped_names.append(demo.name)
            continue
        result.created.append(_add_product(db, user_id, demo))
    db.flush()
    return result
