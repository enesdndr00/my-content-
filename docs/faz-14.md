# Faz 14: Pytest Birim Testleri ve Uçtan Uca Entegrasyon Doğrulaması

## 🎯 Amaç
Özellikle finansal hesaplama motorunun kuruşu kuruşuna doğruluğunu, kiracı veri izolasyonunu ve Gemini API hata/kota senaryolarını otomatik testlerle güvence altına almak.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `backend/tests/test_finance_engine.py`
- `backend/tests/test_text_cleaner.py`
- `backend/tests/test_api_security.py`

## ⚙️ Teknik Gereksinimler
1. `test_finance_engine.py`: Farklı KDV (%1, %10, %20), komisyon ve kargo senaryolarında net kâr, zarar etmeme taban fiyatı ve `< %10` kritik marj uyarısının kesin doğruluğunu `pytest` ile test et.
2. `test_text_cleaner.py`: Kısa dolgu yorumların elendiğini, şikâyet içeren yorumların korunduğunu ve mükerrer kayıtların tekilleştirildiğini doğrula.
3. `test_api_security.py`: Yetkisiz erişim (HTTP 401), başka kullanıcının ürününe erişim engeli (HTTP 404) ve Freemium 5 analiz kotası sınırını (HTTP 403) test et.

## ✅ Kabul Kriterleri
- [ ] `pytest` komutu çalıştırıldığında tüm testler yeşil (`PASSED`) geçiyor.
- [ ] Finansal formüllerde sıfır yuvarlama/hesaplama hatası doğrulandı.
- [ ] `docs/PROGRESS.md` güncellendi.
