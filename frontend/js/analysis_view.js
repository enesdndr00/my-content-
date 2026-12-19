// Rakip & Yorum Analizi ekranı: ürün seçimi, pazar analizi, rakip eşleşmesi, şikâyet dağılımı,
// ticari aksiyon kartları, CSV indirme ve tek tıkla örnek veri.
// Kâr, marj, taban fiyat, eşleşme puanı ve oranların tamamı sunucudan gelir; burada yalnızca gösterilir.

import {
  PRODUCTS_CHANGED_EVENT,
  QUOTA_CHANGED_EVENT,
  REPORTS_CHANGED_EVENT,
  announceQuota,
  api,
} from "./api.js";
import { getQuota, navigate, registerView } from "./layout.js";
import { focusProduct, rememberSelection, rememberedSelection } from "./products.js";
import { el, formatDate, formatMoney, formatPercent, setBusy, statusBadge, toast } from "./ui.js";

const VIEW_ID = "rakip-analizi";
// Sunucu en kötü durumda eşleştirme, şikâyet analizi ve öneri adımlarını birer kez yeniden dener.
const RUN_TIMEOUT_MS = 200_000;
const STEP_INTERVAL_MS = 7_000;
const DEMO_MAIN_SKU = "DEMO-TRM-750";
const DEMO_SKU_PREFIX = "DEMO-";
export const LOADING_MESSAGE = "Yorumlar ayıklanıyor ve pazar verileri değerlendiriliyor...";
const LOADING_STEPS = [
  "Kârınız ve zarar etmeme sınırınız hesaplanıyor",
  "Rakip ürünler sizin ürününüzle eşleştiriliyor",
  "Kısa ve içeriksiz yorumlar ayıklanıyor, şikâyetler başlıklara ayrılıyor",
  "Zarar Etmeme Sınırı korumalı satış önerileri hazırlanıyor",
];

const state = {
  products: [],
  loaded: false,
  loading: null,
  selectedId: null,
  report: null,
  reportIsSaved: false,
  running: false,
  // Her yeni gösterim isteğinde artar; geç gelen yanıt başka ürünün ekranını ezmesin.
  displayToken: 0,
  pendingReportId: null,
  loadingTimer: 0,
  seeding: false,
};

const $ = (id) => document.getElementById(id);
const output = () => $("analysis-output");
const viewSection = (id) => document.querySelector(`[data-view="${id}"]`);
const isVisible = (id = VIEW_ID) => viewSection(id)?.hidden === false;

function selectedProduct() {
  return state.products.find((item) => item.id === state.selectedId) ?? null;
}

function clampPct(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return 0;
  return Math.min(100, Math.max(0, number));
}

function setStatus(message) {
  const box = $("analysis-status");
  if (box) box.textContent = message ?? "";
}

// --- Küçük yapı taşları ---

const NOTICE_TONES = {
  info: "border-navy-200 bg-navy-50 text-navy-900",
  success: "border-profit-200 bg-profit-50 text-profit-800",
  warning: "border-amber-200 bg-amber-50 text-amber-900",
  danger: "border-coral-200 bg-coral-50 text-coral-800",
};

function notice(tone, text, action = null) {
  return el("div", { class: `flex flex-col gap-3 rounded-lg border px-4 py-3 text-sm font-medium sm:flex-row sm:items-center sm:justify-between ${NOTICE_TONES[tone]}` }, [
    el("p", { text }),
    action,
  ]);
}

function actionButton(text, onClick, cls = "btn-secondary shrink-0 px-3 py-1.5 text-xs") {
  const button = el("button", { class: cls, text, attrs: { type: "button" } });
  button.addEventListener("click", onClick);
  return button;
}

function demoButton(cls = "btn-secondary") {
  return el("button", { class: cls, attrs: { type: "button", "data-demo-seed": "" } }, [
    el("span", { text: "🧪", attrs: { "aria-hidden": "true" } }),
    "Örnek Veri Yükle (Demo)",
  ]);
}

function sectionCard(title, subtitle, children, { id = null } = {}) {
  const heading = el("h3", { class: "text-lg font-semibold text-slate-900", text: title });
  if (id) heading.id = id;
  return el("section", { class: "card min-w-0 p-5", attrs: id ? { "aria-labelledby": id } : {} }, [
    heading,
    subtitle ? el("p", { class: "mt-1 text-sm text-slate-600", text: subtitle }) : null,
    el("div", { class: "mt-4 space-y-4" }, children),
  ]);
}

function statTile(label, value, hint = null, tone = "text-navy-950") {
  return el("div", { class: "rounded-lg border border-slate-200 bg-white p-3" }, [
    el("p", { class: "text-xs font-medium text-slate-500", text: label }),
    el("p", { class: `mt-1 text-xl font-bold tabular-nums ${tone}`, text: value }),
    hint ? el("div", { class: "mt-1 text-xs text-slate-500" }, [hint]) : null,
  ]);
}

// --- CSV ---

/** Kayıtlı raporu Excel uyumlu CSV olarak indirir. */
export async function downloadReportCsv(reportId, button) {
  if (button?.dataset.busy === "1") return;
  setBusy(button, true, "Hazırlanıyor...");
  try {
    const blob = await api.get(`/api/reports/export/${encodeURIComponent(reportId)}/csv`, { responseType: "blob" });
    const url = URL.createObjectURL(blob);
    const link = el("a", { attrs: { href: url, download: `fiyatradar-rapor-${reportId}.csv` } });
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast("Rapor indirildi. Excel ile açabilirsiniz.", "success");
  } catch (error) {
    if (!error.handled) toast(error.message, "error");
  } finally {
    setBusy(button, false);
  }
}

// --- Ürün seçimi ---

function optionLabel(product) {
  const price = Number(product.current_price) > 0 ? formatMoney(product.current_price) : "fiyat yok";
  return `${product.name} — ${price} · ${product.competitor_count ?? 0} rakip`;
}

function renderProductSelect() {
  const select = $("analysis-product");
  if (!state.products.length) {
    select.replaceChildren(el("option", { text: "Henüz ürününüz yok", attrs: { value: "" } }));
    select.disabled = true;
    return;
  }
  select.replaceChildren(
    ...state.products.map((product) => el("option", { text: optionLabel(product), attrs: { value: String(product.id) } })),
  );
  select.value = String(state.selectedId ?? "");
  select.disabled = state.running;
}

