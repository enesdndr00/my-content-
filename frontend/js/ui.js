// Ortak arayüz yardımcıları. Kullanıcı verisi DOM'a yalnızca textContent ile yazılır.

const moneyFmt = new Intl.NumberFormat("tr-TR", { style: "currency", currency: "TRY", minimumFractionDigits: 2 });
const numberFmt = new Intl.NumberFormat("tr-TR", { maximumFractionDigits: 1 });
const dateFmt = new Intl.DateTimeFormat("tr-TR", {
  day: "numeric",
  month: "long",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  timeZone: "Europe/Istanbul",
});

/**
 * @param {string} tag
 * @param {{class?: string, text?: string|number, attrs?: Record<string, string>}} [props]
 * @param {(Node|string|null|undefined|false)[]} [children]
 */
export function el(tag, props = {}, children = []) {
  const node = document.createElement(tag);
  if (props.class) node.className = props.class;
  if (props.text !== undefined && props.text !== null) node.textContent = String(props.text);
  for (const [key, value] of Object.entries(props.attrs ?? {})) node.setAttribute(key, value);
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child);
  }
  return node;
}

function toNumber(value) {
  if (value === null || value === undefined || value === "") return null;
  const number = typeof value === "number" ? value : Number(value);
  return Number.isFinite(number) ? number : null;
}

export function formatMoney(value) {
  const number = toNumber(value);
  return number === null ? "—" : moneyFmt.format(number);
}

export function formatPercent(value) {
  const number = toNumber(value);
  if (number === null) return "—";
  const text = numberFmt.format(Math.abs(number));
  return number < 0 && text !== "0" ? `-%${text}` : `%${text}`;
}

export function formatNumber(value) {
  const number = toNumber(value);
  return number === null ? "—" : numberFmt.format(number);
}

