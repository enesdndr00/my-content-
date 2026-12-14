# Faz 7: Gemini API Entegrasyonu — Anlamsal (Semantik) Rakip Ürün Eşleştirme

## 🎯 Amaç
`google-genai 1.5.0` ve `gemini-2.5-flash` modelini Structured JSON Output şemasıyla kullanarak KOBİ'nin ürünü ile rakip ürünlerin birebir muadil olup olmadığını (gramaj, adet, kapasite, materyal farkları dahil) anlamsal olarak puanlamak.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `backend/app/schemas/ai_schemas.py`
- `backend/app/services/gemini_matcher.py`

## ⚙️ Teknik Gereksinimler
1. `ai_schemas.py` içinde Pydantic `CompetitorMatchResult` şemasını tanımla:
   - `is_direct_competitor: bool`
   - `similarity_score: int` (0–100 arası eşleşme puanı)
   - `key_differences: list[str]` (Örn: *"Rakip ürün 500 ml, sizin ürününüz 750 ml"*)
   - `price_comparison_note: str` (Birim/adet farkına göre kısa ticari not)
2. `gemini_matcher.py` içinde `google.genai.Client` kullanarak `gemini-2.5-flash` modeline `response_mime_type="application/json"` ve `response_schema=CompetitorMatchResult` parametreleriyle istek at.
3. API hatası, zaman aşımı veya geçersiz API anahtarı durumlarını yakalayıp anlamlı Türkçe servis istisnası fırlat.

## ✅ Kabul Kriterleri
- [ ] Gemini yanıtı her çağrıda katı Pydantic JSON şemasına uygun dönüyor.
- [ ] Hacim/adet farkı olan ürünler (ör. 1'li vs 2'li paket) anlamsal olarak ayırt edilebiliyor.
- [ ] `docs/PROGRESS.md` güncellendi.
