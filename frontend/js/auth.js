// Giriş, kayıt, çıkış ve oturum koruması.

import {
  ApiError,
  LOGIN_PAGE,
  SESSION_STORAGE_KEYS,
  api,
  clearSession,
  getToken,
  redirectToLogin,
  saveSession,
} from "./api.js";
import { setBusy } from "./ui.js";

export const APP_PAGE = "/";
const ALLOWED_RETURN_HASHES = new Set(["#genel-bakis", "#urunler", "#rakip-analizi", "#gecmis-raporlar"]);
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const textEncoder = new TextEncoder();

const REASON_MESSAGES = {
  "oturum-bitti": "Oturumunuzun süresi doldu. Kaldığınız yerden devam etmek için tekrar giriş yapın.",
  cikis: "Güvenli çıkış yaptınız.",
};

export function isLoggedIn() {
  return getToken() !== null;
}

/** Oturum yoksa giriş sayfasına gönderir. Sayfa kodu `false` dönerse çalışmayı durdurmalıdır. */
export function requireSession() {
  let hadToken = false;
  try {
    hadToken = localStorage.getItem(SESSION_STORAGE_KEYS.token) !== null;
  } catch {
    /* depolama kapalı */
  }
  if (isLoggedIn()) return true;
  redirectToLogin(hadToken ? "oturum-bitti" : "");
  return false;
}

export async function login(email, password) {
  const data = await api.post("/api/auth/login", { email, password }, { auth: false });
  saveSession(data.access_token, data.user);
  return data.user;
}

export async function register(email, password, companyName) {
  const data = await api.post(
    "/api/auth/register",
    { email, password, company_name: companyName },
    { auth: false },
  );
  saveSession(data.access_token, data.user);
  return data.user;
}

export function logout() {
  clearSession();
  location.replace(`${LOGIN_PAGE}?neden=cikis`);
}

export function safeReturnHash(value) {
  return typeof value === "string" && ALLOWED_RETURN_HASHES.has(value) ? value : "";
}

// --- İstemci tarafı doğrulama (sunucu kurallarıyla aynı) ---

export function normalizeEmail(value) {
  return value.trim().toLowerCase();
}

export function validateEmail(value) {
  const email = normalizeEmail(value);
  if (!email) return "E-posta adresinizi girin.";
  if (email.length > 255 || !EMAIL_RE.test(email)) return "Geçerli bir e-posta adresi girin.";
  return "";
}

export function validatePassword(value, { forRegister = false } = {}) {
  if (!value) return "Şifrenizi girin.";
  if (!forRegister) return "";
  if (value.length < 8) return "Şifre en az 8 karakter olmalıdır.";
  if (textEncoder.encode(value).length > 72) return "Şifre en fazla 72 bayt olabilir.";
  return "";
}

export function normalizeCompany(value) {
  return value.split(/\s+/).filter(Boolean).join(" ");
}

export function validateCompany(value) {
  const company = normalizeCompany(value);
  if (!company) return "Firma adınızı girin.";
  if (company.length < 2 || company.length > 255) return "Firma adı 2 ile 255 karakter arasında olmalıdır.";
  if (/[<>]/.test(company)) return "Firma adında izin verilmeyen karakterler var.";
  return "";
}

// --- Giriş sayfası ---

function setFieldError(input, message) {
  const errorEl = document.getElementById(`${input.id}-error`);
  input.setAttribute("aria-invalid", message ? "true" : "false");
  if (errorEl) {
    errorEl.textContent = message;
    errorEl.hidden = !message;
  }
}

function showFormAlert(el, message, tone = "error") {
  el.textContent = message;
  el.hidden = !message;
  el.dataset.tone = tone;
  el.className =
    tone === "error"
      ? "rounded-lg border border-coral-200 bg-coral-50 px-4 py-3 text-sm font-medium text-coral-800"
      : "rounded-lg border border-profit-200 bg-profit-50 px-4 py-3 text-sm font-medium text-profit-800";
}

function goToApp(returnHash) {
  location.replace(`${APP_PAGE}${returnHash || "#genel-bakis"}`);
}