/** Sunucu saat dilimsiz UTC dönebilir; bu durumda UTC kabul edilir. */
export function parseServerDate(value) {
  if (!value) return null;
  const text = String(value);
  const hasZone = /[zZ]$|[+-]\d{2}:?\d{2}$/.test(text);
  const date = new Date(hasZone ? text : `${text}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDate(value) {
  const date = parseServerDate(value);
  return date ? dateFmt.format(date) : "—";
}

const STATUS_BADGES = {
  HEALTHY: { cls: "badge-profit", icon: "✅", fallback: "Kârlı" },
  CRITICAL_MARGIN: { cls: "badge-danger", icon: "⚠️", fallback: "Kritik Marj Uyarısı" },
  LOSS: { cls: "badge-danger", icon: "⛔", fallback: "Zarar Ediyor" },
};

export function statusBadge(status, label) {
  const conf = STATUS_BADGES[status];
  if (!conf) return el("span", { class: "badge-neutral", text: label || "Fiyat girilmedi" });
  return el("span", { class: conf.cls }, [
    el("span", { text: conf.icon, attrs: { "aria-hidden": "true" } }),
    label || conf.fallback,
  ]);
}

// --- Bildirimler ---

const TOAST_TONES = {
  success: "border-profit-200 bg-white text-profit-800 [&>span:first-child]:bg-profit-600",
  error: "border-coral-200 bg-white text-coral-800 [&>span:first-child]:bg-coral-600",
  info: "border-navy-200 bg-white text-navy-800 [&>span:first-child]:bg-navy-600",
};

export function toast(message, tone = "info", { timeoutMs = 5000 } = {}) {
  const region = document.getElementById("toast-region");
  if (!region || !message) return;
  const item = el(
    "div",
    {
      class: `pointer-events-auto flex w-full max-w-sm animate-toast-in items-start gap-3 rounded-lg border px-4 py-3 text-sm font-medium shadow-lg ${TOAST_TONES[tone] ?? TOAST_TONES.info}`,
      attrs: { role: tone === "error" ? "alert" : "status" },
    },
    [
      el("span", { class: "mt-1.5 h-2 w-2 shrink-0 rounded-full", attrs: { "aria-hidden": "true" } }),
      el("span", { class: "flex-1", text: message }),
    ],
  );
  const close = el("button", {
    class: "-mr-1 rounded px-1 text-slate-400 hover:text-slate-700",
    text: "×",
    attrs: { type: "button", "aria-label": "Bildirimi kapat" },
  });
  close.addEventListener("click", () => item.remove());
  item.append(close);
  region.append(item);
  while (region.children.length > 4) region.firstElementChild?.remove();
  setTimeout(() => item.remove(), timeoutMs);
}

// --- Düğme yükleme durumu ---

// Düğmenin simge gibi alt öğeleri meşgul durumdan sonra aynen geri konur.
const busyLabels = new WeakMap();

export function setBusy(button, busy, busyText = "Lütfen bekleyin...") {
  if (!button) return;
  if (busy) {
    if (button.dataset.busy === "1") return;
    button.dataset.busy = "1";
    busyLabels.set(button, [...button.childNodes]);
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
    button.replaceChildren(
      el("span", { class: "spinner", attrs: { "aria-hidden": "true" } }),
      document.createTextNode(busyText),
    );
  } else {
    if (button.dataset.busy !== "1") return;
    delete button.dataset.busy;
    button.disabled = false;
    button.removeAttribute("aria-busy");
    button.replaceChildren(...(busyLabels.get(button) ?? []));
    busyLabels.delete(button);
  }
}

// --- Sayı girişi ---

const THOUSANDS_ONLY = /^\d{1,3}(\.\d{3})+$/;

/**
 * Kullanıcının yazdığı tutarı ("1.299,90", "349.9", "18") sunucuya gidecek "1299.90" biçimine çevirir.
 * Hesap yapmaz; yalnızca metni doğrular.
 * @returns {{empty: true} | {error: string} | {value: string, number: number}}
 */
export function parseDecimalInput(raw, { maxDecimals = 2 } = {}) {
  let text = String(raw ?? "").replace(/\s|₺|TL/gi, "");
  if (!text) return { empty: true };
  if (text.startsWith("-")) return { error: "negatif olamaz." };
  if (text.includes(",")) text = text.replace(/\./g, "").replace(",", ".");
  else if (THOUSANDS_ONLY.test(text)) text = text.replace(/\./g, "");
  if (!/^\d+(\.\d+)?$/.test(text)) return { error: "geçerli bir sayı olmalıdır." };
  const decimals = text.split(".")[1] ?? "";
  if (decimals.length > maxDecimals) return { error: `en fazla ${maxDecimals} ondalık basamak olabilir.` };
  return { value: text, number: Number(text) };
}

/** Sunucudan gelen "349.90" değerini giriş kutusu için "349,90" yapar. */
export function toInputNumber(value, { trimZeros = false } = {}) {
  if (value === null || value === undefined || value === "") return "";
  const number = Number(value);
  if (!Number.isFinite(number)) return "";
  let text = number.toFixed(2);
  if (trimZeros) text = text.replace(/\.?0+$/, "");
  return text.replace(".", ",");
}

// --- Form alanı hataları ---

export function setFieldError(input, message) {
  if (!input) return;
  const box = document.getElementById(`${input.id}-error`);
  if (message) input.setAttribute("aria-invalid", "true");
  else input.removeAttribute("aria-invalid");
  if (box) {
    box.textContent = message ?? "";
    box.hidden = !message;
  }
}

// --- Onay penceresi ---

/** Silme gibi geri alınamaz işlemler için onay ister. */
export function confirmAction({ title, message, confirmText = "Onayla" }) {
  const dialog = document.getElementById("confirm-dialog");
  if (!dialog || dialog.open) return Promise.resolve(false);
  document.getElementById("confirm-dialog-title").textContent = title;
  document.getElementById("confirm-dialog-message").textContent = message;
  document.getElementById("confirm-dialog-ok").textContent = confirmText;
  dialog.returnValue = "";
  return new Promise((resolve) => {
    const onBackdrop = (event) => {
      if (event.target === dialog) dialog.close();
    };
    dialog.addEventListener("click", onBackdrop);
    dialog.addEventListener(
      "close",
      () => {
        dialog.removeEventListener("click", onBackdrop);
        resolve(dialog.returnValue === "confirm");
      },
      { once: true },
    );
    dialog.showModal();
  });
}

export function initials(name) {
  const parts = String(name ?? "").trim().split(/\s+/).filter(Boolean);
  const letters = parts.slice(0, 2).map((part) => part[0]);
  return (letters.join("") || "?").toLocaleUpperCase("tr-TR");
}