function quotaNote() {
  const quota = getQuota();
  if (quota?.limit === null) {
    return el("p", { class: "text-xs text-slate-500", text: "Pro paket: sınırsız pazar analizi. Bilgileri değişmeyen ürün için kayıtlı rapor anında gösterilir." });
  }
  const remaining = quota ? `Bu ay kalan hakkınız: ${quota.remaining} / ${quota.limit}. ` : "";
  return el("p", {
    class: `text-xs ${quota && quota.remaining <= 0 ? "font-semibold text-coral-700" : "text-slate-500"}`,
    text: `Yeni analiz 1 hak kullanır. ${remaining}Ürün, rakip ve yorumlar değişmediyse kayıtlı rapor gösterilir; hakkınızdan düşmez.`,
  });
}

function renderProductInfo() {
  const box = $("analysis-product-info");
  const run = $("analysis-run");
  const product = selectedProduct();
  if (!product) {
    box.replaceChildren();
    run.disabled = true;
    return;
  }
  const priced = Number(product.current_price) > 0;
  const competitorCount = product.competitor_count ?? 0;
  const finance = product.finance;
  const chips = el("div", { class: "flex flex-wrap items-center gap-2 text-sm text-slate-600" }, [
    el("span", { class: "badge-neutral", text: product.marketplace }),
    finance
      ? statusBadge(finance.profit_status, `${finance.profit_status_label} · ${formatPercent(finance.net_margin_percent)}`)
      : statusBadge(null, "Fiyat girilmedi"),
    el("span", { class: competitorCount ? "badge-neutral" : "badge-warning", text: competitorCount ? `${competitorCount} rakip` : "Rakip yok" }),
  ]);

  const parts = [chips];
  if (!priced) {
    parts.push(notice("danger", "Analiz için önce ürünün satış fiyatını girin.", actionButton("Fiyatı Gir", () => focusProduct(product.id))));
  } else if (!competitorCount) {
    parts.push(
      notice(
        "warning",
        "Bu ürüne henüz rakip eklenmedi. Analiz yalnızca kâr durumunuzu ve genel önerileri içerir; önce rakipleri ve yorumları otomatik bulmanızı öneririz.",
        actionButton("Rakipleri Bul", () => focusProduct(product.id)),
      ),
    );
  }
  parts.push(quotaNote());
  box.replaceChildren(...parts);
  if (run.dataset.busy !== "1") run.disabled = state.running || !priced;
}

async function loadProducts({ quiet = false } = {}) {
  if (state.loading) return state.loading;
  const select = $("analysis-product");
  if (!quiet) {
    select.disabled = true;
    select.replaceChildren(el("option", { text: "Ürünler yükleniyor...", attrs: { value: "" } }));
  }
  state.loading = api
    .get("/api/products")
    .then((items) => {
      state.products = items;
      state.loaded = true;
      return true;
    })
    .catch((error) => {
      if (error.handled) return false;
      // Arka planda tazeleme başarısızsa eldeki liste kullanılmaya devam eder.
      if (quiet && state.loaded) return true;
      select.replaceChildren(el("option", { text: "Ürünler yüklenemedi", attrs: { value: "" } }));
      $("analysis-product-info").replaceChildren();
      renderOutputError(`Ürünleriniz yüklenemedi. ${error.message}`, () => showView());
      return false;
    })
    .finally(() => {
      state.loading = null;
    });
  return state.loading;
}

function pickTarget() {
  const has = (id) => id && state.products.some((item) => item.id === id);
  const remembered = rememberedSelection();
  if (has(remembered)) return remembered;
  if (has(state.selectedId)) return state.selectedId;
  return state.products[0]?.id ?? null;
}

async function showView() {
  const ok = await loadProducts({ quiet: state.loaded });
  if (!ok) return;
  if (!state.products.length) {
    state.selectedId = null;
    state.report = null;
    renderProductSelect();
    renderProductInfo();
    renderNoProducts();
    return;
  }

  if (state.running) {
    renderProductSelect();
    if (state.pendingReportId) {
      state.pendingReportId = null;
      toast("Devam eden analiz bitince raporu Geçmiş Raporlar ekranından açabilirsiniz.", "info");
    }
    return;
  }

  const target = pickTarget();
  const changed = target !== state.selectedId;
  state.selectedId = target;
  rememberSelection(target);
  renderProductSelect();
  renderProductInfo();

  const reportId = state.pendingReportId;
  state.pendingReportId = null;
  if (reportId) await showSavedReport(reportId);
  else if (changed || !state.report || state.report.product_id !== target) await loadLatestReport(target);
}

/** Geçmiş Raporlar'dan bir raporu bu ekranda açar. Analiz hakkı düşmez. */
export function openReport(reportId) {
  state.pendingReportId = reportId;
  if (isVisible()) showView();
  else navigate(VIEW_ID);
}

// --- Rapor yükleme ---

function renderOutputSkeleton() {
  const box = output();
  box.setAttribute("aria-busy", "true");
  box.replaceChildren(
    el("div", { class: "space-y-6", attrs: { "aria-hidden": "true" } }, [
      el("span", { class: "skeleton block h-24 w-full" }),
      el("div", { class: "grid gap-6 xl:grid-cols-2" }, [
        el("span", { class: "skeleton block h-64 w-full" }),
        el("span", { class: "skeleton block h-64 w-full" }),
      ]),
    ]),
  );
}

function renderOutputError(message, retry, retryText = "Tekrar Dene") {
  const box = output();
  box.removeAttribute("aria-busy");
  box.replaceChildren(
    el("div", { class: "card flex flex-col items-start gap-3 border-coral-200 bg-coral-50 p-5 sm:flex-row sm:items-center sm:justify-between", attrs: { role: "alert" } }, [
      el("p", { class: "text-sm font-medium text-coral-800", text: message }),
      retry ? actionButton(retryText, retry, "btn-secondary shrink-0") : null,
    ]),
  );
}

