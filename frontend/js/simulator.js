// Canlı Kâr Simülatörü: fiyat kutusu ve kaydırıcı, sunucudaki kâr motoruna gecikmeli istek, sonuç kartı.
// Tüm kâr, KDV, komisyon ve sınır fiyat hesapları sunucudan gelir; burada yalnızca gösterilir.

import { api } from "./api.js";
import { el, formatMoney, formatPercent, parseDecimalInput, toInputNumber } from "./ui.js";

const DEBOUNCE_MS = 160;
// Kaydırıcı sürüklenirken en geç bu aralıkla bir sonuç gösterilir.
const MAX_WAIT_MS = 400;
const REQUEST_TIMEOUT_MS = 15_000;

const ZONE_COLORS = { loss: "#bb2d1b", critical: "#fb7a68", healthy: "#10b981", empty: "#e2e8f0" };

const state = {
  timer: 0,
  pendingSince: 0,
  controller: null,
  seq: 0,
  last: null,
  lastKey: "",
  lastStatus: null,
  pendingRescale: true,
  sliding: false,
  onPriceInput: () => {},
};

const $ = (id) => document.getElementById(id);

// --- Kaydırıcı ölçeği ---

function niceCeil(value) {
  if (!(value > 10)) return 10;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const unit = magnitude / 2;
  return Math.ceil(value / unit) * unit;
}

function stepFor(max) {
  if (max <= 200) return 0.5;
  if (max <= 5000) return 1;
  if (max <= 50_000) return 10;
  return 100;
}

function currentPrice() {
  const parsed = parseDecimalInput($("f-price").value);
  return "number" in parsed ? parsed.number : null;
}

function rescale(anchors) {
  const slider = $("sim-slider");
  const top = Math.max(10, ...anchors.filter((value) => Number.isFinite(value) && value > 0));
  const max = niceCeil(top * 1.5);
  const step = stepFor(max);
  slider.min = String(step);
  slider.max = String(max);
  slider.step = String(step);
  $("sim-range-min").textContent = formatMoney(step);
  $("sim-range-max").textContent = formatMoney(max);
  syncSliderFromInput();
  paintZones();
}

function syncSliderFromInput() {
  const slider = $("sim-slider");
  const price = currentPrice();
  if (price !== null && price > Number(slider.max)) {
    rescale([price]);
    return;
  }
  slider.value = String(price ?? slider.min);
  slider.setAttribute("aria-valuetext", price === null ? "Satış fiyatı girilmedi" : formatMoney(price));
}

