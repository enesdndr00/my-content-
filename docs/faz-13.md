# Faz 13: Frontend — Müşteri Şikâyet Grafikleri, AI İpucu Kartları ve Demo Butonu

## 🎯 Amaç
Hibrit analiz sonuçlarını KOBİ'nin saniyeler içinde anlayıp uygulayabileceği görsel şikâyet çubuklarına, ticari aksiyon kartlarına dönüştürmek ve üst panele **"Örnek Veri Yükle"** butonunu entegre etmek.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `frontend/js/analysis_view.js`
- `frontend/index.html` (analiz ve demo buton entegrasyonu)

## ⚙️ Teknik Gereksinimler
1. **"Örnek Veri Yükle (Demo)" Butonu:** Dashboard üst alanında tek tıkla `POST /api/reports/seed-demo` çağrısı yapan ve ardından ürün listesini yenileyen buton ekle.
2. Analiz başlatıldığında yükleme animasyonu (loading spinner) ve *"Yorumlar ayıklanıyor ve pazar verileri değerlendiriliyor..."* bilgi mesajı göster.
3. Sonuç ekranında:
   - **Rakip Eşleşme Puanı ve Farklar** kutusu.
   - **Müşteri Şikâyet Dağılımı:** Her özellik başlığı (Kargo, Kalite, Ölçü vb.) için olumlu/olumsuz oranını gösteren Tailwind progress bar listesi ve en sık şikâyet maddeleri.
   - **Ticari Aksiyon İpuçları:** Taban fiyat garantili strateji önerisi kartları ve **CSV İndir** butonu.

## ✅ Kabul Kriterleri
- [ ] Tek tıkla örnek veri yüklenip analiz çalıştırıldığında tüm grafikler ve ticari kartlar hatasız çiziliyor.
- [ ] Token tasarrufu istatistiği (örn. *"20 yorumdan 8 içeriksiz yorum elendi, 12 anlamlı yorum incelendi"*) kullanıcı dostu dille gösteriliyor.
- [ ] `docs/PROGRESS.md` güncellendi.
