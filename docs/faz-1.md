# Faz 1: Proje İskeleti, Ortam Yapılandırması ve Hızlı Başlatma

## 🎯 Amaç
FiyatRadar AI projesinin temiz klasör hiyerarşisini kurmak, sabit teknoloji sürümlerini kilitlemek, fazlar arası hafıza dosyasını (`PROGRESS.md`) oluşturmak ve Windows'ta tek tıkla başlatma (`baslat.bat`) altyapısını hazırlamak.

## 📂 Oluşturulacak Dosyalar
- `backend/requirements.txt`
- `backend/.env.example`
- `backend/app/__init__.py`
- `backend/app/core/config.py`
- `backend/app/main.py`
- `frontend/index.html`
- `docs/PROGRESS.md`
- `baslat.bat`

## ⚙️ Teknik Gereksinimler
1. `requirements.txt` içine tam sürümleri yaz: `fastapi==0.115.6`, `uvicorn==0.34.0`, `pydantic==2.10.3`, `pydantic-settings==2.7.0`, `sqlalchemy==2.0.36`, `google-genai==1.5.0`, `python-jose[cryptography]`, `passlib[bcrypt]`, `pytest`.
2. `app/core/config.py` içinde `pydantic-settings` kullanarak `APP_NAME`, `DATABASE_URL` (varsayılan: `sqlite:///./fiyatradar.db`), `GEMINI_API_KEY`, `SECRET_KEY` değişkenlerini tanımla.
3. `app/main.py` içinde FastAPI uygulamasını başlat, CORS ayarlarını yapılandır ve `{"status": "ok", "service": "FiyatRadar AI"}` dönen `GET /api/health` endpoint'ini yaz.
4. Windows için `baslat.bat` oluştur: sanal ortamı aktif edip `uvicorn app.main:app --reload` komutunu başlatsın ve `http://127.0.0.1:8000/docs` adresini tarayıcıda açsın.
5. `docs/PROGRESS.md` dosyasını başlat ve Faz 1 çıktısını kaydet.

## ✅ Kabul Kriterleri
- [ ] Klasör yapısı (`backend/app/core`, `backend/app/models`, `backend/app/schemas`, `backend/app/services`, `backend/app/api`, `frontend`, `docs`) oluşturuldu.
- [ ] `GET /api/health` isteği HTTP 200 döndürüyor.
- [ ] `.env` dosyası `.gitignore` içinde korunuyor.
- [ ] `docs/PROGRESS.md` güncellendi.
