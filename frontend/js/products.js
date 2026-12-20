// Ürünlerim & Kâr Simülatörü ekranı: ürün listesi, ekleme/düzenleme formu, rakip ve yorum girişi.

import { PRODUCTS_CHANGED_EVENT, api, messageFromDetail } from "./api.js";
import { navigate, registerView } from "./layout.js";
import { initProductImport } from "./product_import.js";
import { initSimulator, requestSimulation, resetSimulator } from "./simulator.js";
import {
  confirmAction,
  el,
  formatDate,
  formatMoney,
  formatPercent,
  parseDecimalInput,
  setBusy,
  setFieldError,
  statusBadge,
  toInputNumber,
  toast,
} from "./ui.js";

const SELECTED_KEY = "fr_selected_product";
const PENDING_PRICE_KEY = "fr_pending_price";
const PRESET_VATS = ["1", "10", "20"];
const MONEY_MAX = 9_999_999_999.99;
const MAX_REVIEWS = 300;
const MAX_REVIEW_LENGTH = 2000;
// Pazar analizi en son eklenen bu kadar rakibi kullanır.
const ANALYSIS_COMPETITOR_LIMIT = 5;
const FORBIDDEN_TEXT = /[<>\u0000-\u001f]/;

const FIELDS = {
  name: { id: "f-name", label: "Ürün adı", kind: "text", max: 255, required: true },
  marketplace: { id: "f-marketplace", label: "Pazaryeri", kind: "select" },
  category: { id: "f-category", label: "Kategori", kind: "text", max: 120 },
  sku: { id: "f-sku", label: "Stok kodu", kind: "text", max: 100 },
  purchase_cost: { id: "f-purchase", label: "Alış maliyeti", kind: "money", required: true },
  current_price: { id: "f-price", label: "Satış fiyatı", kind: "money" },
  commission_rate: { id: "f-commission", label: "Komisyon oranı", kind: "rate", required: true },
  shipping_cost: { id: "f-shipping", label: "Kargo gideri", kind: "money" },
  packaging_cost: { id: "f-packaging", label: "Paketleme gideri", kind: "money" },
  campaign_discount_percent: { id: "f-campaign", label: "Kampanya indirimi", kind: "rate" },
  ad_cost_per_unit: { id: "f-ad", label: "Reklam gideri", kind: "money" },
  return_rate_percent: { id: "f-return-rate", label: "İade oranı", kind: "rate" },
  return_cost_per_return: { id: "f-return-cost", label: "İade başına gider", kind: "money" },
};

const state = {
  products: [],
  loaded: false,
  loading: false,
  mode: "none", // none | create | edit
  selectedId: null,
  savedKey: "",
  submitted: false,
  touched: new Set(),
  competitors: [],
  competitorsFor: null,
  bestSellerId: null,
  // Her ürün açılışında artar; geç gelen kaydetme yanıtı başka ürünün formunu ezmesin.
  formSession: 0,
};

const $ = (id) => document.getElementById(id);
const form = () => $("product-form");

// --- Seçili ürün hafızası (başka ekranlardan ürün açmak için) ---

export function rememberSelection(id) {
  try {
    if (id) sessionStorage.setItem(SELECTED_KEY, String(id));
    else sessionStorage.removeItem(SELECTED_KEY);
  } catch {
    /* depolama kapalı olabilir */
  }
}

export function rememberedSelection() {
  try {
    const id = Number(sessionStorage.getItem(SELECTED_KEY));
    return Number.isInteger(id) && id > 0 ? id : null;
  } catch {
    return null;
  }
}

/**
 * Başka ekrandan bir ürünü kâr simülatöründe açar.
 * `price` verilirse ("349.90") ürün açıldığında satış fiyatı kutusuna yazılır; kayıt kullanıcıya kalır.
 */
export function focusProduct(id, { price = null } = {}) {
  rememberSelection(id);
  try {
    if (price) sessionStorage.setItem(PENDING_PRICE_KEY, JSON.stringify({ id, price: String(price) }));
    else sessionStorage.removeItem(PENDING_PRICE_KEY);
  } catch {
    /* depolama kapalı olabilir */
  }
  navigate("urunler");
}

function takePendingPrice() {
  try {
    const raw = sessionStorage.getItem(PENDING_PRICE_KEY);
    sessionStorage.removeItem(PENDING_PRICE_KEY);
    const data = raw ? JSON.parse(raw) : null;
    return data && Number.isInteger(data.id) && typeof data.price === "string" ? data : null;
  } catch {
    return null;
  }
}

/** Analiz ekranından gelen önerilen fiyatı, aynı ürün açıksa simülatöre yazar. */
function applyPendingPrice() {
  const pending = takePendingPrice();
  if (!pending || state.mode !== "edit" || state.selectedId !== pending.id) return;
  const parsed = parseDecimalInput(pending.price);
  if (!("number" in parsed) || parsed.number <= 0) return;
  $("f-price").value = toInputNumber(parsed.number);
  updateFormState({ rescale: true });
  $("f-price").focus({ preventScroll: true });
  toast("Önerilen fiyat simülatöre yazıldı. Uygun bulursanız Kaydet'e basın.", "info", { timeoutMs: 7000 });
}

