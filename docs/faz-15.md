# Faz 15: PostgreSQL 16.4 Geçişi, Render Canlı Deploy ve Final Dokümantasyon

## 🎯 Amaç
Uygulamayı yerel SQLite ortamından Render bulut sunucusu ve PostgreSQL 16.4 veritabanına taşımak, üretim ortamı güvenlik ayarlarını yapmak ve GitHub reposundaki dokümantasyonu tamamlamak.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `render.yaml`
- `backend/app/main.py` (statik frontend dosyalarının FastAPI üzerinden sunulması)
- `README.md`
- `docs/PROGRESS.md`

## ⚙️ Teknik Gereksinimler
1. FastAPI `StaticFiles` ile `frontend/` klasörünü kök URL (`/`) üzerinden sunacak şekilde yapılandır (böylece tek Render servisiyle hem API hem arayüz çalışır).
2. `render.yaml` dosyasında Python `3.14.0` web servisi ve PostgreSQL `16.4` veritabanı tanımlarını oluştur; ortam değişkenlerini (`GEMINI_API_KEY`, `SECRET_KEY`, `DATABASE_URL`) yapılandır.
3. `README.md` dosyasını güncelleyerek proje mimarisini, Hibrit Hesaplama Kuralını, yerel kurulum adımlarını (`baslat.bat`) ve canlı demo kullanımını belgeleyen final sürümünü GitHub'a (`https://github.com/enesdundar2665-ai/my-content-`) pushla.

## ✅ Kabul Kriterleri
- [ ] Render üzerinde PostgreSQL 16.4 bağlantısı ile uygulama canlı URL'den açılıyor.
- [x] GitHub reposunda `ROADMAP.md`, `.cursorrules`, `docs/faz-1.md` – `docs/faz-15.md` ve `docs/PROGRESS.md` eksiksiz yer alıyor.
