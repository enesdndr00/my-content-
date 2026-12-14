# Faz 2: Veritabanı Mimarisi ve SQLAlchemy Modelleri

## 🎯 Amaç
Yerelde SQLite 3.47 ve canlı ortamda PostgreSQL 16.4 ile sorunsuz çalışacak ilişkisel veritabanı şemasını ve B2B kiracı (tenant) izolasyonunu destekleyen SQLAlchemy 2.0.36 modellerini kurmak.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `backend/app/core/database.py`
- `backend/app/models/user.py`
- `backend/app/models/product.py`
- `backend/app/models/competitor.py`
- `backend/app/models/analysis.py`
- `backend/app/models/__init__.py`

## ⚙️ Teknik Gereksinimler
1. `database.py` içinde SQLite için `check_same_thread=False` ayarını dinamik olarak yöneten `engine`, `SessionLocal` ve `get_db` dependency fonksiyonunu oluştur.
2. **User Modeli:** `id`, `email` (unique), `hashed_password`, `company_name`, `plan_type` (`freemium` veya `pro`), `monthly_analysis_count` (varsayılan `0`), `created_at`.
3. **Product Modeli:** `id`, `user_id` (ForeignKey), `name`, `sku`, `category`, `marketplace` (Trendyol/Hepsiburada), `purchase_cost` (alış maliyeti), `current_price` (mevcut satış fiyatı), `vat_rate` (KDV %), `commission_rate` (komisyon %), `shipping_cost` (kargo gideri), `packaging_cost` (paketleme gideri).
4. **CompetitorProduct & ReviewBatch Modelleri:** `product_id` ilişkili rakip adı, rakip fiyatı, `similarity_score`, ham/temizlenmiş yorum metinleri ve tekrar analizini önlemek için `content_hash` alanı.
5. **AnalysisReport Modeli:** Finansal hesaplama özeti (JSON), AI ABSA şikâyet sonuçları (JSON), hibrit ticari aksiyon önerileri (JSON) ve `created_at`.

## ✅ Kabul Kriterleri
- [ ] Uygulama başlatıldığında SQLite üzerinde tüm tablolar hatasız oluşuyor.
- [ ] Tüm ürün ve analiz tablolarında `user_id` zorunlu yabancı anahtar olarak tanımlandı.
- [ ] `docs/PROGRESS.md` güncellendi.