function numberOrNull(value) {
  if (value === null || value === undefined) return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function paintZones() {
  const slider = $("sim-slider");
  const legend = $("sim-zones");
  const result = state.last;
  if (!result) {
    slider.style.background = ZONE_COLORS.empty;
    legend.replaceChildren();
    return;
  }
  const min = Number(slider.min);
  const max = Number(slider.max);
  const pct = (value) => Math.min(100, Math.max(0, ((value - min) / (max - min)) * 100));
  const floor = numberOrNull(result.breakeven_price);
  const critical = numberOrNull(result.critical_margin_price);
  // Sınır yoksa ya her fiyat o bölgededir ya da hiçbir fiyat; mevcut durum hangisi olduğunu söyler.
  const floorPct = floor !== null ? pct(floor) : result.profit_status === "LOSS" ? 100 : 0;
  const criticalPct = critical !== null ? Math.max(floorPct, pct(critical)) : result.profit_status === "HEALTHY" ? floorPct : 100;
  slider.style.background = `linear-gradient(to right, ${ZONE_COLORS.loss} 0%, ${ZONE_COLORS.loss} ${floorPct}%, ${ZONE_COLORS.critical} ${floorPct}%, ${ZONE_COLORS.critical} ${criticalPct}%, ${ZONE_COLORS.healthy} ${criticalPct}%, ${ZONE_COLORS.healthy} 100%)`;

  const zone = (dotClass, text) =>
    el("span", { class: "inline-flex items-center gap-1.5" }, [
      el("span", { class: `h-2 w-2 rounded-full ${dotClass}`, attrs: { "aria-hidden": "true" } }),
      text,
    ]);
  const items = [];
  if (floor !== null && floor > 0) items.push(zone("bg-coral-700", `Zarar: ${formatMoney(floor)} altı`));
  if (critical !== null) {
    items.push(zone("bg-coral-400", `Tehlike bölgesi: ${formatMoney(critical)} altı`));
    items.push(zone("bg-profit-500", `Kârlı: ${formatMoney(critical)} ve üzeri`));
  }
  legend.replaceChildren(...items);
}

// --- Durum göstergesi ---

function setStatus(kind) {
  const box = $("sim-status");
  if (kind === "loading") {
    box.replaceChildren(el("span", { class: "spinner h-3 w-3" }), "Hesaplanıyor");
  } else if (kind === "done") {
    box.replaceChildren(el("span", { class: "text-profit-600", text: "●" }), "Güncel");
  } else if (kind === "error") {
    box.replaceChildren(el("span", { class: "text-coral-600", text: "●" }), "Hesaplanamadı");
  } else {
    box.replaceChildren();
  }
}

function announce(result) {
  if (result.profit_status === state.lastStatus) return;
  state.lastStatus = result.profit_status;
  const text =
    result.profit_status === "HEALTHY"
      ? `Kârlı satış. Net kâr marjı ${formatPercent(result.net_margin_percent)}.`
      : `Kritik marj uyarısı. Net kâr marjı ${formatPercent(result.net_margin_percent)}.`;
  $("sim-announce").textContent = text;
}

// --- Sonuç kartı ---

function marginBadge(result) {
  const healthy = result.profit_status === "HEALTHY";
  return el(
    "div",
    {
      class: healthy
        ? "flex items-center gap-2 rounded-xl bg-profit-600 px-4 py-3 text-base font-bold text-white shadow-sm"
        : "flex items-center gap-2 rounded-xl bg-coral-600 px-4 py-3 text-base font-bold text-white shadow-sm ring-4 ring-coral-100",
      attrs: { "data-margin-badge": healthy ? "healthy" : "critical" },
    },
    [
      el("span", { text: healthy ? "✅" : "⚠️", attrs: { "aria-hidden": "true" } }),
      healthy ? "Kârlı Satış" : "Kritik Marj Uyarısı (Tehlike Bölgesi)",
    ],
  );
}

function headline(result) {
  const loss = result.profit_status === "LOSS";
  const profitTone = Number(result.net_profit) < 0 ? "text-coral-700" : result.profit_status === "HEALTHY" ? "text-profit-700" : "text-coral-600";
  return el("div", { class: "mt-4 grid grid-cols-2 gap-3" }, [
    el("div", { class: "rounded-xl bg-slate-50 p-3.5" }, [
      el("p", { class: "text-xs font-medium text-slate-500", text: "Satış başına net kâr" }),
      el("p", { class: `mt-1 text-2xl font-bold tracking-tight tabular-nums ${profitTone}`, text: formatMoney(result.net_profit) }),
    ]),
    el("div", { class: "rounded-xl bg-slate-50 p-3.5" }, [
      el("p", { class: "text-xs font-medium text-slate-500", text: "Net kâr marjı" }),
      el("p", { class: `mt-1 text-2xl font-bold tracking-tight tabular-nums ${profitTone}`, text: formatPercent(result.net_margin_percent) }),
    ]),
    loss
      ? el("p", { class: "col-span-2 rounded-lg bg-coral-50 px-3 py-2 text-sm font-semibold text-coral-800" }, [
          el("span", { text: "⛔ ", attrs: { "aria-hidden": "true" } }),
          "Bu fiyatla her satışta zarar ediyorsunuz.",
        ])
      : null,
  ]);
}

function line(label, value, { hint = "", sign = "−", strong = false, tone = "text-slate-900" } = {}) {
  return el("div", { class: `flex items-start justify-between gap-3 py-2 ${strong ? "border-t border-slate-200 pt-3" : ""}` }, [
    el("dt", { class: strong ? "font-semibold text-slate-900" : "text-slate-600" }, [
      label,
      hint ? el("span", { class: "block text-xs text-slate-400", text: hint }) : null,
    ]),
    el("dd", { class: `whitespace-nowrap text-right tabular-nums ${strong ? "font-bold" : "font-medium"} ${tone}` }, [
      sign ? el("span", { class: "mr-1 text-slate-400", text: sign, attrs: { "aria-hidden": "true" } }) : null,
      formatMoney(value),
    ]),
  ]);
}

function breakdown(result) {
  const vatNegative = Number(result.net_vat) < 0;
  return el("dl", { class: "mt-5 divide-y divide-slate-100 text-sm" }, [
    line("Satış fiyatı", result.sale_price, { sign: "" }),
    ...(Number(result.campaign_discount_percent) > 0
      ? [
          line(
            `Kampanya indirimi (%${Number(result.campaign_discount_percent).toLocaleString("tr-TR", { maximumFractionDigits: 2 })})`,
            Number(result.sale_price) - Number(result.paid_price),
            { hint: `Müşteri ${formatMoney(result.paid_price)} öder` },
          ),
        ]
      : []),
    line("Alış maliyeti", result.purchase_cost),
    line("Pazaryeri komisyonu", result.commission_total, {
      hint: `${formatMoney(result.commission_amount)} + ${formatMoney(result.commission_vat)} fatura KDV'si`,
    }),
    vatNegative
      ? line("Devreden KDV (alacağınız)", Math.abs(Number(result.net_vat)), { sign: "+", hint: "İndirilecek KDV satış KDV'sini aşıyor" })
      : line("Ödenecek KDV", result.net_vat, {
          hint: `Satış KDV'si ${formatMoney(result.sales_vat)} − indirilecek ${formatMoney(result.input_vat)}`,
        }),
    line("Kargo gideri", result.shipping_cost),
    line("Paketleme gideri", result.packaging_cost),
    ...(Number(result.ad_cost) > 0 ? [line("Reklam gideri", result.ad_cost)] : []),
    ...(Number(result.return_cost) > 0
      ? [line("Beklenen iade gideri", result.return_cost, { hint: "İade oranına göre adet başına" })]
      : []),
    line("Net kâr", result.net_profit, {
      sign: "=",
      strong: true,
      tone: Number(result.net_profit) < 0 ? "text-coral-700" : "text-profit-700",
    }),
  ]);
}

function priceTarget({ label, hint, value, note, tone, current }) {
  const price = numberOrNull(value);
  const children = [
    el("div", { class: "min-w-0" }, [
      el("p", { class: "text-sm font-medium text-slate-700", text: label }),
      el("p", { class: "text-xs text-slate-500", text: price === null ? note || "Hesaplanamadı." : hint }),
    ]),
  ];
  if (price !== null) {
    const isCurrent = current !== null && Math.abs(price - current) < 0.005;
    const apply = el("button", {
      class: "rounded-md px-2 py-1 text-xs font-semibold text-navy-700 ring-1 ring-inset ring-navy-200 hover:bg-navy-50 disabled:opacity-50",
      text: isCurrent ? "Uygulandı" : "Uygula",
      attrs: { type: "button", "aria-label": `${label} olan ${formatMoney(price)} fiyatını uygula` },
    });
    apply.disabled = isCurrent;
    apply.addEventListener("click", () => applyPrice(price));
    children.push(
      el("div", { class: "flex shrink-0 items-center gap-2" }, [
        el("span", { class: `text-sm font-bold tabular-nums ${tone}`, text: formatMoney(price) }),
        apply,
      ]),
    );
  }
  return el("li", { class: "flex items-center justify-between gap-3 py-2.5" }, children);
}

function targets(result) {
  const current = numberOrNull(result.sale_price);
  const floor = numberOrNull(result.breakeven_price);
  return el("div", { class: "mt-5" }, [
    el("div", { class: "rounded-xl border-2 border-navy-800 bg-navy-50 p-4" }, [
      el("p", { class: "text-xs font-semibold uppercase tracking-wide text-navy-700", text: "Zarar Etmeme Taban Fiyatı" }),
      el("p", { class: "mt-1 text-2xl font-bold tabular-nums text-navy-950", text: floor === null ? "—" : formatMoney(floor) }),
      el("p", {
        class: "mt-1 text-xs text-navy-700",
        text: result.breakeven_note || "Bu fiyatın altındaki her satış zarar yazar.",
      }),
    ]),
    el("ul", { class: "mt-3 divide-y divide-slate-100" }, [
      priceTarget({
        label: "Kritik marj sınırı (%10)",
        hint: "Altında tehlike bölgesi başlar",
        value: result.critical_margin_price,
        note: result.critical_margin_note,
        tone: "text-coral-700",
        current,
      }),
      priceTarget({
        label: "Önerilen fiyat (%15 kâr)",
        hint: "Güvenli kâr için alt hedef",
        value: result.recommended_price_15,
        note: result.recommended_price_15_note,
        tone: "text-profit-700",
        current,
      }),
      priceTarget({
        label: "Önerilen fiyat (%25 kâr)",
        hint: "Rahat kâr hedefi",
        value: result.recommended_price_25,
        note: result.recommended_price_25_note,
        tone: "text-profit-700",
        current,
      }),
    ]),
  ]);
}

function render(result, problem = "") {
  const box = $("sim-result");
  const content = el("div", { class: problem ? "stale" : "" }, [marginBadge(result), headline(result), breakdown(result), targets(result)]);
  box.replaceChildren(...[problemBanner(problem), content].filter(Boolean));
  if (!problem) announce(result);
}

function problemBanner(message) {
  if (!message) return null;
  return el("p", { class: "mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm font-medium text-amber-800", attrs: { role: "status" }, text: message });
}

function renderPlaceholder(message) {
  $("sim-result").replaceChildren(
    el("div", { class: "rounded-xl border border-dashed border-slate-300 px-4 py-8 text-center" }, [
      el("p", { class: "text-2xl", text: "🧮", attrs: { "aria-hidden": "true" } }),
      el("p", { class: "mt-2 text-sm text-slate-600", text: message || "Alış maliyeti, komisyon ve satış fiyatını girin; net kârınız burada anında hesaplanır." }),
    ]),
  );
}

// --- İstek yönetimi ---

function cancelPending() {
  clearTimeout(state.timer);
  state.timer = 0;
  state.pendingSince = 0;
  state.controller?.abort();
  state.controller = null;
  state.seq += 1;
}

async function run(payload, key) {
  state.timer = 0;
  state.pendingSince = 0;
  state.controller?.abort();
  const controller = new AbortController();
  state.controller = controller;
  const seq = ++state.seq;
  try {
    const result = await api.post("/api/finance/simulate", payload, { signal: controller.signal, timeoutMs: REQUEST_TIMEOUT_MS });
    if (seq !== state.seq) return;
    state.last = result;
    state.lastKey = key;
    if (state.pendingRescale && !state.sliding) {
      state.pendingRescale = false;
      rescale([numberOrNull(result.sale_price), numberOrNull(result.critical_margin_price), numberOrNull(result.recommended_price_25)]);
    } else {
      paintZones();
    }
    render(result);
    setStatus("done");
  } catch (error) {
    if (seq !== state.seq || error.handled) return;
    setStatus("error");
    if (state.last) render(state.last, `Son hesap gösteriliyor. ${error.message}`);
    else renderPlaceholder(error.message);
  } finally {
    if (state.controller === controller) state.controller = null;
  }
}

/**
 * Form değerleriyle yeni hesap ister. Geçersiz giriş varsa payload null, problem açıklama olur.
 * @param {Record<string, string>|null} payload
 * @param {{problem?: string, rescale?: boolean}} [options]
 */
export function requestSimulation(payload, { problem = "", rescale: wantRescale = false } = {}) {
  if (wantRescale) state.pendingRescale = true;
  if (!payload) {
    cancelPending();
    setStatus("idle");
    if (state.last) render(state.last, problem);
    else renderPlaceholder(problem);
    return;
  }
  const key = JSON.stringify(payload);
  if (key === state.lastKey && state.last && !state.controller) {
    clearTimeout(state.timer);
    state.timer = 0;
    state.pendingSince = 0;
    render(state.last);
    setStatus("done");
    return;
  }
  setStatus("loading");
  const now = Date.now();
  if (!state.pendingSince) state.pendingSince = now;
  clearTimeout(state.timer);
  const wait = now - state.pendingSince >= MAX_WAIT_MS ? 0 : DEBOUNCE_MS;
  state.timer = setTimeout(() => run(payload, key), wait);
}

/** Yeni ürün açıldığında önceki ürünün sonucunu temizler. */
export function resetSimulator() {
  cancelPending();
  state.last = null;
  state.lastKey = "";
  state.lastStatus = null;
  state.pendingRescale = true;
  setStatus("idle");
  rescale([currentPrice()]);
  renderPlaceholder();
}

function applyPrice(price) {
  const input = $("f-price");
  input.value = toInputNumber(price);
  syncSliderFromInput();
  state.onPriceInput();
  input.focus({ preventScroll: true });
}

/** @param {{onPriceInput: () => void}} handlers  Fiyat kaydırıcı veya hazır fiyatla değişince çağrılır. */
export function initSimulator({ onPriceInput }) {
  state.onPriceInput = onPriceInput;
  const slider = $("sim-slider");
  const input = $("f-price");

  $("simulator").append(el("p", { class: "sr-only", attrs: { id: "sim-announce", "aria-live": "polite", "aria-atomic": "true" } }));

  slider.addEventListener("input", () => {
    state.sliding = true;
    const value = Number(slider.value);
    input.value = toInputNumber(value);
    slider.setAttribute("aria-valuetext", formatMoney(value));
    state.onPriceInput();
  });
  slider.addEventListener("change", () => {
    state.sliding = false;
  });
  input.addEventListener("input", () => syncSliderFromInput());
  input.addEventListener("change", () => {
    const last = state.last;
    rescale([currentPrice(), numberOrNull(last?.critical_margin_price), numberOrNull(last?.recommended_price_25)]);
  });
  input.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    event.preventDefault();
    const step = Number(slider.step) || 1;
    const price = currentPrice() ?? 0;
    const next = Math.max(step, Math.round((price + (event.key === "ArrowUp" ? step : -step)) / step) * step);
    input.value = toInputNumber(next);
    syncSliderFromInput();
    state.onPriceInput();
  });
  renderPlaceholder();
}
