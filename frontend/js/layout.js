// Panel iskeleti: oturum koruması, sekme yönlendirme, mobil menü, hak göstergesi ve paket penceresi.

import {
  QUOTA_CHANGED_EVENT,
  QUOTA_EXCEEDED_EVENT,
  SESSION_STORAGE_KEYS,
  api,
  cacheUser,
  getCachedUser,
} from "./api.js";
import { logout, requireSession } from "./auth.js";
import { el, initials, toast } from "./ui.js";

export const ROUTES = Object.freeze([
  { id: "genel-bakis", title: "Genel Bakış" },
  { id: "urunler", title: "Ürünlerim & Kâr Simülatörü" },
  { id: "rakip-analizi", title: "Rakip & Yorum Analizi" },
  { id: "gecmis-raporlar", title: "Geçmiş Raporlar" },
]);
const DEFAULT_ROUTE = ROUTES[0].id;
const ACCOUNT_REFRESH_MS = 60_000;
const desktopQuery = window.matchMedia("(min-width: 1024px)");

const views = new Map();
const visited = new Set();
let booted = false;
let currentRoute = null;
let currentUser = null;
let currentQuota = null;
let lastAccountFetch = 0;
let accountRequest = null;

const sessionOk = document.body.dataset.page === "app" && requireSession();

// --- Görünüm kaydı ---

/**
 * Sekme ekranları kendini buraya kaydeder.
 * @param {string} id
 * @param {{onShow?: (ctx: {firstVisit: boolean}) => void}} handlers
 */
export function registerView(id, handlers) {
  views.set(id, handlers);
  if (booted && currentRoute === id) runView(id);
}

function runView(id) {
  const firstVisit = !visited.has(id);
  visited.add(id);
  try {
    views.get(id)?.onShow?.({ firstVisit });
  } catch (error) {
    console.error(error);
    toast("Ekran yüklenirken bir sorun oluştu. Sayfayı yenileyip tekrar deneyin.", "error");
  }
}

export function navigate(id) {
  location.hash = `#${id}`;
}

export function getCurrentUser() {
  return currentUser;
}

export function getQuota() {
  return currentQuota;
}

// --- Yönlendirme ---

function routeFromHash() {
  const id = decodeURIComponent(location.hash.slice(1));
  return ROUTES.some((route) => route.id === id) ? id : DEFAULT_ROUTE;
}

function showRoute({ moveFocus = false } = {}) {
  const id = routeFromHash();
  if (location.hash !== `#${id}`) history.replaceState(null, "", `#${id}`);
  const route = ROUTES.find((item) => item.id === id);

  for (const section of document.querySelectorAll("[data-view]")) {
    section.hidden = section.dataset.view !== id;
  }
  for (const link of document.querySelectorAll("[data-nav]")) {
    if (link.dataset.nav === id) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const title = document.getElementById("page-title");
  title.textContent = route.title;
  document.title = `${route.title} · FiyatRadar AI`;
  closeSidebar();
  window.scrollTo({ top: 0 });
  if (moveFocus) title.focus({ preventScroll: true });

  currentRoute = id;
  runView(id);
}

// --- Mobil menü ---

const sidebar = () => document.getElementById("sidebar");
const overlay = () => document.getElementById("sidebar-overlay");
const menuToggle = () => document.getElementById("menu-toggle");

function isSidebarOpen() {
  return sidebar().dataset.open === "true";
}

function syncSidebarAccessibility() {
  const open = isSidebarOpen();
  // Kapalı mobil menüdeki bağlantılar klavyeyle odaklanmasın.
  sidebar().inert = !desktopQuery.matches && !open;
  menuToggle().setAttribute("aria-expanded", String(open));
}

function openSidebar() {
  const nav = sidebar();
  nav.dataset.open = "true";
  nav.classList.remove("-translate-x-full");
  overlay().hidden = false;
  document.body.classList.add("overflow-hidden");
  syncSidebarAccessibility();
  (nav.querySelector('[aria-current="page"]') ?? nav.querySelector("[data-nav]"))?.focus();
}

function closeSidebar({ restoreFocus = false } = {}) {
  const nav = sidebar();
  const wasOpen = isSidebarOpen();
  nav.dataset.open = "false";
  nav.classList.add("-translate-x-full");
  overlay().hidden = true;
  document.body.classList.remove("overflow-hidden");
  syncSidebarAccessibility();
  if (wasOpen && restoreFocus) menuToggle().focus();
}

// --- Hesap ve hak göstergesi ---

function nextQuotaResetLabel() {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Istanbul", year: "numeric", month: "numeric" })
    .formatToParts(new Date());
  const year = Number(parts.find((p) => p.type === "year")?.value);
  const month = Number(parts.find((p) => p.type === "month")?.value);
  const next = new Date(Date.UTC(month === 12 ? year + 1 : year, month % 12, 1, 12));
  return new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "long", timeZone: "UTC" }).format(next);
}