function renderNoProducts() {
  const box = output();
  box.removeAttribute("aria-busy");
  box.replaceChildren(
    el("div", { class: "card flex flex-col items-center gap-3 px-6 py-14 text-center" }, [
      el("span", { class: "grid h-14 w-14 place-items-center rounded-full bg-navy-50 text-2xl", text: "📊", attrs: { "aria-hidden": "true" } }),
      el("h3", { class: "text-lg font-semibold text-slate-900", text: "Analiz için önce bir ürün ekleyin" }),
      el("p", {
        class: "max-w-lg text-sm text-slate-600",
        text: "Sistemi hemen denemek isterseniz örnek verileri yükleyin: kârlı, kritik marjlı ve zarar eden üç ürün, rakipleri ve gerçekçi müşteri yorumlarıyla birlikte eklenir. Analiz hakkınızdan düşmez.",
      }),
      el("div", { class: "mt-1 flex flex-wrap justify-center gap-2" }, [
        demoButton("btn-primary"),
        actionButton("Kendi Ürünümü Ekle", () => navigate("urunler"), "btn-secondary"),
      ]),
    ]),
  );
}

function featureTile(icon, title, text) {
  return el("div", { class: "rounded-xl border border-slate-200 bg-slate-50/60 p-4" }, [
    el("span", { class: "text-xl", text: icon, attrs: { "aria-hidden": "true" } }),
    el("p", { class: "mt-2 text-sm font-semibold text-slate-900", text: title }),
    el("p", { class: "mt-1 text-sm text-slate-600", text }),
  ]);
}

function renderIntro() {
  const box = output();
  box.removeAttribute("aria-busy");
  const product = selectedProduct();
  box.replaceChildren(
    el("div", { class: "card p-6" }, [
      el("h3", { class: "text-lg font-semibold text-slate-900", text: product ? `"${product.name}" için henüz pazar analizi yapılmadı` : "Henüz pazar analizi yapılmadı" }),
      el("p", { class: "mt-1 text-sm text-slate-600", text: "\"Pazar Analizini Başlat\" düğmesine bastığınızda birkaç saniye içinde şunları görürsünüz:" }),
      el("div", { class: "mt-5 grid gap-4 md:grid-cols-3" }, [
        featureTile("🎯", "Rakip Eşleşme Puanı", "Her rakibin ürününüze ne kadar benzediği, fiyat farkınız ve gramaj, adet gibi önemli farklar."),
        featureTile("💬", "Müşteri Şikâyet Dağılımı", "Rakip yorumlarında kargo, kalite, ölçü gibi başlıklarda en sık şikâyet edilen konular."),
        featureTile("🛡️", "Zarar Etmeme Sınırı Korumalı Öneriler", "Kârınızı riske atmayan, bu hafta uygulayabileceğiniz üç somut satış önerisi."),
      ]),
    ]),
  );
}

async function loadLatestReport(productId) {
  const token = ++state.displayToken;
  state.report = null;
  renderOutputSkeleton();
  try {
    const page = await api.get(`/api/reports/history?product_id=${encodeURIComponent(productId)}&limit=1`);
    if (token !== state.displayToken) return;
    const latest = page.items[0];
    if (!latest) {
      renderIntro();
      return;
    }
    const report = await api.get(`/api/reports/${encodeURIComponent(latest.report_id)}`);
    if (token !== state.displayToken) return;
    showReport(report, { saved: true });
  } catch (error) {
    if (token !== state.displayToken || error.handled) return;
    renderOutputError(`Son rapor yüklenemedi. ${error.message}`, () => loadLatestReport(productId));
  }
}

async function showSavedReport(reportId) {
  const token = ++state.displayToken;
  renderOutputSkeleton();
  try {
    const report = await api.get(`/api/reports/${encodeURIComponent(reportId)}`);
    if (token !== state.displayToken) return;
    if (state.products.some((item) => item.id === report.product_id)) {
      state.selectedId = report.product_id;
      rememberSelection(report.product_id);
      renderProductSelect();
      renderProductInfo();
    }
    showReport(report, { saved: true });
  } catch (error) {
    if (token !== state.displayToken || error.handled) return;
    renderOutputError(`Rapor açılamadı. ${error.message}`, () => showSavedReport(reportId));
  }
}

// --- Analiz çalıştırma ---

function stepIcon(kind) {
  if (kind === "done") {
    return el("span", { class: "grid h-5 w-5 place-items-center rounded-full bg-profit-100 text-xs font-bold text-profit-700", text: "✓" });
  }
  if (kind === "active") return el("span", { class: "spinner text-navy-700" });
  return el("span", { class: "h-2 w-2 rounded-full bg-slate-300" });
}

function startLoading(product) {
  const started = Date.now();
  const elapsed = el("span", { class: "tabular-nums", text: "0 sn" });
  const steps = LOADING_STEPS.map((text) => {
    const icon = el("span", { class: "grid h-5 w-5 shrink-0 place-items-center" });
    const label = el("span", { text });
    return { item: el("li", { class: "flex items-center gap-3" }, [icon, label]), icon, label };
  });
  let current = -1;
  const paint = (step) => {
    if (step === current) return;
    current = step;
    steps.forEach(({ icon, label, item }, index) => {
      const kind = index < step ? "done" : index === step ? "active" : "pending";
      icon.replaceChildren(stepIcon(kind));
      label.className = kind === "active" ? "font-semibold text-navy-900" : kind === "done" ? "text-slate-600" : "text-slate-400";
      if (kind === "active") item.setAttribute("aria-current", "step");
      else item.removeAttribute("aria-current");
    });
  };
  paint(0);

  const box = output();
  box.setAttribute("aria-busy", "true");
  box.replaceChildren(
    el("div", { class: "card overflow-hidden" }, [
      el("div", { class: "flex items-center gap-4 border-b border-slate-100 bg-navy-50/60 px-5 py-4" }, [
        el("span", { class: "spinner h-8 w-8 border-[3px] text-navy-700", attrs: { "aria-hidden": "true" } }),
        el("div", { class: "min-w-0" }, [
          el("p", { class: "text-base font-semibold text-navy-950", text: LOADING_MESSAGE }),
          el("p", { class: "mt-0.5 truncate text-sm text-slate-600", text: `${product.name} · Geçen süre: ` }, [elapsed]),
        ]),
      ]),
      el("ol", { class: "space-y-3 p-5 text-sm" }, steps.map((step) => step.item)),
      el("p", {
        class: "border-t border-slate-100 px-5 py-3 text-xs text-slate-500",
        text: "Bu işlem genellikle 20–60 saniye sürer. Bu sırada diğer ekranlara geçebilirsiniz; analiz bitince bildirim alırsınız.",
      }),
    ]),
  );
  setStatus(LOADING_MESSAGE);

  clearInterval(state.loadingTimer);
  state.loadingTimer = setInterval(() => {
    const ms = Date.now() - started;
    elapsed.textContent = `${Math.floor(ms / 1000)} sn`;
    paint(Math.min(LOADING_STEPS.length - 1, Math.floor(ms / STEP_INTERVAL_MS)));
  }, 1000);
}

