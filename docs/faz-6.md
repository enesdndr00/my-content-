# Faz 6: Rakip Veri Girişi ve Token-Tasarruflu Yorum Ön-Filtreleme Katmanı

## 🎯 Amaç
KOBİ'nin girdiği rakip ürün bilgilerini ve ham müşteri yorumlarını doğrulamak, mükerrer kayıtları ayıklamak ve Gemini API'ye göndermeden önce içeriksiz/dolgu yorumları saf Python ile filtreleyerek token maliyetini %40-50 azaltmak.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `backend/app/services/text_cleaner.py`
- `backend/app/schemas/competitor.py`
- `backend/app/api/routes/competitors.py`

## ⚙️ Teknik Gereksinimler
1. `text_cleaner.py` içinde `filter_meaningful_reviews(reviews: list[str])` fonksiyonunu yaz:
   - HTML etiketlerini, emojileri ve fazla boşlukları temizle.
   - Birebir aynı (mükerrer) yorumları tekilleştir (`set` / normalize edilmiş metin).
   - **Token Tasarruf Kuralı:** 15 karakterden kısa veya yalnızca bilgi içermeyen dolgu ifadelerden (*"teşekkürler"*, *"çok güzel"*, *"hızlı kargo"*, *"harika"*, *"beğendim"*) oluşan yorumları ele; toplam ve elenen yorum sayısını istatistik olarak döndür.
2. Temizlenmiş yorum listesinden SHA-256 `content_hash` üreterek aynı veri seti için tekrar Gemini çağrısı yapılmasını engelleyecek parmak izi mekanizmasını hazırla.
3. `POST /api/products/{product_id}/competitors` ve `GET /api/products/{product_id}/competitors` endpoint'lerini yaz (kiracı izolasyonu kontrollü).

## ✅ Kabul Kriterleri
- [ ] "Çok güzel", "Teşekkürler" gibi kısa dolgu yorumlar Python filtresinde eleniyor, şikâyet ve özellik içeren yorumlar korunuyor.
- [ ] Mükerrer yorumlar tekilleştiriliyor ve `content_hash` üretiliyor.
- [ ] `docs/PROGRESS.md` güncellendi.
