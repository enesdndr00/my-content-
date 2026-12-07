# FiyatRadar AI: E-Ticaret Satıcıları İçin Yapay Zekâ Destekli Otomatik Rakip Eşleştirme, Kâr Koruma ve Proaktif Strateji Platformu

## 1. Problem Tanımı
Türkiye'de Trendyol, Hepsiburada ve Amazon gibi pazaryerlerinde faaliyet gösteren küçük ve orta ölçekli e-ticaret satıcıları (KOBİ'ler), yoğun fiyat rekabeti altında satış yapmaktadır. Mevcut işleyişte üç temel ticari sorun ortaya çıkmaktadır:
1. **Manuel Rakip Takibi Yükü:** Satıcılar kendi ürünlerine benzeyen rakipleri tek tek arayıp linklerini bulmak ve fiyat değişimlerini izlemek için saatler harcamaktadır.
2. **Kör Fiyat Rekabeti ve Gizli Zarar:** Satıcılar rakiplerinin fiyat indirimlerini gördüklerinde panikle fiyat düşürmekte; ancak pazaryeri komisyon dilimleri, kargo barem geçişleri, KDV ve iade maliyetlerini anlık hesaplayamadıkları için ürün başına net zarar etmektedir.
3. **Eski Nesil Araçların Yetersizliği:** Piyasadaki mevcut fiyat takip yazılımları yalnızca bildirim veren kural tabanlı botlardan oluşmakta, yüksek yıllık lisans ücretleri nedeniyle KOBİ'lere hitap etmemekte ve fiyat kırmadan nasıl rekabet edileceğine dair proaktif öneri sunmamaktadır.

## 2. Çözüm Mimarisi
FiyatRadar AI, otonom rakip eşleştirme, matematiksel kârlılık güvencesi ve proaktif Üretken Yapay Zekâ (LLM) danışmanlığını birleştiren çok katmanlı bir B2B SaaS mimarisine sahiptir:
- **Ön Yüz (Front-End):** HTML5, Tailwind CSS ve JavaScript kullanılarak tasarlanan SaaS arayüzü; satıcıların yalnızca kendi ürün bilgilerini ve maliyetlerini girmesine, otomatik tespit edilen rakipleri ve akıllı uyarı kartlarını tek ekranda yönetmesine olanak tanır.
- **Otonom Rakip Arama ve AI Ürün Eşleştirme (Product Matching):** Kullanıcı rakip linki aramak zorunda değildir. Satıcı kendi ürün adını ve özelliklerini girdiğinde Google Gemini AI en doğru arama sorgularını üretir; veri toplama modülü pazaryerlerindeki aday ürünleri tarar ve Gemini AI teknik özellikleri kıyaslayarak birebir eşleşen gerçek rakipleri otomatik olarak sisteme ekler.
- **Arka Uç (Back-End) ve Deterministik Kâr & Barem Motoru:** Python (FastAPI) tabanlı sunucu mimarisi, yapay zekânın matematiksel hata (halüsinasyon) yapma riskini sıfırlamak amacıyla tüm maliyet, komisyon, KDV, başabaş taban fiyat ve kargo barem geçiş hesaplamalarını saf matematiksel algoritmalarla gerçekleştirir.
- **Veritabanı Katmanı:** Geliştirme aşamasında SQLite, canlı sunucu ortamında PostgreSQL kullanılarak kullanıcı hesapları, ürün maliyet kayıtları, otomatik eşleşen rakipler, fiyat logları ve AI uyarı geçmişi kalıcı olarak saklanır.
- **Proaktif Yapay Zekâ Uyarı ve Strateji Merkezi (Google Gemini API):** Rakip stok bitimi, rakibe gelen kötü yorumlar, kargo baremi fırsatları ve kâr erimesi risklerini sürekli analiz eder. Satıcıya fiyat kırmadan dönüşüm artıracak somut aksiyonlar (hızlı kargo vurgusu, psikolojik fiyat önerisi, SEO uyumlu ürün başlığı ve kampanya kurguları) üretir.

## 3. Hedef Kitle
- Trendyol, Hepsiburada, Amazon Türkiye ve n11 gibi pazaryerlerinde mağazası bulunan KOBİ'ler ve bireysel e-ticaret girişimcileri.
- Çok sayıda ürün çeşidini (SKU) manuel olarak takip etmekte zorlanan ve kâr marjını korumak isteyen marka sahipleri.
- E-ticaret mağazalarına danışmanlık ve operasyon yönetimi hizmeti veren dijital ajanslar.

## 4. Kazanımlar ve Ticari Değer
- **Sıfır Manuel Rakip Arama:** Satıcı yalnızca kendi ürününü girer; yapay zekâ benzer rakipleri kendi bulup eşleştirerek büyük zaman tasarrufu sağlar.
- **Net Kâr ve Kargo Baremi Koruması:** Komisyon ve kargo baremi hesaplamaları sayesinde satıcının zarar edeceği taban fiyatın altına inmesi engellenir, barem geçiş fırsatlarıyla kâr artırılır.
- **Proaktif AI Danışmanlığı:** Gemini AI tarafından üretilen akıllı uyarılar ve ilan iyileştirme önerileri sayesinde satıcılar fiyat savaşına girmeden müşteri kazanır.
- **Ölçeklenebilir SaaS İş Modeli:** Üyelik sistemi, çok kullanıcılı veritabanı yapısı ve katmanlı abonelik (Freemium / Pro) kurgusuyla doğrudan piyasaya sunulabilecek ticari bir yazılım ürünü ortaya konur.