function quotaTone(quota) {
  if (!quota || quota.limit === null) return "profit";
  if (quota.remaining <= 0) return "danger";
  if (quota.remaining === 1) return "warning";
  return "profit";
}

const TONE_CLASSES = {
  profit: { text: "text-profit-700", bar: "bg-profit-500", ring: "ring-profit-200 bg-profit-50" },
  warning: { text: "text-amber-700", bar: "bg-amber-500", ring: "ring-amber-200 bg-amber-50" },
  danger: { text: "text-coral-700", bar: "bg-coral-500", ring: "ring-coral-200 bg-coral-50" },
};

function renderQuota(quota) {
  currentQuota = quota ?? null;
  const button = document.getElementById("quota-indicator");
  const planCard = document.getElementById("plan-card");
  if (!quota) {
    button.replaceChildren(el("span", { class: "skeleton h-4 w-28" }));
    planCard.replaceChildren(el("span", { class: "skeleton block h-4 w-32 bg-navy-700" }));
    return;
  }

  const tone = TONE_CLASSES[quotaTone(quota)];
  button.className = `flex shrink-0 items-center gap-3 rounded-lg px-2.5 py-1.5 text-left ring-1 ring-inset transition hover:brightness-95 sm:px-3 ${tone.ring}`;

  if (quota.limit === null) {
    button.setAttribute("aria-label", "Pro paket: sınırsız analiz hakkı");
    button.replaceChildren(
      el("span", { class: "flex flex-col leading-tight" }, [
        el("span", { class: "hidden text-[11px] font-semibold uppercase tracking-wide text-slate-500 sm:block", text: "Kalan Analiz Hakkı" }),
        el("span", { class: `whitespace-nowrap text-sm font-bold ${tone.text}`, text: "Sınırsız · Pro" }),
      ]),
    );
    planCard.replaceChildren(
      el("p", { class: "text-sm font-semibold text-white", text: "Pro Paket" }),
      el("p", { class: "mt-1 text-xs text-navy-200", text: `Bu ay ${quota.used} analiz yaptınız. Sınırsız analiz hakkınız var.` }),
    );
    return;
  }

  const segments = el("span", { class: "hidden gap-1 sm:flex", attrs: { "aria-hidden": "true" } });
  for (let i = 0; i < quota.limit; i += 1) {
    segments.append(el("span", { class: `h-1.5 w-3 rounded-full ${i < quota.remaining ? tone.bar : "bg-slate-300"}` }));
  }
  button.setAttribute("aria-label", `Kalan analiz hakkı: ${quota.limit} hakkın ${quota.remaining} tanesi kaldı`);
  button.replaceChildren(
    el("span", { class: "flex flex-col gap-1 leading-tight" }, [
      el("span", { class: "hidden text-[11px] font-semibold uppercase tracking-wide text-slate-500 sm:block", text: "Kalan Analiz Hakkı" }),
      el("span", { class: "flex items-center gap-2" }, [
        el("span", { class: `whitespace-nowrap text-sm font-bold ${tone.text}` }, [
          `${quota.remaining} / ${quota.limit}`,
          el("span", { class: "font-semibold sm:hidden", text: " hak" }),
        ]),
        segments,
      ]),
    ]),
  );

  const usedPct = Math.min(100, Math.round((quota.used / quota.limit) * 100));
  const bar = el("span", { class: `block h-full rounded-full ${tone.bar}` });
  bar.style.width = `${usedPct}%`;
  planCard.replaceChildren(
    el("div", { class: "flex items-center justify-between" }, [
      el("p", { class: "text-sm font-semibold text-white", text: "Ücretsiz Paket" }),
      el("span", { class: "text-xs font-semibold text-navy-200", text: `${quota.used}/${quota.limit} kullanıldı` }),
    ]),
    el("span", { class: "mt-2 block h-1.5 overflow-hidden rounded-full bg-navy-700" }, [bar]),
    el("p", { class: "mt-2 text-xs text-navy-200", text: `Hakkınız ${nextQuotaResetLabel()} tarihinde yenilenir.` }),
  );
}

function renderUser(user) {
  currentUser = user ?? null;
  const company = user?.company_name ?? "";
  document.getElementById("user-avatar").textContent = initials(company);
  document.getElementById("user-company").textContent = company || "Hesabım";
  document.getElementById("user-email").textContent = user?.email ?? "";
  const greeting = document.getElementById("overview-greeting");
  if (greeting) greeting.textContent = company ? `Hoş geldiniz, ${company}` : "Hoş geldiniz";
  if (user?.quota) renderQuota(user.quota);
}