function notifyChanged() {
  window.dispatchEvent(new CustomEvent(PRODUCTS_CHANGED_EVENT, { detail: { source: "products" } }));
}

// --- Form okuma ---

function vatChoice() {
  return form().querySelector('input[name="vat_choice"]:checked')?.value ?? "20";
}

function readText(field, errors) {
  const conf = FIELDS[field];
  const text = $(conf.id).value.split(/\s+/).filter(Boolean).join(" ");
  if (!text) {
    if (conf.required) errors[field] = `${conf.label} boş bırakılamaz.`;
    return null;
  }
  if (FORBIDDEN_TEXT.test(text)) errors[field] = `${conf.label} içinde < veya > gibi izin verilmeyen karakterler var.`;
  else if (text.length > conf.max) errors[field] = `${conf.label} en fazla ${conf.max} karakter olabilir.`;
  return text;
}

function readNumber(raw, label, { required, rate }, errors, key) {
  const parsed = parseDecimalInput(raw);
  if (parsed.empty) {
    if (required) errors[key] = `${label} boş bırakılamaz.`;
    return parsed;
  }
  if (parsed.error) {
    errors[key] = `${label} ${parsed.error}`;
    return parsed;
  }
  if (rate && parsed.number > 100) errors[key] = `${label} 0 ile 100 arasında olmalıdır.`;
  else if (!rate && parsed.number > MONEY_MAX) errors[key] = `${label} çok yüksek.`;
  return parsed;
}

/** Formu okur; sunucuya gidecek ürün bilgisi, alan hataları ve simülatör girdisi döner. */
function collectForm() {
  const errors = {};
  const payload = {
    name: readText("name", errors),
    marketplace: $(FIELDS.marketplace.id).value,
    category: readText("category", errors),
    sku: readText("sku", errors),
  };
  const numbers = {};
  const optionalKeys = ["campaign_discount_percent", "ad_cost_per_unit", "return_rate_percent", "return_cost_per_return"];
  for (const key of ["purchase_cost", "current_price", "commission_rate", "shipping_cost", "packaging_cost", ...optionalKeys]) {
    const conf = FIELDS[key];
    numbers[key] = readNumber($(conf.id).value, conf.label, { required: conf.required, rate: conf.kind === "rate" }, errors, key);
  }
  const choice = vatChoice();
  numbers.vat_rate =
    choice === "other"
      ? readNumber($("f-vat-other").value, "KDV oranı", { required: true, rate: true }, errors, "vat_rate")
      : { value: choice, number: Number(choice) };

  for (const [key, parsed] of Object.entries(numbers)) {
    payload[key] = "value" in parsed ? parsed.value : "0";
  }

  let simulation = null;
  let problem = "";
  const simKeys = ["purchase_cost", "commission_rate", "vat_rate", "shipping_cost", "packaging_cost", "current_price", ...optionalKeys];
  // Boş alanlar hata değil, yönlendirme mesajı alır.
  const firstBad = simKeys.find((key) => errors[key] && !numbers[key].empty);
  if (firstBad) problem = errors[firstBad];
  else if (numbers.purchase_cost.empty) problem = "Hesaplama için alış maliyetini girin.";
  else if (numbers.commission_rate.empty) problem = "Hesaplama için pazaryeri komisyon oranını girin.";
  else if (numbers.vat_rate.empty) problem = "Hesaplama için ürünün KDV oranını girin.";
  else if (numbers.current_price.empty || numbers.current_price.number <= 0) {
    problem = "Satış fiyatını yazın veya kaydırıcıyla seçin; net kârınız anında hesaplanır.";
  } else {
    simulation = {
      sale_price: payload.current_price,
      purchase_cost: payload.purchase_cost,
      vat_rate: payload.vat_rate,
      commission_rate: payload.commission_rate,
      shipping_cost: payload.shipping_cost,
      packaging_cost: payload.packaging_cost,
      campaign_discount_percent: payload.campaign_discount_percent,
      ad_cost_per_unit: payload.ad_cost_per_unit,
      return_rate_percent: payload.return_rate_percent,
      return_cost_per_return: payload.return_cost_per_return,
    };
  }
  return { payload, errors, simulation, problem };
}

/** Kaydedilmemiş değişiklik karşılaştırması için tek biçimli anahtar. */
function comparableKey(values) {
  const money = (value) => {
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(2) : String(value);
  };
  return JSON.stringify([
    values.name ?? null,
    values.marketplace,
    values.category ?? null,
    values.sku ?? null,
    ...[
      "purchase_cost",
      "current_price",
      "vat_rate",
      "commission_rate",
      "shipping_cost",
      "packaging_cost",
      "campaign_discount_percent",
      "ad_cost_per_unit",
      "return_rate_percent",
      "return_cost_per_return",
    ].map((key) => money(values[key])),
  ]);
}

