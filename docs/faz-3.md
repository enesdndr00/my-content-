# Faz 3: KOBİ Kimlik Doğrulama (JWT) ve B2B SaaS Kota Altyapısı

## 🎯 Amaç
KOBİ kullanıcılarının güvenli şekilde kayıt olup giriş yapabilmesini sağlamak ve B2B SaaS iş modeline uygun Freemium / Pro paket analiz kotası kontrolünü devreye almak.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `backend/app/core/security.py`
- `backend/app/schemas/auth.py`
- `backend/app/api/deps.py`
- `backend/app/api/routes/auth.py`

## ⚙️ Teknik Gereksinimler
1. `security.py` içinde `passlib[bcrypt]` ile şifre hashleme/doğrulama ve `python-jose` ile JWT Access Token üretim fonksiyonlarını yaz.
2. `POST /api/auth/register` ve `POST /api/auth/login` endpoint'lerini oluştur.
3. `api/deps.py` içinde `get_current_user` dependency'sini yaz; token geçersizse HTTP 401 döndür.
4. `check_analysis_quota(user)` yardımcı fonksiyonunu yaz: `plan_type == "freemium"` ise aylık maksimum **5 AI analizine** izin ver; limit dolduğunda HTTP 403 ile Türkçe paket yükseltme mesajı döndür. `pro` pakette sınır uygulanmaz.

## ✅ Kabul Kriterleri
- [ ] Kayıt ve giriş işlemleri çalışıyor, JWT token üretiliyor.
- [ ] Freemium kullanıcısı 5 analiz hakkını doldurduğunda 6. istekte anlaşılır Türkçe uyarı ile engelleniyor.
- [ ] `docs/PROGRESS.md` güncellendi.
