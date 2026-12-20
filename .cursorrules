# FiyatRadar AI — Kod Asistanı Geliştirme Kuralları

## 1. Mimari, Token Disiplini ve Durum Hafızası
- Tek seferde yalnızca aktif olan `docs/faz-X.md` dosyasındaki görevleri uygula; sonraki fazların kodunu önceden yazma.
- **Durum Hafızası (`docs/PROGRESS.md`):** Her fazı tamamladığında `docs/PROGRESS.md` dosyasına o fazda oluşturulan dosya yollarını, tablo/sınıf adlarını ve kritik fonksiyon imzalarını en fazla 5 satırla özetle. Yeni faza başlarken yalnızca `docs/PROGRESS.md` ve ilgili `docs/faz-X.md` dosyasını oku.
- Teknoloji sürümlerine sadık kal: Python 3.14.0, FastAPI 0.115.6, Pydantic 2.10.3, SQLAlchemy 2.0.36, google-genai 1.5.0 (`gemini-3.5-flash-lite`), Tailwind CSS v3.4.16.
- **Hibrit Hesaplama Kuralı:** Kâr marjı, KDV, komisyon, kargo baremi, başabaş (taban) fiyat ve kritik kâr marjı uyarıları ASLA Gemini API'ye yaptırılmaz. Tüm matematik `app/services/finance_engine.py` içindeki saf Python fonksiyonlarıyla deterministik olarak hesaplanır.

## 2. Güvenlik Kuralları (Security)
- API anahtarlarını (`GEMINI_API_KEY`, `SECRET_KEY`, `DATABASE_URL`) asla kod içine gömme; `pydantic-settings` ile `.env` dosyasından oku.
- Şifreleri `passlib[bcrypt]` ile hashle; düz metin şifre saklama veya loglama.
- Her veritabanı sorgusunda `user_id` filtresi uygulayarak B2B kiracı (tenant) izolasyonu sağla; hiçbir KOBİ başka bir satıcının maliyet veya analiz verisini görememelidir.
- Kullanıcıdan gelen tüm metin ve yorum girdilerini Pydantic şemalarıyla doğrula; XSS ve SQL Injection risklerine karşı sanitize et.

## 3. Performans, Hız ve Token Tasarrufu Kuralları
- Veritabanı sorgularında N+1 problemini önlemek için SQLAlchemy `selectinload` / `joinedload` kullan.
- **Yorum Ön-Filtreleme Kuralı:** Gemini API'ye yorum göndermeden önce saf Python ile 15 karakterden kısa, mükerrer veya bilgi içermeyen dolgu yorumları ("teşekkürler", "hızlı kargo" vb.) ele.
- Gemini API çağrılarında yalnızca `response_schema` ile kesin Structured JSON çıktısı iste; aynı ürün ve rakip verisi için tekrarlayan çağrıları önlemek adına veritabanında önbellekleme (hash kontrolü) uygula.

## 4. Kullanıcı Deneyimi (UX) ve Front-End Tasarım Kalitesi
- Vanilla JS (`ES2023`) kullan; React, Vue veya harici ağır JS framework'leri ekleme.
- **Sıfır Jargon Kuralı:** Arayüzde KOBİ esnafını yoracak teknik terimler (ABSA, LLM, token, JSON, embedding vb.) yerine ticari ve anlaşılır ifadeler kullan ("Müşteri Şikâyet Analizi", "Zarar Etmeme Sınırı", "Kritik Marj Uyarısı").
- Tüm API isteklerinde yükleme durumu (loading spinner / skeleton), başarı bildirimi ve anlaşılır Türkçe hata mesajları göster.
- Tailwind CSS v3.4.16 ile kurumsal B2B SaaS estetiği (yüksek kontrast, okunabilir tipografi, mobil/masaüstü uyumlu grid, kâr/zarar ve tehlike bölgesi için net yeşil/kırmızı rozetler) uygula.

## 5. Karar Verme
- Aktif görev veya faz içinde daha iyi olacağını düşündüğün teknik kararları (isimlendirme, indeks, kısıt, doğrulama, hata mesajı, küçük UX, kabul kriterini güçlendiren ekler) kullanıcıya sormadan uygula; bitince raporda neyi neden seçtiğini kısaca yaz.
- Yine sor: sonraki faza geçmek, git commit/push, sabitlenmiş sürümü değiştirmek, faz dokümanındaki bir kabul kriterini değiştirmek, veri silmek, sır veya anahtar içeren dosyaya dokunmak.