function isDirty() {
  if (state.mode === "none") return false;
  const { payload, errors } = collectForm();
  if (state.mode === "create") {
    return Boolean(payload.name || $("f-purchase").value.trim() || $("f-price").value.trim());
  }
  return Object.keys(errors).length > 0 || comparableKey(payload) !== state.savedKey;
}

// --- Form doldurma ve durum ---

function showFieldErrors(errors) {
  for (const [key, conf] of Object.entries(FIELDS)) {
    const visible = state.submitted || state.touched.has(key);
    setFieldError($(conf.id), visible ? errors[key] : "");
  }
  const vatVisible = state.submitted || state.touched.has("vat_rate");
  const vatMessage = vatVisible ? errors.vat_rate : "";
  setFieldError($("f-vat-other"), vatMessage);
  $("f-vat-error").textContent = vatMessage ?? "";
  $("f-vat-error").hidden = !vatMessage;
}

function setFormError(message) {
  const box = $("product-form-error");
  box.textContent = message ?? "";
  box.hidden = !message;
}

function setVat(value) {
  const number = Number(value);
  const preset = PRESET_VATS.find((item) => Number(item) === number);
  for (const radio of form().querySelectorAll('input[name="vat_choice"]')) {
    radio.checked = radio.value === (preset ?? "other");
  }
  $("f-vat-other").value = preset ? "" : toInputNumber(value, { trimZeros: true });
  $("f-vat-other-wrap").hidden = Boolean(preset);
}

function fillForm(product) {
  $("f-name").value = product?.name ?? "";
  $("f-marketplace").value = product?.marketplace ?? "Trendyol";
  $("f-category").value = product?.category ?? "";
  $("f-sku").value = product?.sku ?? "";
  $("f-purchase").value = product ? toInputNumber(product.purchase_cost) : "";
  const price = Number(product?.current_price);
  $("f-price").value = product && price > 0 ? toInputNumber(price) : "";
  $("f-commission").value = product ? toInputNumber(product.commission_rate, { trimZeros: true }) : "";
  $("f-shipping").value = product ? toInputNumber(product.shipping_cost) : "";
  $("f-packaging").value = product ? toInputNumber(product.packaging_cost) : "";
  $("f-campaign").value = product ? toInputNumber(product.campaign_discount_percent, { trimZeros: true }) : "";
  $("f-ad").value = product ? toInputNumber(product.ad_cost_per_unit) : "";
  $("f-return-rate").value = product ? toInputNumber(product.return_rate_percent, { trimZeros: true }) : "";
  $("f-return-cost").value = product ? toInputNumber(product.return_cost_per_return) : "";
  setVat(product?.vat_rate ?? "20");
  state.submitted = false;
  state.touched.clear();
  setFormError("");
}

function updateFormState({ simulate = true, rescale = false } = {}) {
  const { errors, simulation, problem } = collectForm();
  showFieldErrors(errors);
  const dirty = isDirty();
  $("product-dirty").hidden = !(dirty && state.mode === "edit");
  const hint = $("product-save-hint");
  if (state.mode === "create") hint.textContent = "Ürünü kaydettikten sonra rakip fiyatı ve müşteri yorumlarını ekleyebilirsiniz.";
  else hint.textContent = dirty ? "Değişiklikleri kaydetmeyi unutmayın." : "Tüm değişiklikler kayıtlı.";
  $("product-save").disabled = state.mode === "edit" && !dirty;
  if (simulate) requestSimulation(simulation, { problem, rescale });
}

function showWorkspace(kind) {
  $("product-placeholder").hidden = kind !== "placeholder";
  form().hidden = kind !== "form";
  $("competitor-panel").hidden = !(kind === "form" && state.mode === "edit");
}

function selectedProduct() {
  return state.products.find((item) => item.id === state.selectedId) ?? null;
}

function openProduct(id, { focus = false } = {}) {
  const product = state.products.find((item) => item.id === id);
  if (!product) return;
  state.formSession += 1;
  state.mode = "edit";
  state.selectedId = id;
  rememberSelection(id);
  fillForm(product);
  state.savedKey = comparableKey(product);
  $("product-form-title").textContent = product.name;
  $("product-delete").hidden = false;
  $("product-cancel").textContent = "Değişiklikleri Geri Al";
  showWorkspace("form");
  resetSimulator();
  updateFormState({ rescale: true });
  renderList();
  if (state.competitorsFor !== id) loadCompetitors(id);
  else renderCompetitors();
  if (focus) $("f-price").focus({ preventScroll: true });
}

function startCreate() {
  state.formSession += 1;
  state.mode = "create";
  state.selectedId = null;
  fillForm(null);
  $("product-form-title").textContent = "Yeni Ürün";
  $("product-delete").hidden = true;
  $("product-cancel").textContent = "Vazgeç";
  showWorkspace("form");
  resetSimulator();
  updateFormState({ rescale: true });
  renderList();
  $("f-name").focus();
}

function showPlaceholder() {
  state.formSession += 1;
  state.mode = "none";
  state.selectedId = null;
  showWorkspace("placeholder");
  renderList();
}