function stopLoading() {
  clearInterval(state.loadingTimer);
  state.loadingTimer = 0;
  output().removeAttribute("aria-busy");
  setStatus("");
}

async function runAnalysis() {
  const product = selectedProduct();
  if (!product || state.running || !(Number(product.current_price) > 0)) return;
  const productId = product.id;
  const token = ++state.displayToken;
  const previous = { report: state.report, saved: state.reportIsSaved };
  const button = $("analysis-run");

  state.running = true;
  $("analysis-product").disabled = true;
  setBusy(button, true, "Analiz ediliyor...");
  startLoading(product);
  try {
    const report = await api.post(`/api/analysis/run/${encodeURIComponent(productId)}`, undefined, { timeoutMs: RUN_TIMEOUT_MS });
    announceQuota(report.quota);
    if (!report.cached) {
      window.dispatchEvent(new CustomEvent(REPORTS_CHANGED_EVENT, { detail: { productId, reportId: report.report_id } }));
    }
    if (token === state.displayToken) {
      stopLoading();
      showReport(report, { saved: false });
      if (isVisible()) output().scrollIntoView({ behavior: "smooth", block: "start" });
      toast(report.message, report.cached ? "info" : "success", { timeoutMs: 7000 });
    } else {
      toast(`"${report.product_name}" analizi tamamlandı. Sonucu Geçmiş Raporlar ekranından açabilirsiniz.`, "success", { timeoutMs: 8000 });
    }
  } catch (error) {
    if (token !== state.displayToken) {
      if (!error.handled) toast(`"${product.name}" analizi tamamlanamadı. ${error.message}`, "error");
      return;
    }
    stopLoading();
    if (error.handled) {
      // Hak doldu penceresi veya oturum yönlendirmesi zaten gösterildi; önceki ekran geri gelir.
      if (previous.report) showReport(previous.report, { saved: previous.saved });
      else renderIntro();
      return;
    }
    const hint = error.status
      ? ""
      : " Analiz arka planda tamamlanmış olabilir; birkaç dakika sonra yeniden başlatırsanız hazır rapor hakkınızdan düşmeden gelir.";
    renderOutputError(`Analiz tamamlanamadı. ${error.message}${hint}`, () => runAnalysis(), "Analizi Tekrar Dene");
    toast(error.message, "error");
  } finally {
    clearInterval(state.loadingTimer);
    state.running = false;
    setBusy(button, false);
    renderProductSelect();
    renderProductInfo();
  }
}

// --- Sonuç: başlık ve kâr özeti ---

function reportHeader(report, saved) {
  const csv = el("button", { class: "btn-secondary", attrs: { type: "button", "aria-label": `${report.product_name} raporunu CSV olarak indir` } }, ["⬇ CSV İndir"]);
  csv.addEventListener("click", () => downloadReportCsv(report.report_id, csv));
  const simulate = actionButton("Kâr Simülatöründe Aç", () => focusProduct(report.product_id), "btn-secondary");

  let badge;
  if (saved || report.cached) badge = el("span", { class: "badge-neutral", text: "Kayıtlı rapor · hak düşmedi" });
  else badge = el("span", { class: "badge-profit", text: "Yeni analiz" });

  const message = saved
    ? `${formatDate(report.created_at)} tarihli kayıtlı analiz gösteriliyor. Ürün, rakip veya yorumlarda değişiklik yaptıysanız güncel sonuç için "Pazar Analizini Başlat" düğmesine basın.`
    : report.message;
  const title = el("h3", { class: "min-w-0 truncate text-lg font-bold text-navy-950", text: report.product_name, attrs: { id: "analysis-report-title", tabindex: "-1", title: report.product_name } });

  return el("div", { class: "card flex flex-col gap-4 p-5 lg:flex-row lg:items-center lg:justify-between" }, [
    el("div", { class: "min-w-0" }, [
      el("div", { class: "flex min-w-0 flex-wrap items-center gap-2" }, [title, badge]),
      el("p", { class: "mt-1 text-sm text-slate-600", text: message }),
      el("p", { class: "mt-1 text-xs text-slate-500", text: `Rapor tarihi: ${formatDate(report.created_at)}` }),
    ]),
    el("div", { class: "flex shrink-0 flex-wrap gap-2" }, [simulate, csv]),
  ]);
}

