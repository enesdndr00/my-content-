# Faz 10: Yönetici Özeti, Dışa Aktarım ve Tek Tıkla Demo Veri Yükleyici (`seed_demo_data`)

## 🎯 Amaç
KOBİ'nin tüm ürünlerinin genel kârlılık durumunu tek ekranda görmesini, analiz raporlarını CSV olarak dışa aktarmasını ve sunum/test süreçleri için tek tıkla gerçekçi örnek veriler yüklemesini sağlamak.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `backend/app/services/seed_demo_data.py`
- `backend/app/api/routes/reports.py`

## ⚙️ Teknik Gereksinimler
1. `GET /api/reports/dashboard-summary`: Kullanıcının toplam ürün sayısını, kritik marj uyarısı (`CRITICAL_MARGIN` / `LOSS`) alan ürün sayısını, ortalama kâr marjını ve kalan aylık analiz kotasını döndür.
2. `GET /api/reports/history`: Geçmiş `AnalysisReport` kayıtlarını tarihe göre sıralı listele.
3. `GET /api/reports/export/{report_id}/csv`: Seçilen analiz raporunu Türkçe sütun başlıklarıyla UTF-8 BOM uyumlu (Excel'de Türkçe karakter bozulmayan) CSV dosyası olarak indirilebilir döndür.
4. `POST /api/reports/seed-demo`: Giriş yapmış KOBİ hesabına 3 hazır Türk e-ticaret ürünü (*Çift Cidarlı Çelik Termos 750ml*, *ANC Kablosuz Kulaklık*, *Visco Ortopedik Boyun Yastığı*), maliyet verileri, rakip fiyatları ve 15 gerçekçi müşteri yorumu (dolgu + gerçek şikâyet karışık) ekle.

## ✅ Kabul Kriterleri
- [ ] Demo veri yükleme endpoint'i çağrıldığında 3 ürün ve yorum setleri hatasız ekleniyor.
- [ ] İndirilen CSV dosyası Microsoft Excel'de Türkçe karakter sorunu olmadan açılıyor.
- [ ] `docs/PROGRESS.md` güncellendi.