async function confirmDiscard() {
  if (!isDirty()) return true;
  return confirmAction({
    title: "Kaydedilmemiş değişiklikler var",
    message: "Bu üründe kaydetmediğiniz değişiklikler var. Devam ederseniz bu değişiklikler kaybolacak.",
    confirmText: "Değişiklikleri At",
  });
}

// --- Ürün listesi ---

function matchesFilter(product, filter) {
  const status = product.finance?.profit_status ?? null;
  if (filter === "risk") return status === "LOSS" || status === "CRITICAL_MARGIN";
  if (filter === "healthy") return status === "HEALTHY";
  if (filter === "unpriced") return status === null;
  return true;
}

function listItem(product) {
  const selected = product.id === state.selectedId;
  const finance = product.finance;
  const button = el(
    "button",
    {
      class: `w-full rounded-lg px-3 py-2.5 text-left transition ${selected ? "bg-navy-50 ring-1 ring-inset ring-navy-200" : "hover:bg-slate-50"}`,
      attrs: { type: "button", "data-product-id": String(product.id), "aria-current": selected ? "true" : "false" },
    },
    [
      el("span", { class: "block truncate text-sm font-semibold text-slate-900", text: product.name, attrs: { title: product.name } }),
      el("span", { class: "mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500" }, [
        el("span", { text: product.marketplace }),
        el("span", { text: "·", attrs: { "aria-hidden": "true" } }),
        el("span", { class: "tabular-nums", text: Number(product.current_price) > 0 ? formatMoney(product.current_price) : "Fiyat yok" }),
        product.competitor_count ? el("span", { text: `· ${product.competitor_count} rakip` }) : null,
      ]),
      el("span", { class: "mt-1.5 block" }, [
        finance
          ? statusBadge(finance.profit_status, `${finance.profit_status_label} · ${formatPercent(finance.net_margin_percent)}`)
          : statusBadge(null, "Fiyat girilmedi"),
      ]),
    ],
  );
  button.addEventListener("click", async () => {
    if (product.id === state.selectedId && state.mode === "edit") return;
    if (await confirmDiscard()) openProduct(product.id);
  });
  return el("li", {}, [button]);
}

function renderList() {
  const box = $("product-list");
  const count = $("product-count");
  if (!state.loaded) return;
  box.removeAttribute("aria-busy");
  if (!state.products.length) {
    count.textContent = "";
    box.replaceChildren(
      el("div", { class: "px-3 py-8 text-center" }, [
        el("p", { class: "text-sm font-semibold text-slate-800", text: "Henüz ürününüz yok" }),
        el("p", { class: "mt-1 text-xs text-slate-500", text: "Sağdaki formla ilk ürününüzü ekleyin." }),
      ]),
    );
    return;
  }
  const needle = $("product-search").value.trim().toLocaleLowerCase("tr-TR");
  const filter = $("product-filter").value;
  const visible = state.products.filter(
    (product) =>
      matchesFilter(product, filter) &&
      (!needle || `${product.name} ${product.sku ?? ""}`.toLocaleLowerCase("tr-TR").includes(needle)),
  );
  const risky = state.products.filter((product) => matchesFilter(product, "risk")).length;
  count.textContent =
    visible.length === state.products.length
      ? `${state.products.length} ürün${risky ? ` · ${risky} tanesi dikkat istiyor` : ""}`
      : `${state.products.length} üründen ${visible.length} tanesi gösteriliyor`;
  box.replaceChildren(
    visible.length
      ? el("ul", { class: "space-y-1" }, visible.map(listItem))
      : el("p", { class: "px-3 py-6 text-center text-sm text-slate-500", text: "Aramanıza uyan ürün yok." }),
  );
}

function renderListSkeleton() {
  const box = $("product-list");
  box.setAttribute("aria-busy", "true");
  box.replaceChildren(
    el("div", { class: "space-y-2 p-2", attrs: { "aria-hidden": "true" } },
      Array.from({ length: 4 }, () => el("span", { class: "skeleton block h-16 w-full" }))),
  );
}

function renderListError(message) {
  const box = $("product-list");
  box.removeAttribute("aria-busy");
  const retry = el("button", { class: "btn-secondary mt-3 text-xs", text: "Tekrar Dene", attrs: { type: "button" } });
  retry.addEventListener("click", () => loadProducts());
  box.replaceChildren(
    el("div", { class: "px-3 py-6 text-center" }, [
      el("p", { class: "text-sm font-medium text-coral-800", text: `Ürünler yüklenemedi. ${message}` }),
      retry,
    ]),
  );
}

async function loadProducts() {
  if (state.loading) return;
  state.loading = true;
  renderListSkeleton();
  try {
    const keepForm = state.mode !== "none" && isDirty();
    state.products = await api.get("/api/products");
    state.loaded = true;
    const formStillValid = state.mode === "create" || state.products.some((item) => item.id === state.selectedId);
    if (keepForm && formStillValid) renderList();
    else pickInitialProduct();
  } catch (error) {
    if (!error.handled) renderListError(error.message);
  } finally {
    state.loading = false;
  }
}

