# Faz 9: Hibrit Karar Motoru — Finansal Matematik + AI İçgörü Birleştirme

## 🎯 Amaç
Faz 5'teki deterministik finansal sınırlar (taban fiyat, net kâr, kritik marj bayrağı) ile Faz 7–8'deki yapay zekâ bulgularını birleştirerek KOBİ'yi zarara sokmayan, aksiyon odaklı ticari strateji ve ipuçları üretmek.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `backend/app/schemas/ai_schemas.py` (güncelleme)
- `backend/app/services/hybrid_advisor.py`
- `backend/app/api/routes/analysis.py`

## ⚙️ Teknik Gereksinimler
1. **Hibrit Sınır Koruma Kuralı:** `hybrid_advisor.py` önce `finance_engine.py` ile ürünün kesin taban fiyatını ve mevcut kâr marjını hesaplar. Gemini'ye gönderilen prompt içine bu kesin rakamlar **değiştirilemez kısıt (constraint)** olarak verilir (*"Taban fiyat X TL'dir; kesinlikle X TL altında fiyat önerme"*).
2. `gemini-2.5-flash` ile KOBİ'ye özel 3 maddelik aksiyon planı üret (`CommercialActionPlan` JSON şeması):
   - `recommended_strategy`: (`"FIYAT_KORU_KALITE_VURGULA"`, `"KONTROLLU_INDIRIM"`, `"PAKET_AVANTAJI_OLUSTUR"`, `"MALIYET_REVIZYONU"`)
   - `action_cards`: Başlık, uygulama adımı ve beklenen ticari etki.
   - `listing_optimization_tips`: Rakip şikâyetlerini fırsata çeviren ürün başlığı/açıklama önerileri.
3. `POST /api/analysis/run/{product_id}` endpoint'ini oluştur:
   - Önce `content_hash` ile daha önce aynı verilerle analiz yapılıp yapılmadığını kontrol et (varsa önbellekten döndür, kota düşme).
   - Yeni analiz ise `check_analysis_quota` çalıştır, sonucu `AnalysisReport` tablosuna kaydet ve kullanıcının `monthly_analysis_count` değerini 1 artır.

## ✅ Kabul Kriterleri
- [ ] Üretilen hiçbir ticari öneri, saf Python'ın hesapladığı zarar etmeme taban fiyatının altına inmiyor.
- [ ] Aynı ürün ve yorum seti tekrar analiz edildiğinde önbellekten dönüyor ve ekstra token harcamıyor.
- [ ] Freemium kota sayacı yalnızca yeni analizlerde 1 artıyor.
- [ ] `docs/PROGRESS.md` güncellendi.