/** Hesap ve hak bilgisini sunucudan tazeler. Aynı anda tek istek atılır. */
export function refreshAccount() {
  if (accountRequest) return accountRequest;
  accountRequest = api
    .get("/api/auth/me")
    .then((user) => {
      lastAccountFetch = Date.now();
      cacheUser(user);
      renderUser(user);
      return user;
    })
    .catch((error) => {
      if (!error.handled) toast(`Hesap bilgileri alınamadı: ${error.message}`, "error");
      return null;
    })
    .finally(() => {
      accountRequest = null;
    });
  return accountRequest;
}

// --- Paket penceresi ---

function openPlanDialog({ exceeded = false, message = "" } = {}) {
  const dialog = document.getElementById("plan-dialog");
  const quota = currentQuota;
  const isPro = quota?.limit === null;
  const title = document.getElementById("plan-dialog-title");
  const body = document.getElementById("plan-dialog-message");
  const icon = document.getElementById("plan-dialog-icon");
  const benefits = document.getElementById("plan-dialog-benefits");

  icon.textContent = exceeded ? "!" : "₺";
  icon.className = exceeded
    ? "grid h-12 w-12 place-items-center rounded-full bg-coral-100 text-xl font-black text-coral-700"
    : "grid h-12 w-12 place-items-center rounded-full bg-profit-100 text-xl font-black text-profit-700";

  if (exceeded) {
    title.textContent = "Bu ayki analiz hakkınız doldu";
    body.textContent = `${message || "Ücretsiz paketteki aylık analiz hakkınızı kullandınız."} Hakkınız ${nextQuotaResetLabel()} tarihinde yenilenir.`;
  } else if (isPro) {
    title.textContent = "Pro Paket";
    body.textContent = "Sınırsız pazar analizi hakkınız var. Daha önce analiz ettiğiniz ve değişmeyen ürünler için hakkınızdan düşülmez.";
  } else {
    title.textContent = "Ücretsiz Paket";
    body.textContent = quota
      ? `Bu ay ${quota.limit} analiz hakkınızın ${quota.remaining} tanesi kaldı. Hakkınız ${nextQuotaResetLabel()} tarihinde yenilenir. Bilgileri değişmeyen bir ürünü yeniden analiz etmek hakkınızdan düşmez.`
      : "Analiz hakkı bilgileriniz yükleniyor.";
  }
  benefits.hidden = isPro;
  if (!dialog.open) dialog.showModal();
}

// --- Başlatma ---

function wireEvents() {
  window.addEventListener("hashchange", () => showRoute({ moveFocus: true }));
  menuToggle().addEventListener("click", () => (isSidebarOpen() ? closeSidebar({ restoreFocus: true }) : openSidebar()));
  overlay().addEventListener("click", () => closeSidebar({ restoreFocus: true }));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && isSidebarOpen()) closeSidebar({ restoreFocus: true });
  });
  desktopQuery.addEventListener("change", () => closeSidebar());

  document.getElementById("logout-button").addEventListener("click", logout);
  document.getElementById("quota-indicator").addEventListener("click", () => openPlanDialog());
  document.getElementById("plan-card-button").addEventListener("click", () => openPlanDialog());

  const dialog = document.getElementById("plan-dialog");
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });

  window.addEventListener(QUOTA_EXCEEDED_EVENT, (event) => {
    if (currentQuota && currentQuota.limit !== null) {
      renderQuota({ ...currentQuota, used: currentQuota.limit, remaining: 0 });
    }
    openPlanDialog({ exceeded: true, message: event.detail?.message });
    refreshAccount();
  });
  window.addEventListener(QUOTA_CHANGED_EVENT, (event) => renderQuota(event.detail));

  // Başka sekmede çıkış veya farklı hesapla giriş yapıldıysa bu sekme de uyum sağlar.
  window.addEventListener("storage", (event) => {
    if (event.key !== SESSION_STORAGE_KEYS.token && event.key !== null) return;
    if (!event.newValue) location.replace("/login.html?neden=cikis");
    else if (event.oldValue && event.newValue !== event.oldValue) location.reload();
  });

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && Date.now() - lastAccountFetch > ACCOUNT_REFRESH_MS) {
      refreshAccount();
    }
  });
}

function boot() {
  wireEvents();
  renderUser(getCachedUser());
  if (!currentQuota) renderQuota(null);
  booted = true;
  syncSidebarAccessibility();
  showRoute();
  document.getElementById("app").classList.remove("invisible");
  refreshAccount();
}

if (sessionOk) {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, { once: true });
  else queueMicrotask(boot);
}