function pickInitialProduct() {
  const wanted = rememberedSelection();
  const target = state.products.find((item) => item.id === wanted) ?? state.products[0];
  if (target) openProduct(target.id);
  else startCreate();
}

function upsertProduct(product) {
  const index = state.products.findIndex((item) => item.id === product.id);
  if (index === -1) state.products.unshift(product);
  else state.products[index] = product;
}

// --- Kaydet / sil ---

function applyServerErrors(error) {
  if (error.status === 409) {
    state.touched.add("sku");
    setFieldError($("f-sku"), error.message);
    $("f-sku").focus();
    return;
  }
  if (error.status !== 422 || !Array.isArray(error.detail)) return;
  for (const item of error.detail) {
    const key = Array.isArray(item?.loc) ? item.loc.at(-1) : null;
    const conf = FIELDS[key];
    if (conf) setFieldError($(conf.id), messageFromDetail([item], 422));
    else if (key === "vat_rate") setFieldError($("f-vat-other"), messageFromDetail([item], 422));
  }
}

async function saveProduct(event) {
  event.preventDefault();
  state.submitted = true;
  const { payload, errors } = collectForm();
  showFieldErrors(errors);
  const invalid = Object.keys(errors);
  if (invalid.length) {
    setFormError("Lütfen işaretli alanları düzeltin.");
    const first = invalid[0] === "vat_rate" ? $("f-vat-other") : $(FIELDS[invalid[0]].id);
    first?.focus();
    return;
  }
  setFormError("");
  const button = $("product-save");
  const creating = state.mode === "create";
  const session = state.formSession;
  setBusy(button, true, "Kaydediliyor...");
  try {
    const product = creating
      ? await api.post("/api/products", payload)
      : await api.put(`/api/products/${encodeURIComponent(state.selectedId)}`, payload);
    upsertProduct(product);
    notifyChanged();
    if (session !== state.formSession) {
      // Kullanıcı bu arada başka ürüne geçti; yalnızca liste güncellenir.
      renderList();
      toast(`"${product.name}" kaydedildi.`, "success");
      return;
    }
    state.mode = "edit";
    state.selectedId = product.id;
    rememberSelection(product.id);
    state.savedKey = comparableKey(product);
    state.submitted = false;
    $("product-form-title").textContent = product.name;
    $("product-delete").hidden = false;
    $("product-cancel").textContent = "Değişiklikleri Geri Al";
    if (creating) {
      state.competitors = [];
      state.competitorsFor = product.id;
      renderCompetitors();
    }
    showWorkspace("form");
    renderList();
    toast(
      creating ? "Ürün eklendi. Şimdi rakip fiyatı ve müşteri yorumlarını ekleyebilirsiniz." : "Değişiklikler kaydedildi.",
      "success",
    );
  } catch (error) {
    if (error.handled) return;
    if (session !== state.formSession) {
      toast(`Kayıt tamamlanamadı: ${error.message}`, "error");
      return;
    }
    applyServerErrors(error);
    setFormError(error.message);
  } finally {
    setBusy(button, false);
    updateFormState({ simulate: false });
  }
}

async function cancelEdit() {
  if (state.mode === "edit") {
    const product = selectedProduct();
    if (!product) return;
    fillForm(product);
    updateFormState({ rescale: true });
    return;
  }
  if (!(await confirmDiscard())) return;
  const fallback = rememberedSelection();
  const target = state.products.find((item) => item.id === fallback) ?? state.products[0];
  if (target) openProduct(target.id);
  else {
    fillForm(null);
    showPlaceholder();
  }
}

async function deleteProduct() {
  const product = selectedProduct();
  if (!product) return;
  const ok = await confirmAction({
    title: "Ürün silinsin mi?",
    message: `"${product.name}" ürünü, rakipleri, müşteri yorumları ve geçmiş raporlarıyla birlikte kalıcı olarak silinecek.`,
    confirmText: "Ürünü Sil",
  });
  if (!ok) return;
  const button = $("product-delete");
  setBusy(button, true, "Siliniyor...");
  try {
    await api.del(`/api/products/${encodeURIComponent(product.id)}`);
    state.products = state.products.filter((item) => item.id !== product.id);
    state.competitorsFor = null;
    rememberSelection(null);
    notifyChanged();
    toast("Ürün silindi.", "success");
    if (state.products.length) openProduct(state.products[0].id);
    else startCreate();
  } catch (error) {
    if (!error.handled) toast(error.message, "error");
  } finally {
    setBusy(button, false);
  }
}

// --- Rakipler ---

/** Sunucu notu özet cümlesini tekrar ediyorsa gösterilmez; yalnızca tekrar kullanılan veya tamamı elenen setlerde anlamlıdır. */
function extraReviewNote(reviews) {
  if (!reviews?.note) return "";
  return reviews.fingerprint_reused || reviews.kept_count === 0 ? reviews.note : "";
}