function financeSection(report) {
  const f = report.financial_summary;
  const risky = f.profit_status !== "HEALTHY";
  const profitTone = f.profit_status === "HEALTHY" ? "text-profit-700" : "text-coral-700";
  const discount = Number(f.max_safe_discount_pct);
  const fixText = f.min_recommended_price
    ? `Fiyatınızı en az ${formatMoney(f.min_recommended_price)} yapmanız önerilir.`
    : "Mevcut maliyetlerle güvenli bir fiyat hesaplanamadı; maliyetlerinizi gözden geçirin.";
  const targets = [];
  if (f.recommended_price_15) targets.push(`%15 kâr marjı için ${formatMoney(f.recommended_price_15)}`);
  if (f.recommended_price_25) targets.push(`%25 kâr marjı için ${formatMoney(f.recommended_price_25)}`);

  return sectionCard("Kâr Durumu ve Zarar Etmeme Sınırı", "Komisyon, KDV, kargo ve paketleme düşüldükten sonraki kesin rakamlar.", [
    el("div", { class: "grid gap-3 sm:grid-cols-2 xl:grid-cols-4" }, [
      statTile("Satış Fiyatı", formatMoney(f.current_price), statusBadge(f.profit_status, f.profit_status_label)),
      statTile("Satış Başına Net Kâr", formatMoney(f.net_profit), `Net kâr marjı ${formatPercent(f.net_margin_percent)}`, profitTone),
      statTile("Zarar Etmeme Sınırı", formatMoney(f.breakeven_price), f.breakeven_note || "Bu fiyatın altındaki her satış zarar yazar."),
      statTile("Güvenli En Düşük Fiyat", formatMoney(f.min_recommended_price), f.min_recommended_note || "Kritik marj sınırının (%10) üstünde kalan en düşük fiyat.", "text-profit-700"),
    ]),
    risky
      ? notice("danger", `⚠️ Kritik Marj Uyarısı: Bu fiyatla ${f.profit_status === "LOSS" ? "her satışta zarar ediyorsunuz" : "kâr marjınız %10'un altında"}. ${fixText}`)
      : notice(
          "success",
          discount > 0
            ? `✅ Kârlı satış. Gerekirse şu anki fiyattan en fazla ${formatPercent(discount)} indirim yapabilirsiniz; daha fazlası kritik marj bölgesine düşürür.`
            : "✅ Kârlı satış. İndirim alanınız yok; fiyatı düşürmek kâr marjınızı kritik bölgeye indirir.",
        ),
    targets.length ? el("p", { class: "text-xs text-slate-500", text: `Hedef fiyatlar: ${targets.join(" · ")}.` }) : null,
  ]);
}

// --- Sonuç: rakip eşleşmesi ---

function priceGapBadge(pct, isDirect) {
  const number = Number(pct);
  if (!Number.isFinite(number)) return null;
  // Ölçüsü veya adedi farklı üründe etiket farkı yanıltır; birim fiyat yorumu aşağıdaki notta.
  if (!isDirect) {
    return el("span", { class: "badge-neutral", text: `Etiket fiyatı farkı ${number > 0 ? "+" : ""}${formatPercent(number)}` });
  }
  if (number > 0) return el("span", { class: "badge-warning", text: `Siz ${formatPercent(number)} daha pahalısınız` });
  if (number < 0) return el("span", { class: "badge-profit", text: `Siz ${formatPercent(Math.abs(number))} daha ucuzsunuz` });
  return el("span", { class: "badge-neutral", text: "Aynı fiyat" });
}

function scoreBar(score) {
  const pct = clampPct(score);
  const color = pct >= 80 ? "bg-profit-500" : pct >= 60 ? "bg-amber-500" : "bg-slate-400";
  const fill = el("span", { class: `block h-full rounded-full ${color}` });
  fill.style.width = `${pct}%`;
  return el("div", { class: "flex items-center gap-3" }, [
    el("span", { class: "w-28 shrink-0 text-xs font-medium text-slate-500", text: "Eşleşme puanı" }),
    el("span", { class: "block h-2.5 flex-1 overflow-hidden rounded-full bg-slate-100", attrs: { role: "img", "aria-label": `Eşleşme puanı 100 üzerinden ${Math.round(pct)}` } }, [fill]),
    el("span", { class: "w-12 shrink-0 text-right text-sm font-bold tabular-nums text-navy-950", text: `%${Math.round(pct)}` }),
  ]);
}

function competitorItem(item) {
  const differences = item.key_differences ?? [];
  return el("li", { class: `rounded-xl border p-4 ${item.below_our_floor ? "border-coral-200 bg-coral-50/40" : "border-slate-200"}` }, [
    el("div", { class: "flex items-start justify-between gap-3" }, [
      el("div", { class: "min-w-0" }, [
        el("p", { class: "truncate font-semibold text-slate-900", text: item.competitor_name, attrs: { title: item.competitor_name } }),
        el("div", { class: "mt-1 flex flex-wrap items-center gap-1.5" }, [
          item.is_direct_competitor
            ? el("span", { class: "badge-profit", text: "Birebir Rakip" })
            : el("span", { class: "badge-neutral", text: "Benzer Ürün" }),
          priceGapBadge(item.our_price_difference_pct, item.is_direct_competitor),
          item.below_our_floor ? el("span", { class: "badge-danger", text: "Zarar sınırınızın altında" }) : null,
        ]),
      ]),
      el("span", { class: "shrink-0 text-base font-bold tabular-nums text-navy-950", text: formatMoney(item.competitor_price) }),
    ]),
    el("div", { class: "mt-3" }, [scoreBar(item.similarity_score)]),
    differences.length
      ? el("div", { class: "mt-3" }, [
          el("p", { class: "text-xs font-semibold uppercase tracking-wide text-slate-500", text: "Önemli farklar" }),
          el("ul", { class: "mt-1 space-y-1 text-sm text-slate-700" },
            differences.map((text) => el("li", { class: "flex gap-2" }, [el("span", { class: "text-slate-400", text: "•", attrs: { "aria-hidden": "true" } }), el("span", { text })]))),
        ])
      : el("p", { class: "mt-3 text-sm text-slate-500", text: "Belirgin bir ürün farkı bulunmadı." }),
    item.price_comparison_note ? el("p", { class: "mt-2 text-sm text-slate-600", text: item.price_comparison_note }) : null,
  ]);
}

