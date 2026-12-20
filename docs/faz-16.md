# Faz 16: Kampanya, İade ve Reklam Giderleri + Toplu Ürün İçe Aktarma (CSV)

## 🎯 Amaç
Kâr hesabını gerçek satış hayatına yaklaştırmak: kampanya indirimi, iade oranı ve reklam gideri kâr hesabına girsin; KOBİ'nin yüzlerce ürününü tek tek girmesi yerine CSV dosyasıyla toplu içe aktarabilsin.

## 📂 Oluşturulan / Güncellenen Dosyalar
- `backend/app/services/finance_engine.py` (kampanya indirimi, reklam gideri, iade gideri)
- `backend/app/models/product.py`, `backend/app/schemas/product.py`, `backend/app/schemas/finance.py`
- `backend/app/api/routes/products.py` (`POST /api/products/import`), `backend/app/api/routes/finance.py`
- `backend/app/services/product_import.py` (yeni)
- `frontend/index.html`, `frontend/js/products.js`, `frontend/js/simulator.js`, `frontend/js/api.js`, `frontend/js/product_import.js` (yeni)
- `backend/tests/test_campaign_import.py` (yeni)

## ⚙️ Teknik Gereksinimler
1. **Kampanya indirimi:** Ürün kartında yüzde indirim alanı. Ödenen fiyat `liste fiyatı × (1 − indirim)` olarak hesaplanır; komisyon ve KDV bu ödenen fiyat üzerinden çıkar. Taban ve hedef fiyatlar liste fiyatı üzerinden döner.
2. **Reklam gideri:** Ürün başına KDV dahil girilir. Kâra yalnızca KDV hariç kısmı yansır (KDV, hizmet alımında indirilebilir).
3. **İade gideri:** `iade oranı (%) × iade başına gider` olarak beklenen iade maliyeti kâr hesabından düşer.
4. **Toplu içe aktarma:** `;` veya `,` ayırıcılı CSV; `utf-8-sig` ve `cp1254` kodlaması; Türkçe sayı biçimi (`1.299,90`); başlık eşanlamlıları (Türkçe harf katlamalı).
5. **Kısmi başarı:** Geçerli satırlar kaydedilir; hatalı satırlar satır numarasıyla listelenir. Mevcut ürünler (pazaryeri + SKU, büyük/küçük harf duyarsız) atlanır ve raporlanır.
6. **Sınırlar:** En fazla 300 KB dosya, 500 satır. Aşımda istek reddedilir.
7. **Hibrit kural korunur:** Tüm hesap `finance_engine.py` içinde deterministik Decimal ile yapılır; Gemini kullanılmaz.

## ✅ Kabul Kriterleri
- [x] Kampanya indirimi, ödenen fiyat üzerinden komisyon ve KDV'yi doğru azaltır (`test_campaign_import.py`).
- [x] Reklam gideri KDV dahil girilir, kâra yalnızca KDV hariç kısmı yansır.
- [x] Ürün kartı, simülatör, analiz raporu ve Genel Bakış aynı taban fiyatı verir.
- [x] CSV içe aktarma: geçerli satırlar kaydedilir, atlanan ve hatalı satırlar satır numarasıyla raporlanır.
- [x] Geçersiz kampanya, reklam ve iade değerleri 422 ile reddedilir.
- [x] Tüm test paketi geçiyor (509 test); Tailwind CSS yeniden derlendi.
- [ ] Canlı Render ortamında toplu içe aktarma smoke testi (deploy sonrası).

## 📝 Tasarım Kararları
- Kampanya, liste fiyatına uygulanır; taban fiyat ve hedef fiyat liste fiyatı cinsinden döner, böylece KOBİ'nin etiket fiyatı tek kaynak olarak kalır.
- Reklam gideri KDV dahil girilir çünkü pazaryeri ve reklam faturaları genellikle KDV dahil gelir; kâra yalnızca KDV hariç kısım yazılır.
- İade gideri = iade oranı × iade başına gider; beklenen değer olarak hesaplanır, tek bir iadeyi değil ortalamayı yansıtır.
- İçe aktarmada hatalı satır tüm dosyayı reddetmez; kullanıcı düzeltilmesi gereken satırları görür.
