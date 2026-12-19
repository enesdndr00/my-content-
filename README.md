# FiyatRadar AI

## Proje Künyesi
- **Projenin Adı:** FiyatRadar AI
- **Projenin Konusu ve Amacı:** E-ticaret satıcıları için benzer rakip ürünleri yapay zekâ ile otomatik bulan, pazaryeri komisyonu ve kargo baremine göre net kâr koruma eşiği hesaplayan ve Gemini ile fiyat kırmadan satış artıran stratejiler üreten B2B SaaS platformudur.
- **Kullanılan Temel Teknolojiler:** HTML5, Tailwind CSS v3.4.16, Vanilla JS (ES2023), Python 3.14.10, FastAPI 0.115.6, SQLite (yerel) / PostgreSQL 16 (canlı, Render), Google Gemini (`gemini-2.5-flash`)
- **Öğrencinin Adı Soyadı:** Enes Dündar
- **Öğrenci Numarası / Program:** 26019921016 / Yapay Zekâ Operatörlüğü
- **Dersin Adı ve Kodu:** Güncel Yapay Zeka Uygulamaları
- **Danışman Öğretim Elemanı:** Öğr. Gör. Celal DEMİR
- **Depo:** https://github.com/enesdundar2665-ai/my-content-

## Ne işe yarar
Trendyol ve Hepsiburada'da satış yapan bir KOBİ, ürününün adını ve maliyetini girer. FiyatRadar benzer rakipleri eşleştirir, müşteri yorumlarındaki şikâyetleri özetler ve satış fiyatının zarar ettirip ettirmediğini kuruşu kuruşuna söyler. Fiyat önerisi, zarar etmeme sınırının altına inemez.

## Mimari
Tek süreç hem API'yi hem arayüzü sunar. `backend/app/main.py` FastAPI uygulamasıdır; `frontend/` klasörü kök adresten (`/`) statik dosya olarak açılır. `/api/*` yolları önce eşleşir, arayüz onların üzerine yazmaz.

| Katman | Nerede | Görevi |
| --- | --- | --- |
| Arayüz | `frontend/` | Giriş, ürünler, kâr simülatörü, rakip analizi, geçmiş raporlar. React yok; Tailwind önceden `frontend/css/app.css` olarak derlenir. |
| Kimlik ve kota | `app/api/routes/auth.py`, `app/api/deps.py` | Kayıt, giriş, her sorguda `user_id` filtresi. Freemium ayda 5 analiz. |
| Kâr motoru | `app/services/finance_engine.py` | KDV, komisyon, kargo, paketleme, zarar etmeme sınırı, kritik marj. Yapay zekâ çağırmaz. |
| Rakip ve yorum | `app/services/text_cleaner.py`, `gemini_matcher.py`, `gemini_absa.py` | Kısa ve dolgu yorumlar Python'da elenir. Kalan metin Gemini'ye yapılandırılmış JSON olarak gider. |
| Karar | `app/services/hybrid_advisor.py` | Finans özeti ile şikâyet özetini birleştirir. Sınırın altındaki fiyat kartını yükseltir veya değiştirir. |
| Kayıt | `app/models/` | `users`, `products`, `competitor_products`, `review_batches`, `analysis_reports`. Hepsi `user_id` ile ayrılır. |

Yerel veritabanı SQLite'tır (`backend/fiyatradar.db`). Canlıda Render PostgreSQL 16 kullanılır. Aynı SQLAlchemy modelleri ikisinde de geçerlidir: JSON alanları PostgreSQL'de JSONB olur.

Çalışma sürümü Python 3.14.10'dur. Pydantic 2.12.0 bu sürümle kurulur; 2.10.3 Python 3.14'e kurulmadığı için onaylı olarak 2.12.0'a alınmıştır.

## Hibrit Hesaplama Kuralı
Kâr marjı, KDV, pazaryeri komisyonu, kargo ve paketleme, zarar etmeme sınırı (taban fiyat) ve %10 altı kritik marj uyarısı Gemini'ye sorulmaz. Hepsi `calculate_unit_economics`, `calculate_breakeven_price` ve `classify_profit` ile `Decimal` üzerinden, kuruşa yuvarlanarak hesaplanır.

Gemini yalnız üç iş için kullanılır: rakip ürünün gerçekten aynı ürün olup olmadığı, yorumlardaki şikâyet başlıkları ve ticari aksiyon metni. Model bir fiyat yazsa bile `apply_plan_guards` bu fiyatı zarar etmeme sınırının altında bırakmaz. Aynı ürün ve aynı rakip verisi tekrar analiz edilirse sonuç `input_hash` ile kayıttan gelir; kota düşmez.