function competitorSection(report) {
  const market = report.market_position;
  const items = report.competitors ?? [];
  const children = [];
  if (market.basis !== "none") {
    const gap = market.our_price_vs_cheapest_pct;
    const direct = market.basis === "direct";
    // Sunucu en ucuz ve ortalama fiyatı birebir rakip varsa yalnızca onlardan hesaplar.
    const pool = direct ? `${market.direct_competitor_count} birebir rakibin` : `${market.competitor_count} benzer ürünün`;
    children.push(
      el("div", { class: "grid gap-3 sm:grid-cols-3" }, [
        statTile("En Ucuz Rakip", formatMoney(market.cheapest_price), direct ? "Birebir rakipler arasında" : "Benzer ürünler arasında"),
        statTile("Rakip Ortalaması", formatMoney(market.average_price), `${pool} ortalaması`),
        statTile("En Ucuza Göre Farkınız", gap === null || gap === undefined ? "—" : `${Number(gap) > 0 ? "+" : ""}${formatPercent(gap)}`, Number(gap) > 0 ? "Siz daha pahalısınız" : "Siz daha ucuz veya eşitsiniz"),
      ]),
    );
  }
  if (market.cheapest_below_floor) {
    children.push(notice("danger", `${market.note} Fiyat yerine ürün farkınızı öne çıkarın.`));
  } else if (market.note) {
    children.push(el("p", { class: "text-sm text-slate-600", text: market.note }));
  }
  if (items.length) {
    children.push(el("ul", { class: "space-y-3" }, items.map(competitorItem)));
  } else {
    children.push(notice("warning", "Bu analizde rakip yoktu. Rakip ekleyip yeniden analiz ederek fiyat konumunuzu görebilirsiniz.", actionButton("Rakipleri Bul", () => focusProduct(report.product_id))));
  }
  return sectionCard("Rakip Eşleşme Puanı ve Farklar", "Rakiplerin ürününüze benzerliği ve fiyat konumunuz.", children, { id: "analysis-competitors-title" });
}

// --- Sonuç: müşteri şikâyetleri ---

/** "20 yorumdan 8 içeriksiz yorum elendi, 12 anlamlı yorum incelendi." */
export function reviewStatsSentence(analysis) {
  const total = analysis.total_review_count ?? 0;
  const meaningful = analysis.meaningful_review_count ?? 0;
  const analyzed = analysis.analyzed_review_count ?? 0;
  if (!total) return "Rakiplerinize ait müşteri yorumu bulunmadı.";
  const dropped = Math.max(0, total - meaningful);
  const head = dropped ? `${total} yorumdan ${dropped} içeriksiz yorum elendi` : `${total} yorumun hiçbiri elenmedi`;
  if (analysis.status !== "ok" || !analyzed) return `${head}; ${meaningful} anlamlı yorum kaldı.`;
  if (analyzed < meaningful) return `${head}, ${meaningful} anlamlı yorumdan en açıklayıcı ${analyzed} tanesi incelendi.`;
  return `${head}, ${analyzed} anlamlı yorum incelendi.`;
}

function reviewStats(analysis) {
  const total = analysis.total_review_count ?? 0;
  const meaningful = analysis.meaningful_review_count ?? 0;
  const analyzed = analysis.analyzed_review_count || meaningful;
  return el("div", { class: "rounded-xl border border-navy-100 bg-navy-50/50 p-4" }, [
    el("p", { class: "text-sm font-semibold text-navy-900", text: reviewStatsSentence(analysis) }),
    total
      ? el("div", { class: "mt-3 grid grid-cols-3 gap-2 text-center" }, [
          el("div", {}, [el("p", { class: "text-lg font-bold tabular-nums text-navy-950", text: String(total) }), el("p", { class: "text-xs text-slate-500", text: "Toplam yorum" })]),
          el("div", {}, [el("p", { class: "text-lg font-bold tabular-nums text-slate-500", text: String(Math.max(0, total - meaningful)) }), el("p", { class: "text-xs text-slate-500", text: "Elenen içeriksiz" })]),
          el("div", {}, [el("p", { class: "text-lg font-bold tabular-nums text-profit-700", text: String(analyzed) }), el("p", { class: "text-xs text-slate-500", text: "İncelenen" })]),
        ])
      : null,
    el("p", { class: "mt-3 text-xs text-slate-500", text: "Kısa, tekrar eden ve \"teşekkürler\", \"hızlı kargo\" gibi bilgi içermeyen yorumlar otomatik ayıklanır; inceleme yalnızca işe yarar yorumlarla yapılır." }),
  ]);
}

function ratioBadge(ratio) {
  const cls = ratio >= 50 ? "badge-danger" : ratio >= 25 ? "badge-warning" : "badge-profit";
  return el("span", { class: cls, text: `${formatPercent(ratio)} şikâyet` });
}

function pointList(items, tone) {
  if (!items?.length) return null;
  const icon = tone === "complaint" ? "!" : "✓";
  const iconCls = tone === "complaint" ? "bg-coral-100 text-coral-700" : "bg-profit-100 text-profit-700";
  return el("ul", { class: "mt-2 space-y-1.5 text-sm text-slate-700" },
    items.map((text) =>
      el("li", { class: "flex gap-2" }, [
        el("span", { class: `mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full text-[10px] font-bold ${iconCls}`, text: icon, attrs: { "aria-hidden": "true" } }),
        el("span", { text }),
      ]),
    ));
}

function aspectRow(aspect) {
  const positive = aspect.positive_count ?? 0;
  const negative = aspect.negative_count ?? 0;
  const ratio = clampPct(aspect.complaint_ratio_pct);
  const bar = el("span", {
    class: "flex h-3 overflow-hidden rounded-full bg-slate-100",
    attrs: { role: "img", "aria-label": `${aspect.aspect}: ${negative} şikâyet, ${positive} olumlu yorum` },
  });
  if (positive + negative > 0) {
    const bad = el("span", { class: "block h-full bg-coral-500" });
    const good = el("span", { class: "block h-full bg-profit-500" });
    bad.style.width = `${ratio}%`;
    good.style.width = `${100 - ratio}%`;
    bar.append(bad, good);
  }
  return el("li", { class: "py-4 first:pt-0 last:pb-0" }, [
    el("div", { class: "flex flex-wrap items-center justify-between gap-2" }, [
      el("p", { class: "font-semibold text-slate-900", text: aspect.aspect }),
      el("div", { class: "flex items-center gap-2 text-xs text-slate-500" }, [
        el("span", { class: "tabular-nums", text: `${negative} şikâyet · ${positive} olumlu` }),
        ratioBadge(ratio),
      ]),
    ]),
    el("div", { class: "mt-2" }, [bar]),
    pointList(aspect.top_complaints, "complaint"),
    pointList(aspect.strengths, "strength"),
  ]);
}