function reviewSummary(reviews) {
  if (!reviews || !reviews.total_count) return "Yorum eklenmedi.";
  const parts = [`${reviews.total_count} yorumdan ${reviews.kept_count} anlamlı yorum analize hazır`];
  if (reviews.dropped_count) parts.push(`${reviews.dropped_count} kısa, tekrar veya içeriksiz yorum ayıklandı`);
  return `${parts.join("; ")}.`;
}

function priceComparison(competitorPrice) {
  const own = Number(selectedProduct()?.current_price);
  const rival = Number(competitorPrice);
  if (!(own > 0) || !(rival > 0)) return null;
  if (rival < own) return el("span", { class: "badge-warning", text: "Sizden ucuz" });
  if (rival > own) return el("span", { class: "badge-profit", text: "Sizden pahalı" });
  return el("span", { class: "badge-neutral", text: "Aynı fiyat" });
}

function similarityBadge(score) {
  if (score === null || score === undefined) return null;
  const pct = Math.round(Number(score) * 100);
  if (!Number.isFinite(pct) || pct <= 0) return null;
  return el("span", { class: "badge-neutral", text: `%${pct} eşleşme` });
}

function competitorCard(competitor) {
  const remove = el("button", {
    class: "rounded-md p-1.5 text-slate-400 hover:bg-coral-50 hover:text-coral-700",
    text: "×",
    attrs: { type: "button", "aria-label": `${competitor.competitor_name} rakibini sil`, title: "Rakibi sil" },
  });
  remove.addEventListener("click", () => deleteCompetitor(competitor, remove));
  const reviews = competitor.reviews;
  const isBest = state.bestSellerId !== null && competitor.id === state.bestSellerId;
  return el("li", { class: `rounded-xl border p-4 ${isBest ? "border-profit-300 bg-profit-50/40" : "border-slate-200"}` }, [
    el("div", { class: "flex items-start justify-between gap-3" }, [
      el("div", { class: "min-w-0" }, [
        el("div", { class: "flex flex-wrap items-center gap-2" }, [
          el("p", { class: "truncate font-semibold text-slate-900", text: competitor.competitor_name, attrs: { title: competitor.competitor_name } }),
          isBest ? el("span", { class: "badge-profit", text: "🏆 En Başarılı Rakip" }) : null,
          similarityBadge(competitor.similarity_score),
        ]),
        el("p", { class: "mt-0.5 text-xs text-slate-500", text: `Eklenme: ${formatDate(competitor.created_at)}` }),
      ]),
      el("div", { class: "flex shrink-0 items-center gap-2" }, [
        priceComparison(competitor.competitor_price),
        el("span", { class: "text-base font-bold tabular-nums text-navy-950", text: formatMoney(competitor.competitor_price) }),
        remove,
      ]),
    ]),
    el("p", { class: "mt-2 text-sm text-slate-600", text: reviewSummary(reviews) }),
    extraReviewNote(reviews) ? el("p", { class: "mt-1 text-xs text-amber-700", text: extraReviewNote(reviews) }) : null,
  ]);
}

function renderCompetitors() {
  const box = $("competitor-list");
  box.removeAttribute("aria-busy");
  const items = state.competitors;
  if (!items.length) {
    box.replaceChildren(
      el("p", { class: "rounded-lg bg-slate-50 px-4 py-3 text-sm text-slate-600", text: "Henüz rakip eklemediniz. Yukarıdaki \"Rakipleri ve Yorumları Otomatik Bul\" düğmesiyle sistemi çalıştırın." }),
    );
    return;
  }
  const list = el("ul", { class: "space-y-3" }, items.map(competitorCard));
  if (items.length <= ANALYSIS_COMPETITOR_LIMIT) {
    box.replaceChildren(list);
    return;
  }
  box.replaceChildren(
    list,
    el("p", { class: "text-xs text-slate-500", text: `Pazar analizinde en son eklenen ${ANALYSIS_COMPETITOR_LIMIT} rakip kullanılır.` }),
  );
}

function setDiscoverStatus(message, tone = "info") {
  const box = $("competitor-discover-status");
  if (!message) {
    box.textContent = "";
    box.hidden = true;
    return;
  }
  box.className =
    tone === "error"
      ? "mt-4 rounded-lg border border-coral-200 bg-coral-50 px-4 py-3 text-sm font-medium text-coral-800"
      : "mt-4 rounded-lg border border-navy-200 bg-navy-50 px-4 py-3 text-sm font-medium text-navy-900";
  box.textContent = message;
  box.hidden = false;
}

async function discoverCompetitors() {
  const productId = state.selectedId;
  if (state.mode !== "edit" || !productId) return;
  const button = $("competitor-discover");
  setBusy(button, true, "Rakipler ve yorumlar aranıyor...");
  setDiscoverStatus("Pazaryerinde rakipler aranıyor, en başarılı ürün eşleştiriliyor ve müşteri yorumları okunuyor...");
  try {
    const result = await api.post(
      `/api/products/${encodeURIComponent(productId)}/competitors/discover`,
      { max_competitors: 3 },
      { timeoutMs: 75_000 },
    );
    if (state.competitorsFor === productId) {
      if (result.best_seller_id) state.bestSellerId = result.best_seller_id;
      if (result.competitors.length) {
        state.competitors = [...result.competitors, ...state.competitors];
        renderCompetitors();
      }
    }
    if (result.created_count) setCompetitorCount(productId, result.created_count);
    setDiscoverStatus(result.message, "info");
    toast(result.message, "success", { timeoutMs: 7000 });
  } catch (error) {
    if (error.handled) return;
    setDiscoverStatus(error.message, "error");
    $("competitor-manual-details").open = true;
    toast(error.message, "error");
  } finally {
    setBusy(button, false);
  }
}