Satış ve alış tutarı ürünün KDV oranındadır. Kargo ve paketleme faturası %20 KDV'dir. Komisyon KDV hariçtir; fatura KDV'si dökümde görünür, net kâra ikinci kez yüklenmez.

## Güvenlik
- `GEMINI_API_KEY`, `SECRET_KEY` ve `DATABASE_URL` kodun içinde durmaz. `pydantic-settings` bunları ortamdan okur. Örnek boş şablon: `backend/.env.example`.
- Şifreler `passlib[bcrypt]` ile hashlenir.
- Bir firmanın isteği başka firmanın ürününe, yorumuna veya raporuna denk gelirse yanıt 404'tür.
- Canlı PostgreSQL'de `SECRET_KEY` 32 karakterden kısaysa süreç açılmaz.
- Canlı veritabanının dış internet erişimi kapalıdır; web servisi Render iç ağından bağlanır. Dış adres kullanılıyorsa bağlantı `sslmode=require` ile açılır.

## Yerel kurulum
1. Python 3.14 kurulu olsun.
2. `backend/.env.example` dosyasını `backend/.env` olarak kopyalayın.
3. `SECRET_KEY` üretin:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

4. Analiz çalıştırmak için `GEMINI_API_KEY` yazın. Anahtar yokken ürün ekleme ve kâr simülatörü çalışır; rakip analizi yapay zekâ adımında durur.
5. Proje klasöründe `baslat.bat` çalıştırın. Betik sanal ortamı kurar, bağımlılıkları yükler ve http://127.0.0.1:8000/ adresini açar. Oturum yoksa tarayıcı giriş sayfasına gider.

**Kayıt Ol** ile hesap açın. Genel Bakış'taki **Örnek Veri Yükle (Demo)** düğmesi kârlı, kritik marjlı ve zarar eden üç örnek ürünü yorumlarıyla ekler; analiz hakkından düşmez.

## Test
Depo kökünden:

```bash
pytest
```

Testler SQLite kullanır, Gemini'ye ve PostgreSQL'e bağlanmaz. PostgreSQL adresinin nasıl düzeltildiği `backend/tests/test_deploy_config.py` içindedir.

## Canlı demo (Render)
`render.yaml` tek web servisi (`fiyatradar-ai`) ve bir PostgreSQL 16 veritabanı (`fiyatradar-db`) tanımlar. İkisi de Frankfurt bölgesindedir; iç ağ adresi ancak aynı bölgede çözülür. Python sürümü `3.14.10` olarak sabitlenir. PostgreSQL alanı ana sürüm kabul eder (`"16"`). 16.4 bu hattın yamasıdır; Render yama numarasını kendisi uygular.

Blueprint'i açmak için:

1. Değişiklikler GitHub deposuna gönderilmiş olsun.
2. [Render](https://render.com) → **New** → **Blueprint**.
3. `enesdundar2665-ai/my-content-` deposunu seçin.
4. `GEMINI_API_KEY` sorulunca anahtarı yapıştırın. `SECRET_KEY` Render tarafından üretilir. `DATABASE_URL` veritabanının iç ağ adresinden gelir.
5. Uygula. İlk açılışta ücretsiz servis uykudan kalktığı için yarım dakika sürebilir.
6. Pano'daki `fiyatradar-ai` adresini açın. Sağlık kontrolü `/api/health` yoludur.

Canlı sitede yerel kurulumdaki gibi kayıt olup **Örnek Veri Yükle (Demo)** ile üç ürünü getirin, **Rakip & Yorum Analizi** sekmesinden analizi çalıştırın. Kâr rakamları sunucuda, yapay zekâdan bağımsız hesaplanır.

## Klasör yapısı
- `docs/`: `faz-1.md` – `faz-15.md` ve `PROGRESS.md`.
- `ROADMAP.md`: 15 fazın listesi.
- `backend/`: FastAPI, modeller, kâr motoru, Gemini servisleri, testler.
- `frontend/`: Giriş, panel ve derlenmiş Tailwind CSS.
- `render.yaml`: Canlı servis ve PostgreSQL tanımı.
- `baslat.bat`: Yerel sunucu.
- `tailwind-derle.bat`: Arayüz stilleri değişince CSS'i yeniden üretir.
