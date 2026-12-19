# Faz 8: Gemini API Entegrasyonu — Yorum Madenciliği ve Özellik Bazlı Duygu Analizi (ABSA)

## 🎯 Amaç
Faz 6'da filtrelenmiş müşteri yorumlarından Özellik Bazlı Duygu Analizi (ABSA) yaparak ürünün güçlü yönlerini ve en sık tekrarlanan müşteri şikâyet başlıklarını yapılandırılmış JSON formatında çıkarmak.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `backend/app/schemas/ai_schemas.py` (güncelleme)
- `backend/app/services/gemini_absa.py`

## ⚙️ Teknik Gereksinimler
1. `ai_schemas.py` içine `AspectSentimentItem` ve `ReviewABSAOutput` şemalarını ekle:
   - `aspect: str` (Kargo & Paketleme, Malzeme Kalitesi, Beden/Ölçü Uyumu, Fiyat/Performans, Kullanım Ömrü vb.)
   - `positive_count: int`, `negative_count: int`, `complaint_ratio_pct: float`
   - `top_complaints: list[str]` (Somut müşteri şikâyet özetleri)
   - `strengths: list[str]` (Müşterilerin övdüğü özellikler)
2. `gemini_absa.py` içinde `gemini-2.5-flash` kullanarak yalnızca filtrelenmiş anlamlı yorumları analiz et.
3. Modelin yorumlarda geçmeyen bir şikâyet uydurmaması için sistem yönergesine *"Yalnızca verilen yorum metinlerindeki kanıtlara dayan, yorum dışı varsayım ekleme"* kuralını koy.

## ✅ Kabul Kriterleri
- [x] Yorumlardaki şikâyetler özellik başlıklarına göre ayrıştırılıp JSON olarak dönüyor.
- [x] Yorum sayısı 0 veya yetersiz ise Gemini API'ye gereksiz istek atılmadan güvenli boş rapor dönülüyor.
- [x] `docs/PROGRESS.md` güncellendi.
