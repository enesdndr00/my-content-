# Faz 4: KOBİ Ürün Kataloğu ve Maliyet Yönetimi CRUD API'leri

## 🎯 Amaç
Satıcıların kendi ürünlerini, maliyet kalemlerini ve pazaryeri komisyon/KDV oranlarını güvenli bir şekilde ekleyip listeleyebileceği, güncelleyebileceği ve silebileceği REST API uçlarını geliştirmek.

## 📂 Oluşturulacak / Güncellenecek Dosyalar
- `backend/app/schemas/product.py`
- `backend/app/api/routes/products.py`
- `backend/app/main.py` (router kaydı)

## ⚙️ Teknik Gereksinimler
1. Pydantic `ProductCreate`, `ProductUpdate` ve `ProductResponse` şemalarını oluştur; negatif fiyat, negatif maliyet veya `%100` üzeri komisyon/KDV girişlerini doğrulama katmanında reddet.
2. `POST /api/products`, `GET /api/products`, `GET /api/products/{id}`, `PUT /api/products/{id}` ve `DELETE /api/products/{id}` endpoint'lerini yaz.
3. **Kiracı İzolasyonu:** Tüm sorgularda `Product.user_id == current_user.id` filtresini zorunlu kıl; başka bir kullanıcıya ait ürün ID'si sorgulanırsa HTTP 404 döndür.

## ✅ Kabul Kriterleri
- [ ] Ürün ekleme, listeleme, güncelleme ve silme işlemleri çalışıyor.
- [ ] Kullanıcı A, Kullanıcı B'nin ürün ID'sini bilse dahi erişemiyor.
- [ ] Geçersiz maliyet/oran girişleri Pydantic tarafından açıklayıcı mesajla reddediliyor.
- [ ] `docs/PROGRESS.md` güncellendi.
