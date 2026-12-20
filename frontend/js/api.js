// Merkezi API istemcisi: oturum anahtarı, hata çevirisi, 401 yönlendirme ve 403 kota olayı.

const TOKEN_KEY = "fr_token";
const USER_KEY = "fr_user";
const DEFAULT_TIMEOUT_MS = 30_000;
// Sunucu süresi dolmadan birkaç saniye önce yerelde de bitmiş sayılır.
const EXPIRY_SKEW_SECONDS = 30;

export const LOGIN_PAGE = "/login.html";
export const QUOTA_EXCEEDED_EVENT = "fr:quota-exceeded";
export const QUOTA_CHANGED_EVENT = "fr:quota-changed";
/** Ürün eklendi, güncellendi veya silindi; özet ekranları tazelenmeli. detail: {source} */
export const PRODUCTS_CHANGED_EVENT = "fr:products-changed";
/** Yeni pazar analizi raporu kaydedildi. detail: {productId, reportId} */
export const REPORTS_CHANGED_EVENT = "fr:reports-changed";

const FIELD_LABELS = {
  email: "E-posta",
  password: "Şifre",
  company_name: "Firma adı",
  name: "Ürün adı",
  category: "Kategori",
  marketplace: "Pazaryeri",
  sku: "Stok kodu",
  purchase_cost: "Alış maliyeti",
  current_price: "Satış fiyatı",
  vat_rate: "KDV oranı",
  commission_rate: "Komisyon oranı",
  shipping_cost: "Kargo gideri",
  packaging_cost: "Paketleme gideri",
  campaign_discount_percent: "Kampanya indirimi",
  ad_cost_per_unit: "Reklam gideri",
  return_rate_percent: "İade oranı",
  return_cost_per_return: "İade başına gider",
  competitor_name: "Rakip ürün adı",
  competitor_price: "Rakip fiyatı",
  reviews: "Müşteri yorumları",
};

const TYPE_MESSAGES = {
  missing: "zorunlu bir alandır.",
  string_type: "metin olmalıdır.",
  string_too_short: "çok kısa.",
  string_too_long: "çok uzun.",
  float_parsing: "geçerli bir sayı olmalıdır.",
  decimal_parsing: "geçerli bir sayı olmalıdır.",
  int_parsing: "tam sayı olmalıdır.",
  greater_than: "sıfırdan büyük olmalıdır.",
  greater_than_equal: "negatif olamaz.",
  less_than_equal: "izin verilen üst sınırı aşıyor.",
  enum: "listedeki seçeneklerden biri olmalıdır.",
  too_long: "çok fazla öğe içeriyor.",
};

export class ApiError extends Error {
  constructor(message, { status = 0, detail = null, handled = false } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    // true ise kullanıcıya zaten gösterildi (yönlendirme veya kota penceresi).
    this.handled = handled;
  }
}

// --- Oturum saklama ---

function decodeTokenPayload(token) {
  try {
    const part = token.split(".")[1];
    const base64 = part.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(part.length / 4) * 4, "=");
    const json = new TextDecoder().decode(Uint8Array.from(atob(base64), (c) => c.charCodeAt(0)));
    return JSON.parse(json);
  } catch {
    return null;
  }
}

export function isTokenUsable(token) {
  if (typeof token !== "string" || token.split(".").length !== 3) return false;
  const payload = decodeTokenPayload(token);
  if (!payload || typeof payload.exp !== "number") return false;
  return payload.exp - EXPIRY_SKEW_SECONDS > Date.now() / 1000;
}

function readStorage(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function getToken() {
  const token = readStorage(TOKEN_KEY);
  if (token && !isTokenUsable(token)) {
    clearSession();
    return null;
  }
  return token;
}

export function getCachedUser() {
  try {
    return JSON.parse(readStorage(USER_KEY) ?? "null");
  } catch {
    return null;
  }
}

export function saveSession(token, user) {
  localStorage.setItem(TOKEN_KEY, token);
  if (user) cacheUser(user);
}

export function cacheUser(user) {
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearSession() {
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  } catch {
    /* depolama kapalıysa yapılacak bir şey yok */
  }
}

export const SESSION_STORAGE_KEYS = Object.freeze({ token: TOKEN_KEY, user: USER_KEY });

// --- Hata çevirisi ---

function fieldLabel(loc) {
  if (!Array.isArray(loc)) return "";
  const names = loc.filter((part) => typeof part === "string" && part !== "body");
  const key = names.at(-1);
  return key ? (FIELD_LABELS[key] ?? "") : "";
}

function validationMessage(item) {
  if (!item || typeof item !== "object") return "";
  const raw = typeof item.msg === "string" ? item.msg : "";
  // Sunucunun kendi Türkçe doğrulama mesajları "Value error, ..." önekiyle gelir.
  if (raw.startsWith("Value error, ")) return raw.slice("Value error, ".length);
  const label = fieldLabel(item.loc);
  const suffix = TYPE_MESSAGES[item.type];
  if (suffix) return label ? `${label} ${suffix}` : `Bir alan ${suffix}`;
  return label ? `${label} alanını kontrol edin.` : "Girilen bilgileri kontrol edin.";
}

export function messageFromDetail(detail, status) {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length) {
    const messages = [...new Set(detail.map(validationMessage).filter(Boolean))];
    if (messages.length) return messages.slice(0, 3).join(" ");
  }
  if (status === 401) return "Oturumunuz sona erdi. Lütfen tekrar giriş yapın.";
  if (status === 403) return "Bu işlem için yetkiniz yok.";
  if (status === 404) return "Aradığınız kayıt bulunamadı.";
  if (status === 409) return "Bu kayıt zaten mevcut.";
  if (status === 413) return "Gönderilen veri çok büyük.";
  if (status === 422) return "Girilen bilgileri kontrol edin.";
  if (status === 429) return "Çok sık istek gönderildi. Lütfen biraz bekleyip tekrar deneyin.";
  if (status === 502 || status === 503 || status === 504) {
    return "Hizmet şu anda yanıt vermiyor. Lütfen birkaç dakika sonra tekrar deneyin.";
  }
  if (status >= 500) return "Sunucuda beklenmeyen bir sorun oluştu. Lütfen biraz sonra tekrar deneyin.";
  return "İşlem tamamlanamadı. Lütfen tekrar deneyin.";
}