function complaintSection(report) {
  const analysis = report.complaint_analysis;
  const children = [reviewStats(analysis)];
  if (analysis.status !== "ok") {
    children.push(notice("warning", analysis.message, actionButton("Yorum Ekle", () => focusProduct(report.product_id))));
  } else {
    const aspects = analysis.aspects ?? [];
    const most = Math.max(0, ...aspects.map((item) => item.negative_count ?? 0));
    const leaders = most ? aspects.filter((item) => item.negative_count === most).map((item) => item.aspect) : [];
    if (leaders.length) {
      const names = leaders.length > 1 ? `${leaders.slice(0, -1).join(", ")} ve ${leaders.at(-1)}` : leaders[0];
      const count = leaders.length > 1 ? `her biri ${most} yorumda` : `${most} yorumda`;
      children.push(
        notice("danger", `En sık şikâyet: ${names} (${count}). Bu konularda ilanınızda güvence vermek sizi rakipten ayırır.`),
      );
    }
    children.push(
      el("div", { class: "flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500" }, [
        el("span", { text: `Şikâyet içeren yorum oranı: ${formatPercent(analysis.complaint_review_ratio_pct)}` }),
        el("span", { class: "flex items-center gap-3", attrs: { "aria-hidden": "true" } }, [
          el("span", { class: "flex items-center gap-1" }, [el("span", { class: "h-2.5 w-2.5 rounded-full bg-coral-500" }), "Şikâyet"]),
          el("span", { class: "flex items-center gap-1" }, [el("span", { class: "h-2.5 w-2.5 rounded-full bg-profit-500" }), "Olumlu"]),
        ]),
      ]),
    );
    children.push(
      aspects.length
        ? el("ul", { class: "divide-y divide-slate-100" }, aspects.map(aspectRow))
        : el("p", { class: "text-sm text-slate-500", text: "Yorumlarda belirgin bir şikâyet veya övgü başlığı bulunmadı." }),
    );
  }
  return sectionCard("Müşteri Şikâyet Dağılımı", "Rakip yorumlarındaki olumlu ve olumsuz görüşlerin konu başlıklarına göre dağılımı.", children, { id: "analysis-complaints-title" });
}

// --- Sonuç: ticari aksiyon ipuçları ---

function actionCard(card, index, productId) {
  const check = card.price_check;
  const parts = [
    el("div", { class: "flex items-start gap-3" }, [
      el("span", { class: "grid h-7 w-7 shrink-0 place-items-center rounded-full bg-navy-800 text-sm font-bold text-white", text: String(index + 1), attrs: { "aria-hidden": "true" } }),
      el("div", { class: "min-w-0" }, [
        el("p", { class: "font-semibold text-slate-900", text: card.title }),
        card.source === "system" ? el("span", { class: "badge-neutral mt-1", text: "🛡️ Kâr koruma önerisi" }) : null,
      ]),
    ]),
    el("p", { class: "mt-3 text-sm text-slate-700", text: card.action_step }),
    card.expected_impact
      ? el("p", { class: "mt-2 text-sm text-slate-500" }, [el("span", { class: "font-semibold text-slate-600", text: "Beklenen etki: " }), card.expected_impact])
      : null,
  ];

  if (card.suggested_price) {
    parts.push(
      el("div", { class: "mt-3 rounded-lg bg-slate-50 p-3 ring-1 ring-inset ring-slate-200" }, [
        el("p", { class: "text-xs font-medium text-slate-500", text: "Önerilen satış fiyatı" }),
        el("p", { class: "text-xl font-bold tabular-nums text-navy-950", text: formatMoney(card.suggested_price) }),
        check
          ? el("div", { class: "mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600" }, [
              el("span", { text: `Bu fiyatta net kâr ${formatMoney(check.net_profit)} (${formatPercent(check.net_margin_percent)})` }),
              statusBadge(check.profit_status, check.profit_status_label),
            ])
          : null,
      ]),
    );
  }
  if (card.price_adjusted || card.note) {
    parts.push(
      el("p", {
        class: "mt-2 text-xs font-medium text-amber-800",
        text: card.note || "Önerilen fiyat zarar etmeme sınırının altında kaldığı için sistem tarafından güvenli fiyata yükseltildi.",
      }),
    );
  }
  if (card.suggested_price) {
    const tryButton = actionButton("Bu Fiyatı Simülatörde Dene", () => focusProduct(productId, { price: card.suggested_price }), "btn-secondary w-full text-xs");
    parts.push(el("div", { class: "mt-auto pt-4" }, [tryButton]));
  }
  return el("li", { class: "flex flex-col rounded-xl border border-slate-200 bg-white p-4" }, parts);
}

function priceGuard(plan) {
  if (!plan.price_floor && !plan.min_recommended_price) {
    return notice("danger", "Mevcut maliyetlerle kârlı bir satış fiyatı hesaplanamadı. Alış maliyeti, komisyon ve kargo giderlerinizi gözden geçirin.");
  }
  const discount = Number(plan.max_safe_discount_pct);
  const discountText = discount > 0
    ? ` Şu anki fiyattan en fazla ${formatPercent(discount)} indirim yapılabilir.`
    : " Şu anki fiyatta güvenli indirim alanı yok.";
  return el("div", { class: "flex gap-3 rounded-xl border border-navy-200 bg-navy-50 p-4" }, [
    el("span", { class: "text-xl", text: "🛡️", attrs: { "aria-hidden": "true" } }),
    el("div", {}, [
      el("p", { class: "text-sm font-semibold text-navy-900", text: "Zarar Etmeme Sınırı Garantisi" }),
      el("p", {
        class: "mt-0.5 text-sm text-navy-800",
        text: `Hiçbir öneri ${formatMoney(plan.price_floor)} zarar etmeme sınırının ve ${formatMoney(plan.min_recommended_price)} güvenli en düşük fiyatın altına inmez.${discountText}`,
      }),
    ]),
  ]);
}

