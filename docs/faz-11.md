# Faz 11: Frontend Tasarım Sistemi, Tailwind CSS v3.4.16 ve Ana Dashboard İskeleti

## 🎯 Amaç
Vanilla JS (ES2023) ve Tailwind CSS v3.4.16 kullanarak KOBİ esnafının kolayca kullanabileceği, teknik jargondan arındırılmış, kurumsal B2B SaaS arayüz iskeletini ve oturum yönetimini kurmak.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `frontend/index.html`
- `frontend/login.html`
- `frontend/js/api.js`
- `frontend/js/auth.js`
- `frontend/js/layout.js`

## ⚙️ Teknik Gereksinimler
1. Tailwind CSS `v3.4.16` yapılandırması ile yüksek kontrastlı, temiz kurumsal tema (koyu lacivert/slate yan menü, açık gri çalışma alanı, kâr için zümrüt yeşili, zarar/uyarı için mercan kırmızısı) kur.
2. `api.js` içinde `fetch` tabanlı merkezi API istemcisi yaz: JWT token'ı `Authorization: Bearer` başlığına otomatik eklesin, HTTP 401 gelirse giriş sayfasına yönlendirsin, HTTP 403 kota uyarısında paket yükseltme modalı açsın.
3. Sol menüde: **Genel Bakış**, **Ürünlerim & Kâr Simülatörü**, **Rakip & Yorum Analizi**, **Geçmiş Raporlar** sekmelerini ve üst barda **Kalan Analiz Hakkı** göstergesini oluştur.
4. **Sıfır Jargon Kuralı:** Arayüz metinlerinde "ABSA", "LLM", "JSON", "Token" gibi kelimeler yer almasın.

## ✅ Kabul Kriterleri
- [ ] Kayıt olma ve giriş yapma ekranları backend JWT endpoint'leri ile çalışıyor.
- [ ] Sayfa yenilendiğinde oturum korunuyor ve mobil/masaüstü ekranlarda menü düzgün görünüyor.
- [ ] `docs/PROGRESS.md` güncellendi.