// --- İstek ---

let redirecting = false;

function currentReturnHash() {
  return location.pathname === LOGIN_PAGE ? "" : location.hash;
}

export function redirectToLogin(reason = "") {
  if (redirecting) return;
  redirecting = true;
  clearSession();
  const params = new URLSearchParams();
  if (reason) params.set("neden", reason);
  const back = currentReturnHash();
  if (back) params.set("donus", back);
  const query = params.toString();
  location.replace(query ? `${LOGIN_PAGE}?${query}` : LOGIN_PAGE);
}

async function parseBody(response, responseType) {
  if (response.status === 204) return null;
  if (responseType === "blob") return response.blob();
  const type = response.headers.get("content-type") ?? "";
  if (type.includes("application/json")) {
    try {
      return await response.json();
    } catch {
      return null;
    }
  }
  return response.text();
}

/**
 * @param {string} path  "/api/..." ile başlayan yol
 * @param {{method?: string, body?: unknown, auth?: boolean, timeoutMs?: number,
 *          responseType?: "json" | "blob", signal?: AbortSignal}} [options]
 */
export async function request(path, options = {}) {
  const {
    method = "GET",
    body,
    rawBody,
    contentType = "application/octet-stream",
    auth = true,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    responseType = "json",
    signal,
  } = options;
  if (!path.startsWith("/api/")) throw new ApiError("Geçersiz istek adresi.");

  const headers = { Accept: responseType === "blob" ? "*/*" : "application/json" };
  if (rawBody !== undefined) headers["Content-Type"] = contentType;
  else if (body !== undefined) headers["Content-Type"] = "application/json";
  if (auth) {
    const token = getToken();
    if (!token) {
      redirectToLogin("oturum-bitti");
      throw new ApiError("Oturumunuz sona erdi. Lütfen tekrar giriş yapın.", { status: 401, handled: true });
    }
    headers.Authorization = `Bearer ${token}`;
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(new DOMException("timeout", "TimeoutError")), timeoutMs);
  const onAbort = () => controller.abort(signal.reason);
  signal?.addEventListener("abort", onAbort, { once: true });

  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: rawBody !== undefined ? rawBody : body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
      credentials: "same-origin",
    });
  } catch (error) {
    if (signal?.aborted) throw new ApiError("İşlem iptal edildi.", { handled: true });
    if (controller.signal.aborted) {
      throw new ApiError("Sunucu zamanında yanıt vermedi. Lütfen tekrar deneyin.");
    }
    if (location.protocol === "file:") {
      throw new ApiError(
        "Sayfayı doğrudan dosyadan açtınız. Lütfen baslat.bat ile sunucuyu başlatıp http://127.0.0.1:8000 adresinden açın.",
      );
    }
    throw new ApiError(
      "Sunucuya ulaşılamadı. Uygulama sunucusunun (baslat.bat) açık olduğundan emin olup tekrar deneyin.",
    );
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onAbort);
  }

  const data = await parseBody(response, response.ok ? responseType : "json");
  if (response.ok) return data;

  const detail = data && typeof data === "object" ? data.detail : null;
  const message = messageFromDetail(detail, response.status);

  if (response.status === 401 && auth) {
    redirectToLogin("oturum-bitti");
    throw new ApiError(message, { status: 401, detail, handled: true });
  }
  if (response.status === 403 && response.headers.get("X-Quota-Exceeded") === "true") {
    window.dispatchEvent(new CustomEvent(QUOTA_EXCEEDED_EVENT, { detail: { message } }));
    throw new ApiError(message, { status: 403, detail, handled: true });
  }
  throw new ApiError(message, { status: response.status, detail });
}

export const api = {
  get: (path, options) => request(path, { ...options, method: "GET" }),
  post: (path, body, options) => request(path, { ...options, method: "POST", body }),
  put: (path, body, options) => request(path, { ...options, method: "PUT", body }),
  del: (path, options) => request(path, { ...options, method: "DELETE" }),
};

/** Sunucudan gelen güncel hak bilgisini üst bara iletir. */
export function announceQuota(quota) {
  if (quota && typeof quota === "object") {
    window.dispatchEvent(new CustomEvent(QUOTA_CHANGED_EVENT, { detail: quota }));
  }
}
