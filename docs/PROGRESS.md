# FiyatRadar AI — Faz İlerleme ve Durum Hafızası

> **Not:** Kod asistanı her fazı tamamladığında buraya o fazda oluşturulan dosya yollarını ve önemli fonksiyon imzalarını en fazla 5 satırla özetler.

- **Faz 1 (tamam):** `backend/app/core/config.py` → `Settings` / `settings` (`APP_NAME`, `DATABASE_URL`, `GEMINI_API_KEY`, `SECRET_KEY`, `.env` okur).
- `backend/app/main.py` → `app = FastAPI(...)`, CORS, `health()` → `GET /api/health` = `{"status": "ok", "service": "FiyatRadar AI"}`.
- Boş paketler: `app/core`, `app/models`, `app/schemas`, `app/services`, `app/api`; ayrıca `frontend/index.html`, `baslat.bat`, `.gitignore`, `backend/venv`.
- Sürüm notu: Python 3.14.10 nedeniyle `pydantic==2.12.0` (kullanıcı onaylı; 2.10.3 Python 3.14'e kurulmuyor). Diğer pinler aynı.
- **Faz 2 (tamam):** `backend/app/core/database.py` → `engine`, `SessionLocal`, `Base`, `get_db()`, `init_db()` (lifespan'de `create_all`), `JSONType` (PG'de JSONB), `utcnow()`; SQLite'ta `check_same_thread=False` + `PRAGMA foreign_keys=ON`.
- Modeller (`app/models/`): `User`(users, `PlanType` freemium/pro), `Product`(products, `Marketplace` Trendyol/Hepsiburada, para alanları `Numeric(12,2)`→`Decimal`), `CompetitorProduct`(competitor_products), `ReviewBatch`(review_batches, `raw_reviews`/`cleaned_reviews` JSON liste, `content_hash` String(64), index `(user_id, content_hash)`), `AnalysisReport`(analysis_reports, `financial_summary`/`complaint_analysis`/`action_recommendations` JSON).
- Ürün/rakip/yorum/rapor tablolarının hepsinde `user_id` NOT NULL FK → `users.id` (ondelete CASCADE); `uq_products_user_marketplace_sku`.
- Kısıt: SQLAlchemy 2.0.36 + Py3.14'te `Mapped[X | None]`/`Optional` çöküyor → `Mapped[X]` + `nullable=True` kullan.
- **Faz 3 (tamam):** `app/core/security.py` → `hash_password`, `verify_password`, `create_access_token` (HS256, 24 saat, `settings.SECRET_KEY`).
- `app/schemas/auth.py` → `RegisterRequest`, `LoginRequest`, `TokenResponse`, `UserPublic`.
- `app/api/deps.py` → `get_current_user` (geçersiz jeton 401), `check_analysis_quota(user)` (freemium `monthly_analysis_count >= 5` ise 403 Türkçe; `pro` serbest). Sayaç bu fazda artırılmaz.
- `app/api/routes/auth.py` → `POST /api/auth/register` (201 + jeton), `POST /api/auth/login`, `GET /api/auth/me`. `main.py` bu yönlendiriciyi bağlar.
- **Faz 4 (tamam):** `app/schemas/product.py` → `ProductCreate`, `ProductUpdate`, `ProductResponse`. Negatif tutar ve 0–100 dışı KDV/komisyon Pydantic ile reddedilir.
- `app/api/routes/products.py` → `create_product`, `list_products`, `get_product`, `update_product`, `delete_product`. Sorgu `Product.user_id == current_user.id`; yabancı veya yok kayıt 404.
- `main.py` `/api/products` yönlendiricisini bağlar. Aynı kullanıcı+pazaryeri+stok kodu 409. Boş stok kodu `NULL`. PUT yalnız gönderilen alanları yazar.
- **Faz 5 (tamam):** `app/services/finance_engine.py` → `calculate_unit_economics(...)`, `calculate_breakeven_price(...)`, `classify_profit(...)`. KDV dahil mahsup; komisyon = satış × oran / 100. Durum: `LOSS` / `CRITICAL_MARGIN` (< %10) / `HEALTHY`.
- `app/schemas/finance.py` → `FinanceSimulateRequest`, `FinanceSimulateResponse`. `app/api/routes/finance.py` → `simulate_finance`. `POST /api/finance/simulate` oturum ister, kayıt yazmaz, kota düşürmez.
- Taban fiyat ile %15 / %25 hedefleri, kuruşa yuvarlanmış motor yeniden sağlanana kadar en düşük satış fiyatıdır. İmkânsız hedef `null` + Türkçe not.
- `main.py` `/api/finance` yönlendiricisini bağlar. Yapay zekâ çağrısı yok.
- Sıradaki: Faz 6 — kullanıcı onayı bekleniyor.