async function loadCompetitors(productId) {
  state.competitorsFor = productId;
  state.competitors = [];
  state.bestSellerId = null;
  setDiscoverStatus("");
  const box = $("competitor-list");
  box.setAttribute("aria-busy", "true");
  box.replaceChildren(
    el("div", { class: "space-y-3", attrs: { "aria-hidden": "true" } },
      Array.from({ length: 2 }, () => el("span", { class: "skeleton block h-20 w-full" }))),
  );
  try {
    const items = await api.get(`/api/products/${encodeURIComponent(productId)}/competitors`);
    if (state.competitorsFor !== productId) return;
    state.competitors = items;
    renderCompetitors();
  } catch (error) {
    if (state.competitorsFor !== productId || error.handled) return;
    state.competitorsFor = null;
    const retry = el("button", { class: "btn-secondary text-xs", text: "Tekrar Dene", attrs: { type: "button" } });
    retry.addEventListener("click", () => loadCompetitors(productId));
    box.removeAttribute("aria-busy");
    box.replaceChildren(
      el("div", { class: "flex flex-wrap items-center justify-between gap-3 rounded-lg bg-coral-50 px-4 py-3" }, [
        el("p", { class: "text-sm font-medium text-coral-800", text: `Rakipler yüklenemedi. ${error.message}` }),
        retry,
      ]),
    );
  }
}

function setCompetitorCount(productId, delta) {
  const product = state.products.find((item) => item.id === productId);
  if (product) product.competitor_count = Math.max(0, (product.competitor_count ?? 0) + delta);
  renderList();
}

async function deleteCompetitor(competitor, button) {
  const ok = await confirmAction({
    title: "Rakip silinsin mi?",
    message: `"${competitor.competitor_name}" ve ona ait müşteri yorumları silinecek. Kayıtlı raporlarınız etkilenmez.`,
    confirmText: "Rakibi Sil",
  });
  if (!ok) return;
  const productId = competitor.product_id;
  button.disabled = true;
  try {
    await api.del(`/api/products/${encodeURIComponent(productId)}/competitors/${encodeURIComponent(competitor.id)}`);
    if (state.competitorsFor === productId) {
      state.competitors = state.competitors.filter((item) => item.id !== competitor.id);
      renderCompetitors();
    }
    setCompetitorCount(productId, -1);
    toast("Rakip silindi.", "success");
  } catch (error) {
    button.disabled = false;
    if (!error.handled) toast(error.message, "error");
  }
}

function splitReviews(text) {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
}

function updateReviewCounter() {
  const count = splitReviews($("c-reviews").value).length;
  const label = $("c-reviews-count");
  label.textContent = count ? `${count} / ${MAX_REVIEWS} yorum` : "";
  label.className = `mb-1.5 text-xs font-medium tabular-nums ${count > MAX_REVIEWS ? "text-coral-700" : "text-slate-500"}`;
}

function setCompetitorError(message) {
  const box = $("competitor-form-error");
  box.textContent = message ?? "";
  box.hidden = !message;
}