function actionSection(report) {
  const plan = report.action_plan;
  const cards = plan.action_cards ?? [];
  const tips = plan.listing_optimization_tips ?? [];
  const notes = plan.guard_notes ?? [];
  const children = [
    el("div", { class: "rounded-xl bg-gradient-to-r from-navy-900 to-navy-700 p-5 text-white" }, [
      el("p", { class: "text-xs font-semibold uppercase tracking-wider text-navy-200", text: "Önerilen Strateji" }),
      el("p", { class: "mt-1 text-xl font-bold", text: plan.strategy_label }),
      plan.strategy_summary ? el("p", { class: "mt-2 text-sm text-navy-100", text: plan.strategy_summary }) : null,
      plan.strategy_overridden
        ? el("p", { class: "mt-2 text-xs font-medium text-amber-200", text: "İlk önerilen strateji kârınızı riske attığı için sistem güvenli stratejiye geçti." })
        : null,
    ]),
    priceGuard(plan),
    el("ol", { class: "grid gap-4 lg:grid-cols-3" }, cards.map((card, index) => actionCard(card, index, report.product_id))),
  ];
  if (tips.length) {
    children.push(
      el("div", { class: "rounded-xl border border-slate-200 p-4" }, [
        el("p", { class: "text-sm font-semibold text-slate-900", text: "İlan Başlığı ve Açıklama Önerileri" }),
        el("p", { class: "mt-0.5 text-xs text-slate-500", text: "Rakiplerin şikâyet aldığı konuları sizin avantajınıza çevirin. Yalnızca ürününüzde gerçekten olan özellikleri yazın." }),
        el("ul", { class: "mt-3 space-y-2 text-sm text-slate-700" },
          tips.map((text) => el("li", { class: "flex gap-2" }, [el("span", { class: "text-profit-600", text: "✎", attrs: { "aria-hidden": "true" } }), el("span", { text })]))),
      ]),
    );
  }
  if (notes.length) {
    children.push(
      el("details", { class: "rounded-xl border border-dashed border-slate-300 px-4 py-3 text-sm" }, [
        el("summary", { class: "cursor-pointer font-semibold text-slate-700", text: `Kâr koruması notları (${notes.length})` }),
        el("ul", { class: "mt-2 list-disc space-y-1 pl-5 text-slate-600" }, notes.map((text) => el("li", { text }))),
      ]),
    );
  }
  return sectionCard("Ticari Aksiyon İpuçları", "Zarar Etmeme Sınırı korumalı, bu hafta uygulayabileceğiniz adımlar.", children, { id: "analysis-actions-title" });
}

function showReport(report, { saved }) {
  state.report = report;
  state.reportIsSaved = saved;
  const box = output();
  box.removeAttribute("aria-busy");
  box.replaceChildren(
    reportHeader(report, saved),
    financeSection(report),
    el("div", { class: "grid items-start gap-6 xl:grid-cols-2" }, [competitorSection(report), complaintSection(report)]),
    actionSection(report),
  );
  setStatus(`${report.product_name} için pazar analizi gösteriliyor.`);
}

// --- Örnek veri ---

function pickDemoProduct(result) {
  const created = new Set((result.products ?? []).map((item) => item.product_id));
  return (
    state.products.find((item) => item.sku === DEMO_MAIN_SKU) ??
    state.products.find((item) => created.has(item.id)) ??
    state.products.find((item) => item.sku?.startsWith(DEMO_SKU_PREFIX)) ??
    null
  );
}

function showOverviewDemoNotice(message, demo) {
  const box = $("overview-demo-notice");
  if (!box) return;
  const close = el("button", { class: "rounded px-1 text-lg leading-none text-profit-700 hover:text-profit-900", text: "×", attrs: { type: "button", "aria-label": "Bildirimi kapat" } });
  close.addEventListener("click", () => {
    box.hidden = true;
  });
  const cta = demo
    ? actionButton("Örnek Ürünü Analiz Et →", () => {
        rememberSelection(demo.id);
        box.hidden = true;
        navigate(VIEW_ID);
      }, "btn-profit shrink-0")
    : null;
  box.replaceChildren(
    el("div", { class: "flex flex-col gap-3 rounded-xl border border-profit-200 bg-profit-50 p-4 sm:flex-row sm:items-center" }, [
      el("span", { class: "text-2xl", text: "🧪", attrs: { "aria-hidden": "true" } }),
      el("div", { class: "min-w-0 flex-1" }, [
        el("p", { class: "text-sm font-semibold text-profit-900", text: "Örnek veriler hazır" }),
        el("p", { class: "mt-0.5 text-sm text-profit-800", text: message }),
      ]),
      cta,
      close,
    ]),
  );
  box.hidden = false;
}

/** Tek tıkla örnek ürün, rakip ve yorum ekler; ardından listeleri yeniler. Analiz hakkı düşmez. */
export async function seedDemo(button) {
  if (state.seeding) return;
  state.seeding = true;
  setBusy(button, true, "Örnek veriler yükleniyor...");
  try {
    const result = await api.post("/api/reports/seed-demo");
    window.dispatchEvent(new CustomEvent(PRODUCTS_CHANGED_EVENT, { detail: { source: "demo" } }));
    await loadProducts({ quiet: true });
    const demo = pickDemoProduct(result);
    const fromView = button?.closest("[data-view]")?.dataset.view;
    toast(result.message, result.created_count ? "success" : "info", { timeoutMs: 9000 });

    if (fromView === VIEW_ID) {
      if (demo) rememberSelection(demo.id);
      await showView();
      $("analysis-run").focus({ preventScroll: true });
    } else {
      showOverviewDemoNotice(result.message, demo);
    }
  } catch (error) {
    if (!error.handled) toast(error.message, "error");
  } finally {
    state.seeding = false;
    setBusy(button, false);
  }
}

// --- Kayıt ---

registerView(VIEW_ID, {
  onShow: () => showView(),
});

document.addEventListener("click", (event) => {
  const button = event.target instanceof Element ? event.target.closest("[data-demo-seed]") : null;
  if (button && button.dataset.busy !== "1") seedDemo(button);
});

$("analysis-run")?.addEventListener("click", () => runAnalysis());
$("analysis-product")?.addEventListener("change", (event) => {
  const id = Number(event.target.value);
  if (!id || id === state.selectedId || state.running) return;
  state.selectedId = id;
  rememberSelection(id);
  renderProductInfo();
  loadLatestReport(id);
});

window.addEventListener(PRODUCTS_CHANGED_EVENT, () => {
  state.loaded = false;
});
window.addEventListener(QUOTA_CHANGED_EVENT, () => {
  if (state.loaded) renderProductInfo();
});
