# FiyatRadar AI — Geliştirme Yol Haritası (C Aşaması)

- **Geliştirici:** Enes Dündar (26019921016)
- **Kurum / Bölüm:** Bartın Üniversitesi — Bartın MYO, Yapay Zekâ Operatörlüğü
- **Danışman:** Öğr. Gör. Celal DEMİR
- **GitHub Deposu:** https://github.com/enesdndr00/my-content-
- **İş Modeli:** B2B SaaS (Freemium + Aylık Abonelik Paketleri)

## 🛠️ Teknoloji Yığını ve Sabit Sürümler
- **Backend & Sunucu:** Python `3.14.10`, FastAPI `0.115.6`, Uvicorn `0.34.0`, Pydantic `2.12.0`, SQLAlchemy `2.0.36`
- **Veritabanı:** SQLite (yerel) / PostgreSQL `16` (canlı — Render; 16.4 bu ana sürümün yamasıdır, blueprint yama numarası kabul etmez)
- **Yapay Zekâ Motoru:** Google Gemini API (`google-genai 1.5.0`, Model: `gemini-3.5-flash-lite` — Structured JSON Output)
- **Frontend:** HTML5, Vanilla JS (`ES2023`), Tailwind CSS `v3.4.16`
- **Versiyon Kontrol & Deploy:** Git / GitHub, Render Cloud

## 🧭 4 Temel Mimari İlke
1. **Hibrit Hesaplama Kuralı (Sıfır Halüsinasyon):** Kâr marjı, KDV, pazaryeri komisyonu, kargo baremi, taban fiyat ve %10 altı kritik kâr uyarıları deterministik saf Python fonksiyonlarıyla hesaplanır.
2. **Yapılandırılmış ve Token-Tasarruflu AI:** Yorumlar önce Python filtresinden geçirilir; ardından `gemini-3.5-flash-lite` ile anlamsal eşleştirme, ABSA şikâyet analizi ve aksiyon odaklı ticari ipuçları Pydantic JSON şemasıyla üretilir.
3. **Token-Dostu Modüler İzolasyon:** Proje 16 bağımsız faza (`docs/faz-1.md` – `docs/faz-16.md`) bölünmüştür. Fazlar arası bağlam `docs/PROGRESS.md` ile taşınır.
4. **Güvenlik ve B2B Veri İzolasyonu:** Tüm API anahtarları `.env` üzerinden yönetilir; her KOBİ yalnızca kendi verilerine erişebilir.

## 📋 Genel İlerleme Listesi
- [x] **Faz 1:** Proje İskeleti, Bağımlılıklar, `.cursorrules`, `PROGRESS.md` ve `baslat.bat` Kurulumu
- [x] **Faz 2:** Veritabanı Mimarisi ve SQLAlchemy Modelleri (SQLite / PostgreSQL Uyumlu)
- [x] **Faz 3:** KOBİ Kimlik Doğrulama (JWT Auth) ve B2B SaaS Paket Kotası Altyapısı
- [x] **Faz 4:** KOBİ Ürün Kataloğu ve Maliyet Yönetimi CRUD API'leri
- [x] **Faz 5:** Saf Python Finansal Motor (KDV, Komisyon, Kargo Baremi, Taban Fiyat & Kritik Marj Rozeti)
- [x] **Faz 6:** Rakip Veri Girişi ve Token-Tasarruflu Yorum Ön-Filtreleme Katmanı
- [x] **Faz 7:** Gemini API Entegrasyonu — Anlamsal (Semantik) Rakip Ürün Eşleştirme
- [x] **Faz 8:** Gemini API Entegrasyonu — Yorum Madenciliği ve Özellik Bazlı Duygu Analizi (ABSA)
- [x] **Faz 9:** Hibrit Karar Motoru — Finansal Matematik + AI İçgörü Birleştirme ve Aksiyoner İpuçları
- [x] **Faz 10:** Yönetici Özeti, Geçmiş Raporlar, Dışa Aktarım ve Tek Tıkla Demo Veri Yükleyici (`seed_demo_data`)
- [x] **Faz 11:** Frontend Tasarım Sistemi, Tailwind CSS v3.4.16 Kurulumu ve Ana Dashboard İskeleti
- [x] **Faz 12:** Frontend — Ürün Ekleme, Canlı Kâr Simülatörü (Kritik Uyarı Rozetli) ve Rakip Tablosu
- [x] **Faz 13:** Frontend — ABSA Şikâyet Grafikleri, AI Ticari İpucu Kartları ve Demo Veri Butonu
- [x] **Faz 14:** Uçtan Uca Entegrasyon Testleri, Pytest Birim Testleri ve Hata Yakalama
- [x] **Faz 15:** PostgreSQL 16 hattı, Render Blueprint (`render.yaml`) ve final dokümantasyon. Canlı adres, blueprint Render panosunda uygulandığında oluşur.
- [x] **Faz 16:** Kampanya indirimi, iade oranı ve reklam giderinin kâr hesabına eklenmesi + toplu Excel/CSV ürün içe aktarma