async function saveCompetitor(event) {
  event.preventDefault();
  const productId = state.selectedId;
  if (state.mode !== "edit" || !productId) return;

  const nameInput = $("c-name");
  const priceInput = $("c-price");
  const reviewsInput = $("c-reviews");
  const name = nameInput.value.split(/\s+/).filter(Boolean).join(" ");
  const price = parseDecimalInput(priceInput.value);
  const reviews = splitReviews(reviewsInput.value);

  let nameError = "";
  if (!name) nameError = "Rakip ürün adı boş bırakılamaz.";
  else if (FORBIDDEN_TEXT.test(name)) nameError = "Rakip ürün adı içinde < veya > gibi izin verilmeyen karakterler var.";
  else if (name.length > 255) nameError = "Rakip ürün adı en fazla 255 karakter olabilir.";

  let priceError = "";
  if (price.empty) priceError = "Rakip fiyatı boş bırakılamaz.";
  else if (price.error) priceError = `Rakip fiyatı ${price.error}`;
  else if (price.number <= 0) priceError = "Rakip fiyatı 0'dan büyük olmalıdır.";
  else if (price.number > MONEY_MAX) priceError = "Rakip fiyatı çok yüksek.";

  let reviewsError = "";
  if (reviews.length > MAX_REVIEWS) reviewsError = `En fazla ${MAX_REVIEWS} yorum ekleyebilirsiniz; şu an ${reviews.length} yorum var.`;
  else {
    const longIndex = reviews.findIndex((item) => item.length > MAX_REVIEW_LENGTH);
    if (longIndex !== -1) reviewsError = `${longIndex + 1}. yorum çok uzun. Her yorum en fazla ${MAX_REVIEW_LENGTH} karakter olabilir.`;
  }

  setFieldError(nameInput, nameError);
  setFieldError(priceInput, priceError);
  setFieldError(reviewsInput, reviewsError);
  if (nameError || priceError || reviewsError) {
    setCompetitorError("Lütfen işaretli alanları düzeltin.");
    (nameError ? nameInput : priceError ? priceInput : reviewsInput).focus();
    return;
  }
  setCompetitorError("");

  const button = $("competitor-save");
  setBusy(button, true, "Kaydediliyor...");
  try {
    const created = await api.post(`/api/products/${encodeURIComponent(productId)}/competitors`, {
      competitor_name: name,
      competitor_price: price.value,
      reviews,
    });
    if (state.competitorsFor === productId) {
      state.competitors = [created, ...state.competitors];
      renderCompetitors();
    }
    setCompetitorCount(productId, 1);
    event.target.reset();
    updateReviewCounter();
    const prep = created.reviews;
    const summary = prep ? ` ${reviewSummary(prep)}` : "";
    const extra = extraReviewNote(prep);
    toast(`Rakip kaydedildi.${summary}${extra ? ` ${extra}` : ""}`, "success", { timeoutMs: 7000 });
    nameInput.focus();
  } catch (error) {
    if (error.handled) return;
    if (error.status === 404) {
      setCompetitorError("Bu ürün artık bulunamıyor. Liste yenileniyor.");
      state.loaded = false;
      loadProducts();
      return;
    }
    setCompetitorError(error.message);
  } finally {
    setBusy(button, false);
  }
}

// --- Olaylar ---

function fieldKeyFor(target) {
  if (target.name === "vat_choice" || target.id === "f-vat-other") return "vat_rate";
  return Object.keys(FIELDS).find((key) => FIELDS[key].id === target.id) ?? null;
}

function reformatOnBlur(target) {
  const key = fieldKeyFor(target);
  const kind = key === "vat_rate" ? "rate" : FIELDS[key]?.kind;
  if (kind !== "money" && kind !== "rate") return;
  const parsed = parseDecimalInput(target.value);
  if ("number" in parsed) target.value = toInputNumber(parsed.number, { trimZeros: kind === "rate" });
}

function wire() {
  const productForm = form();
  initSimulator({ onPriceInput: () => updateFormState() });

  productForm.addEventListener("input", (event) => {
    if (event.target.id === "sim-slider") return;
    const key = fieldKeyFor(event.target);
    const affectsScale = key && key !== "current_price" && !["name", "category", "sku", "marketplace"].includes(key);
    updateFormState({ rescale: affectsScale });
  });
  productForm.addEventListener("change", (event) => {
    if (event.target.name === "vat_choice") {
      const other = event.target.value === "other";
      $("f-vat-other-wrap").hidden = !other;
      if (other) $("f-vat-other").focus();
      updateFormState({ rescale: true });
    }
  });
  productForm.addEventListener("focusout", (event) => {
    const key = fieldKeyFor(event.target);
    if (!key || event.target.type === "radio") return;
    reformatOnBlur(event.target);
    state.touched.add(key);
    updateFormState({ simulate: false });
  });
  productForm.addEventListener("submit", saveProduct);

  $("product-new").addEventListener("click", async () => {
    if (await confirmDiscard()) startCreate();
  });
  $("product-placeholder-cta").addEventListener("click", () => startCreate());
  initProductImport({
    onImported: () => {
      notifyChanged();
      loadProducts();
    },
  });
  $("product-cancel").addEventListener("click", cancelEdit);
  $("product-delete").addEventListener("click", deleteProduct);
  $("product-search").addEventListener("input", renderList);
  $("product-filter").addEventListener("change", renderList);

  $("competitor-discover").addEventListener("click", discoverCompetitors);
  $("competitor-form").addEventListener("submit", saveCompetitor);
  $("c-reviews").addEventListener("input", updateReviewCounter);
  $("competitor-go-analysis").addEventListener("click", async () => {
    if (await confirmDiscard()) navigate("rakip-analizi");
  });

  window.addEventListener("beforeunload", (event) => {
    if (!form().hidden && isDirty()) event.preventDefault();
  });
  window.addEventListener(PRODUCTS_CHANGED_EVENT, (event) => {
    // Örnek veri gibi başka ekranlardan gelen değişikliklerde liste bir sonraki açılışta tazelenir.
    if (event.detail?.source !== "products") state.loaded = false;
  });
}

registerView("urunler", {
  onShow: async () => {
    if (!state.loaded) {
      await loadProducts();
      applyPendingPrice();
      return;
    }
    const wanted = rememberedSelection();
    if (wanted && wanted !== state.selectedId && state.products.some((item) => item.id === wanted)) {
      if (await confirmDiscard()) openProduct(wanted);
      else rememberSelection(state.selectedId);
    }
    applyPendingPrice();
  },
});

wire();
