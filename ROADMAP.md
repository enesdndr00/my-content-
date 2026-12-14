# FiyatRadar AI — Geliştirme Yol Haritası (C Aşaması)

- **Geliştirici:** Enes Dündar (26019921016)
- **Kurum / Bölüm:** Bartın Üniversitesi — Bartın MYO, Yapay Zekâ Operatörlüğü
- **Danışman:** Öğr. Gör. Celal DEMİR
- **GitHub Deposu:** https://github.com/enesdundar2665-ai/my-content-
- **İş Modeli:** B2B SaaS (Freemium + Aylık Abonelik Paketleri)

## 🛠️ Teknoloji Yığını ve Sabit Sürümler
- **Backend & Sunucu:** Python `3.14.0`, FastAPI `0.115.6`, Uvicorn `0.34.0`, Pydantic `2.10.3`, SQLAlchemy `2.0.36`
- **Veritabanı:** SQLite `3.47` (Yerel Geliştirme) / PostgreSQL `16.4` (Canlı Ortam — Render)
- **Yapay Zekâ Motoru:** Google Gemini API (`google-genai 1.5.0`, Model: `gemini-2.5-flash` — Structured JSON Output)
- **Frontend:** HTML5, Vanilla JS (`ES2023`), Tailwind CSS `v3.4.16`
- **Versiyon Kontrol & Deploy:** Git / GitHub, Render Cloud

## 🧭 4 Temel Mimari İlke
1. **Hibrit Hesaplama Kuralı (Sıfır Halüsinasyon):** Kâr marjı, KDV, pazaryeri komisyonu, kargo baremi, taban fiyat ve %10 altı kritik kâr uyarıları deterministik saf Python fonksiyonlarıyla hesaplanır.
2. **Yapılandırılmış ve Token-Tasarruflu AI:** Yorumlar önce Python filtresinden geçirilir; ardından `gemini-2.5-flash` ile anlamsal eşleştirme, ABSA şikâyet analizi ve aksiyon odaklı ticari ipuçları Pydantic JSON şemasıyla üretilir.
3. **Token-Dostu Modüler İzolasyon:** Proje 15 bağımsız faza (`docs/faz-1.md` – `docs/faz-15.md`) bölünmüştür. Fazlar arası bağlam `docs/PROGRESS.md` ile taşınır.
4. **Güvenlik ve B2B Veri İzolasyonu:** Tüm API anahtarları `.env` üzerinden yönetilir; her KOBİ yalnızca kendi verilerine erişebilir.

## 📋 Genel İlerleme Listesi
- [ ] **Faz 1:** Proje İskeleti, Bağımlılıklar, `.cursorrules`, `PROGRESS.md` ve `baslat.bat` Kurulumu
- [ ] **Faz 2:** Veritabanı Mimarisi ve SQLAlchemy Modelleri (SQLite / PostgreSQL Uyumlu)
- [ ] **Faz 3:** KOBİ Kimlik Doğrulama (JWT Auth) ve B2B SaaS Paket Kotası Altyapısı
- [ ] **Faz 4:** KOBİ Ürün Kataloğu ve Maliyet Yönetimi CRUD API'leri
- [ ] **Faz 5:** Saf Python Finansal Motor (KDV, Komisyon, Kargo Baremi, Taban Fiyat & Kritik Marj Rozeti)
- [ ] **Faz 6:** Rakip Veri Girişi ve Token-Tasarruflu Yorum Ön-Filtreleme Katmanı
- [ ] **Faz 7:** Gemini API Entegrasyonu — Anlamsal (Semantik) Rakip Ürün Eşleştirme
- [ ] **Faz 8:** Gemini API Entegrasyonu — Yorum Madenciliği ve Özellik Bazlı Duygu Analizi (ABSA)
- [ ] **Faz 9:** Hibrit Karar Motoru — Finansal Matematik + AI İçgörü Birleştirme ve Aksiyoner İpuçları
- [ ] **Faz 10:** Yönetici Özeti, Geçmiş Raporlar, Dışa Aktarım ve Tek Tıkla Demo Veri Yükleyici (`seed_demo_data`)
- [ ] **Faz 11:** Frontend Tasarım Sistemi, Tailwind CSS v3.4.16 Kurulumu ve Ana Dashboard İskeleti
- [ ] **Faz 12:** Frontend — Ürün Ekleme, Canlı Kâr Simülatörü (Kritik Uyarı Rozetli) ve Rakip Tablosu
- [ ] **Faz 13:** Frontend — ABSA Şikâyet Grafikleri, AI Ticari İpucu Kartları ve Demo Veri Butonu
- [ ] **Faz 14:** Uçtan Uca Entegrasyon Testleri, Pytest Birim Testleri ve Hata Yakalama
- [ ] **Faz 15:** PostgreSQL 16.4 Geçişi, Render Canlı Deploy ve Final Dokümantasyon
