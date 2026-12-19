# Faz 12: Frontend — Ürün Yönetimi, Canlı Kâr Simülatörü ve Rakip Tablosu

## 🎯 Amaç
KOBİ'nin ürün ekleyebileceği, satış fiyatını kaydırıcı (slider) veya input ile değiştirdikçe net kârını ve **%10 altı Kritik Marj Uyarı Rozetini** anlık görebileceği etkileşimli ekranı geliştirmek.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `frontend/js/products.js`
- `frontend/js/simulator.js`

## ⚙️ Teknik Gereksinimler
1. Ürün ekleme/düzenleme formu: Alış maliyeti, satış fiyatı, KDV oranı (%1, %10, %20 hazır seçici), pazaryeri komisyonu (%), kargo ve paketleme gideri alanları.
2. **Canlı Kâr Simülatörü:** Kullanıcı satış fiyatı kutusunu değiştirdiğinde `POST /api/finance/simulate` isteği atarak komisyon kesintisini, ödenecek KDV'yi, net kârı (TL & %) ve **Zarar Etmeme Taban Fiyatını** anlık güncelle.
3. **Kritik Marj Rozeti:** Net kâr marjı `%10`'un altına düştüğünde ekranda belirgin kırmızı **"⚠️ Kritik Marj Uyarısı (Tehlike Bölgesi)"** rozeti göster; `%10` ve üzerindeyse yeşil **"✅ Kârlı Satış"** rozeti göster.
4. Seçili ürün için rakip ürün fiyatı ve toplu müşteri yorumu yapıştırma alanını oluştur.

## ✅ Kabul Kriterleri
- [x] Fiyat değiştirildiğinde kâr, kesintiler ve uyarı rozeti sayfa yenilenmeden anlık güncelleniyor.
- [x] Kâr marjı %10 altına indiğinde kırmızı uyarı rozeti net biçimde görünüyor.
- [x] `docs/PROGRESS.md` güncellendi.