export function initLoginPage() {
  const params = new URLSearchParams(location.search);
  const returnHash = safeReturnHash(params.get("donus"));
  if (isLoggedIn()) {
    goToApp(returnHash);
    return;
  }

  const alertEl = document.getElementById("form-alert");
  const reasonKey = params.get("neden");
  if (reasonKey) {
    const query = returnHash ? `?donus=${encodeURIComponent(returnHash)}` : "";
    history.replaceState(null, "", location.pathname + query);
  }

  const form = document.getElementById("auth-form");
  const tabs = [...document.querySelectorAll("[data-auth-tab]")];
  const registerOnly = [...document.querySelectorAll("[data-register-only]")];
  const submitBtn = document.getElementById("auth-submit");
  const titleEl = document.getElementById("auth-title");
  const subtitleEl = document.getElementById("auth-subtitle");
  const email = document.getElementById("email");
  const password = document.getElementById("password");
  const company = document.getElementById("company_name");
  const passwordHint = document.getElementById("password-hint");
  const togglePw = document.getElementById("toggle-password");

  let mode = params.get("mod") === "kayit" ? "register" : "login";

  function applyMode(next, { focus = false } = {}) {
    if (submitBtn.disabled) return;
    mode = next;
    const isRegister = mode === "register";
    for (const tab of tabs) {
      const active = tab.dataset.authTab === mode;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      tab.className = active
        ? "flex-1 rounded-md bg-white px-3 py-2 text-sm font-semibold text-navy-900 shadow-sm"
        : "flex-1 rounded-md px-3 py-2 text-sm font-semibold text-slate-600 hover:text-navy-900";
    }
    for (const el of registerOnly) el.hidden = !isRegister;
    company.required = isRegister;
    titleEl.textContent = isRegister ? "Ücretsiz hesap oluşturun" : "Hesabınıza giriş yapın";
    subtitleEl.textContent = isRegister
      ? "Her ay 5 ücretsiz pazar analizi hakkıyla hemen başlayın."
      : "Ürünlerinizin kârlılığını ve rakiplerinizi tek ekrandan takip edin.";
    submitBtn.textContent = isRegister ? "Hesap Oluştur" : "Giriş Yap";
    password.autocomplete = isRegister ? "new-password" : "current-password";
    passwordHint.hidden = !isRegister;
    for (const input of [email, password, company]) setFieldError(input, "");
    showFormAlert(alertEl, "");
    if (focus) (isRegister ? company : email).focus();
  }

  for (const tab of tabs) {
    tab.addEventListener("click", () => applyMode(tab.dataset.authTab, { focus: true }));
    tab.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      const next = mode === "login" ? "register" : "login";
      applyMode(next);
      tabs.find((t) => t.dataset.authTab === next)?.focus();
    });
  }

  togglePw.addEventListener("click", () => {
    const show = password.type === "password";
    password.type = show ? "text" : "password";
    togglePw.textContent = show ? "Gizle" : "Göster";
    togglePw.setAttribute("aria-pressed", String(show));
  });

  for (const input of [email, password, company]) {
    input.addEventListener("input", () => {
      if (input.getAttribute("aria-invalid") === "true") setFieldError(input, "");
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submitBtn.disabled) return;
    showFormAlert(alertEl, "");
    const isRegister = mode === "register";

    const errors = [
      [email, validateEmail(email.value)],
      [password, validatePassword(password.value, { forRegister: isRegister })],
      ...(isRegister ? [[company, validateCompany(company.value)]] : []),
    ];
    for (const [input, message] of errors) setFieldError(input, message);
    const firstInvalid = errors.find(([, message]) => message);
    if (firstInvalid) {
      firstInvalid[0].focus();
      return;
    }

    setBusy(submitBtn, true, isRegister ? "Hesap oluşturuluyor..." : "Giriş yapılıyor...");
    try {
      if (isRegister) {
        await register(normalizeEmail(email.value), password.value, normalizeCompany(company.value));
      } else {
        await login(normalizeEmail(email.value), password.value);
      }
      showFormAlert(alertEl, isRegister ? "Hesabınız oluşturuldu, panele yönlendiriliyorsunuz..." : "Giriş başarılı, panele yönlendiriliyorsunuz...", "success");
      goToApp(returnHash);
    } catch (error) {
      setBusy(submitBtn, false);
      const message = error instanceof ApiError ? error.message : "Beklenmeyen bir sorun oluştu. Lütfen tekrar deneyin.";
      showFormAlert(alertEl, message);
      if (error instanceof ApiError && error.status === 409) {
        setFieldError(email, "Bu e-posta zaten kayıtlı. Giriş Yap sekmesini deneyin.");
        email.focus();
      } else if (error instanceof ApiError && error.status === 401) {
        password.value = "";
        password.focus();
      }
    }
  });

  applyMode(mode);
  const reason = REASON_MESSAGES[reasonKey];
  if (reason) showFormAlert(alertEl, reason, reasonKey === "cikis" ? "success" : "error");
  (mode === "register" ? company : email).focus();
}

if (document.body?.dataset.page === "login") initLoginPage();
