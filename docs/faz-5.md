# Faz 5: Saf Python Finansal & Kârlılık Motoru (Sıfır Halüsinasyon)

## 🎯 Amaç
LLM kullanmadan, kesin matematiksel formüllerle pazaryeri komisyonu, KDV mahsuplaşması, kargo/paketleme giderleri, net kâr marjı, zarar etmeme taban fiyatı ve **%10 altı Kritik Marj Uyarısı** hesaplayan modülü geliştirmek.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `backend/app/services/finance_engine.py`
- `backend/app/schemas/finance.py`
- `backend/app/api/routes/finance.py`

## ⚙️ Teknik Gereksinimler
1. `calculate_unit_economics(...)` saf Python fonksiyonunu yaz (`Decimal` veya `round(..., 2)` hassasiyetiyle):
   - Satış fiyatından pazaryeri komisyon kesintisini (`satış_fiyatı * komisyon_oranı`) hesapla.
   - Satış KDV'si ile alış/gider KDV'si arasındaki ödenecek net KDV farkını hesapla.
   - `Net Kâr (TL) = Satış Fiyatı - Alış Maliyeti - Komisyon - Net KDV - Kargo - Paketleme` formülünü uygula.
   - `Net Kâr Marjı (%) = (Net Kâr / Satış Fiyatı) * 100` olarak hesapla.
   - Kargo ve paketleme KDV'si ürün oranından ayrı, **%20** kabul edilir. Komisyon tutarı KDV hariçtir; fatura KDV'si (%20) dökümde gösterilir, indirilecek KDV'ye girer ve net kâra ikinci kez yüklenmez.
2. `calculate_breakeven_price(...)` fonksiyonunu yaz: Net kârın `0.00 TL` olduğu **Zarar Etmeme Taban Fiyatını** ve hedeflenen %15 / %25 kâr marjları için önerilen satış fiyatlarını matematiksel olarak çöz.
3. **Kritik Marj Uyarı Rozeti Kuralı:** Eğer `Net Kâr < 0` ise durumu `"LOSS"` (Zarar Ediyor), `0 <= Net Kâr Marjı < 10.0` ise `"CRITICAL_MARGIN"` (Kritik Marj Uyarısı — Tehlike Bölgesi), `Net Kâr Marjı >= 10.0` ise `"HEALTHY"` (Kârlı) olarak işaretle.
4. Canlı arayüz simülatörü için `POST /api/finance/simulate` endpoint'ini aç (veritabanına kaydetmeden anlık fiyat değişimlerini hesaplar).

## ✅ Kabul Kriterleri
- [x] Hiçbir yapay zekâ çağrısı yapılmadan kuruşu kuruşuna doğru kâr, KDV, komisyon ve taban fiyat hesaplanıyor.
- [x] Net kâr marjı %10'un altına düştüğünde `CRITICAL_MARGIN` bayrağı otomatik dönüyor.
- [x] `/api/finance/simulate` endpoint'i anlık fiyat senaryolarını milisaniyeler içinde hesaplıyor.
- [x] `docs/PROGRESS.md` güncellendi.
