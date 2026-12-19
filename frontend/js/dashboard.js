// Genel Bakış ve Geçmiş Raporlar ekranları.

import { PRODUCTS_CHANGED_EVENT, REPORTS_CHANGED_EVENT, api, announceQuota } from "./api.js";
import { downloadReportCsv, openReport } from "./analysis_view.js";
import { navigate, registerView } from "./layout.js";
import { focusProduct } from "./products.js";
import { el, formatDate, formatMoney, formatPercent, setBusy, statusBadge, toast } from "./ui.js";

const SUMMARY_STALE_MS = 30_000;
const HISTORY_PAGE_SIZE = 20;

// --- Genel Bakış ---

let summaryLoadedAt = 0;
let summaryRequest = null;

function kpiCard({ label, value, hint, tone = "neutral", badge = null }) {
  const valueTone = { neutral: "text-navy-950", profit: "text-profit-700", danger: "text-coral-700" }[tone];
  const accent = { neutral: "bg-navy-500", profit: "bg-profit-500", danger: "bg-coral-500" }[tone];
  return el("div", { class: "card relative overflow-hidden p-5" }, [
    el("span", { class: `absolute inset-y-0 left-0 w-1 ${accent}`, attrs: { "aria-hidden": "true" } }),
    el("div", { class: "flex items-start justify-between gap-2" }, [
      el("p", { class: "text-sm font-medium text-slate-600", text: label }),
      badge,
    ]),
    el("p", { class: `mt-2 text-3xl font-bold tracking-tight ${valueTone}`, text: value }),
    el("p", { class: "mt-1 text-sm text-slate-500", text: hint }),
  ]);
}

function kpiSkeleton() {
  return el("div", { class: "card p-5", attrs: { "aria-hidden": "true" } }, [
    el("span", { class: "skeleton block h-4 w-28" }),
    el("span", { class: "skeleton mt-3 block h-8 w-20" }),
    el("span", { class: "skeleton mt-2 block h-4 w-36" }),
  ]);
}

function renderSummarySkeleton() {
  const kpis = document.getElementById("overview-kpis");
  kpis.setAttribute("aria-busy", "true");
  kpis.replaceChildren(...Array.from({ length: 4 }, kpiSkeleton));
  document.getElementById("overview-message").textContent = "Ürünleriniz değerlendiriliyor...";
}

function marginTone(value) {
  if (value === null || value === undefined) return "neutral";
  const number = Number(value);
  return number < 10 ? "danger" : "profit";
}

function renderKpis(summary) {
  const kpis = document.getElementById("overview-kpis");
  const alertTone = summary.critical_alert_count > 0 ? "danger" : summary.priced_product_count ? "profit" : "neutral";
  const lastAnalysis = summary.last_analysis_at ? `Son analiz: ${formatDate(summary.last_analysis_at)}` : "Henüz analiz yapılmadı";

  kpis.replaceChildren(
    kpiCard({
      label: "Toplam Ürün",
      value: String(summary.total_products),
      hint: !summary.total_products
        ? "Henüz ürün eklenmedi"
        : summary.unpriced_product_count
          ? `${summary.unpriced_product_count} ürünün satış fiyatı girilmemiş`
          : "Tüm ürünlerin fiyatı girilmiş",
    }),
    kpiCard({
      label: "Kritik Marj Uyarısı",
      value: String(summary.critical_alert_count),
      hint: summary.critical_alert_count
        ? `${summary.loss_count} ürün zarar ediyor, ${summary.critical_margin_count} ürün tehlike bölgesinde`
        : "Tehlike bölgesinde ürün yok",
      tone: alertTone,
      badge: summary.critical_alert_count ? el("span", { class: "badge-danger", text: "Dikkat" }) : null,
    }),
    kpiCard({
      label: "Ortalama Kâr Marjı",
      value: formatPercent(summary.average_margin_percent),
      hint: "Fiyatı girilmiş ürünlerin ortalaması",
      tone: marginTone(summary.average_margin_percent),
    }),
    kpiCard({
      label: "Kayıtlı Rapor",
      value: String(summary.report_count),
      hint: lastAnalysis,
    }),
  );
  kpis.removeAttribute("aria-busy");
}

function healthRow(label, count, total, barClass, textClass) {
  const pct = total ? Math.round((count / total) * 100) : 0;
  const bar = el("span", { class: `block h-full rounded-full ${barClass}` });
  bar.style.width = `${pct}%`;
  return el("div", {}, [
    el("div", { class: "flex items-center justify-between text-sm" }, [
      el("span", { class: "font-medium text-slate-700", text: label }),
      el("span", { class: `font-semibold ${textClass}`, text: `${count} ürün` }),
    ]),
    el(
      "span",
      {
        class: "mt-1.5 block h-2.5 overflow-hidden rounded-full bg-slate-100",
        attrs: { role: "img", "aria-label": `${label}: ${count} ürün, yüzde ${pct}` },
      },
      [bar],
    ),
  ]);
}

function renderHealth(summary) {
  const box = document.getElementById("overview-health");
  const priced = summary.priced_product_count;
  if (!priced) {
    box.replaceChildren(el("p", { class: "text-sm text-slate-500", text: "Satış fiyatı girilmiş ürün olduğunda dağılım burada görünür." }));
    return;
  }
  box.replaceChildren(
    healthRow("Kârlı Satış", summary.healthy_count, priced, "bg-profit-500", "text-profit-700"),
    healthRow("Kritik Marj (%10 altı)", summary.critical_margin_count, priced, "bg-coral-400", "text-coral-600"),
    healthRow("Zarar Ediyor", summary.loss_count, priced, "bg-coral-700", "text-coral-800"),
  );
}

function fixPriceButton(item) {
  const button = el("button", {
    class: "btn-secondary px-3 py-1.5 text-xs",
    text: "Fiyatı Düzenle",
    attrs: { type: "button", "aria-label": `${item.name} fiyatını kâr simülatöründe düzenle` },
  });
  button.addEventListener("click", () => focusProduct(item.product_id));
  return button;
}

function renderRisky(summary) {
  const box = document.getElementById("overview-risky");
  const items = summary.risky_products ?? [];
  if (!items.length) {
    box.replaceChildren(
      el("div", { class: "flex items-center gap-3 rounded-lg bg-profit-50 px-4 py-3 text-sm font-medium text-profit-800" }, [
        el("span", { text: "✅", attrs: { "aria-hidden": "true" } }),
        summary.priced_product_count
          ? "Tüm ürünleriniz güvenli kâr bölgesinde. Harika gidiyorsunuz!"
          : "Ürün eklediğinizde zarar riski taşıyanlar burada listelenir.",
      ]),
    );
    return;
  }

  const head = el("thead", { class: "bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500" }, [
    el("tr", {}, [
      el("th", { class: "whitespace-nowrap px-4 py-3", text: "Ürün", attrs: { scope: "col" } }),
      el("th", { class: "whitespace-nowrap px-4 py-3 text-right", text: "Satış Fiyatı", attrs: { scope: "col" } }),
      el("th", { class: "whitespace-nowrap px-4 py-3 text-right", text: "Net Kâr", attrs: { scope: "col" } }),
      el("th", { class: "whitespace-nowrap px-4 py-3", text: "Durum", attrs: { scope: "col" } }),
      el("th", { class: "whitespace-nowrap px-4 py-3 text-right", text: "Zarar Etmeme Sınırı", attrs: { scope: "col" } }),
      el("th", { class: "whitespace-nowrap px-4 py-3 text-right", text: "Önerilen En Düşük Fiyat", attrs: { scope: "col" } }),
      el("th", { class: "px-4 py-3", attrs: { scope: "col" } }, [el("span", { class: "sr-only", text: "İşlem" })]),
    ]),
  ]);
  const body = el("tbody", { class: "divide-y divide-slate-100" });
  for (const item of items) {
    const profitClass = Number(item.net_profit) < 0 ? "text-coral-700" : "text-slate-900";
    body.append(
      el("tr", { class: "align-middle" }, [
        el("th", { class: "max-w-[16rem] truncate px-4 py-3 text-left font-semibold text-slate-900", text: item.name, attrs: { scope: "row", title: item.name } }),
        el("td", { class: "whitespace-nowrap px-4 py-3 text-right tabular-nums", text: formatMoney(item.current_price) }),
        el("td", { class: `whitespace-nowrap px-4 py-3 text-right font-semibold tabular-nums ${profitClass}` }, [
          formatMoney(item.net_profit),
          el("span", { class: "ml-1 text-xs font-medium text-slate-500", text: `(${formatPercent(item.net_margin_percent)})` }),
        ]),
        el("td", { class: "whitespace-nowrap px-4 py-3" }, [statusBadge(item.profit_status, item.profit_status_label)]),
        el("td", { class: "whitespace-nowrap px-4 py-3 text-right font-semibold tabular-nums text-navy-900", text: formatMoney(item.breakeven_price) }),
        el("td", { class: "whitespace-nowrap px-4 py-3 text-right tabular-nums text-profit-700", text: formatMoney(item.min_recommended_price) }),
        el("td", { class: "whitespace-nowrap px-4 py-3 text-right" }, [fixPriceButton(item)]),
      ]),
    );
  }
  box.replaceChildren(
    // relative: gizli "İşlem" başlığı kaydırma kutusunun dışına taşıp sayfayı yatay genişletmesin.
    el("div", { class: "relative -mx-5 overflow-x-auto sm:mx-0 sm:rounded-lg sm:border sm:border-slate-200" }, [
      el("table", { class: "min-w-full text-sm" }, [head, body]),
    ]),
  );
}

function renderOverviewError(message) {
  const kpis = document.getElementById("overview-kpis");
  kpis.removeAttribute("aria-busy");
  const retry = el("button", { class: "btn-secondary", text: "Tekrar Dene", attrs: { type: "button" } });
  retry.addEventListener("click", () => loadSummary({ force: true }));
  kpis.replaceChildren(
    el("div", { class: "card col-span-full flex flex-col items-start gap-3 border-coral-200 bg-coral-50 p-5 sm:flex-row sm:items-center sm:justify-between" }, [
      el("p", { class: "text-sm font-medium text-coral-800", text: `Genel bakış yüklenemedi. ${message}` }),
      retry,
    ]),
  );
  document.getElementById("overview-message").textContent = "";
  // Eski rakamlar güncelmiş gibi görünmesin.
  document.getElementById("overview-content").hidden = true;
  document.getElementById("overview-empty").hidden = true;
}

function renderSummary(summary) {
  const empty = document.getElementById("overview-empty");
  const content = document.getElementById("overview-content");
  document.getElementById("overview-message").textContent = summary.message;
  renderKpis(summary);
  empty.hidden = summary.total_products > 0;
  content.hidden = summary.total_products === 0;
  if (summary.total_products > 0) {
    renderHealth(summary);
    renderRisky(summary);
  }
}

async function loadSummary({ force = false } = {}) {
  if (summaryRequest) return summaryRequest;
  if (!force && Date.now() - summaryLoadedAt < SUMMARY_STALE_MS) return null;
  if (!summaryLoadedAt || force) renderSummarySkeleton();
  summaryRequest = api
    .get("/api/reports/dashboard-summary")
    .then((summary) => {
      summaryLoadedAt = Date.now();
      renderSummary(summary);
      announceQuota(summary.quota);
    })
    .catch((error) => {
      if (!error.handled) renderOverviewError(error.message);
    })
    .finally(() => {
      summaryRequest = null;
    });
  return summaryRequest;
}

// --- Geçmiş Raporlar ---

const reportHistory = { items: [], total: 0, loading: false, loaded: false };

function historyRow(item) {
  const csvButton = el("button", {
    class: "btn-secondary px-3 py-1.5 text-xs",
    text: "CSV İndir",
    attrs: { type: "button", "aria-label": `${item.product_name} raporunu CSV olarak indir` },
  });
  csvButton.addEventListener("click", () => downloadReportCsv(item.report_id, csvButton));
  const openButton = el("button", {
    class: "btn-primary px-3 py-1.5 text-xs",
    text: "Raporu Aç",
    attrs: { type: "button", "aria-label": `${item.product_name} raporunu aç` },
  });
  openButton.addEventListener("click", () => openReport(item.report_id));
  const ratio = item.complaint_review_ratio_pct;
  return el("tr", { class: "align-middle" }, [
    el("td", { class: "whitespace-nowrap px-4 py-3 text-slate-600", text: formatDate(item.created_at) }),
    el("th", { class: "max-w-[14rem] truncate px-4 py-3 text-left font-semibold text-slate-900", text: item.product_name, attrs: { scope: "row", title: item.product_name } }),
    el("td", { class: "whitespace-nowrap px-4 py-3 text-right tabular-nums", text: formatMoney(item.current_price) }),
    el("td", { class: "whitespace-nowrap px-4 py-3" }, [
      item.profit_status ? statusBadge(item.profit_status, `${item.profit_status_label} · ${formatPercent(item.net_margin_percent)}`) : el("span", { class: "text-slate-400", text: "—" }),
    ]),
    el("td", { class: "px-4 py-3 text-slate-700", text: item.strategy_label ?? "—" }),
    el("td", { class: "whitespace-nowrap px-4 py-3 text-right tabular-nums", text: String(item.competitor_count) }),
    el("td", { class: "whitespace-nowrap px-4 py-3 text-right tabular-nums", text: ratio === null || ratio === undefined ? "—" : formatPercent(ratio) }),
    el("td", { class: "whitespace-nowrap px-4 py-3 text-right" }, [
      el("div", { class: "flex justify-end gap-2" }, [openButton, csvButton]),
    ]),
  ]);
}

function renderHistory() {
  const box = document.getElementById("history-list");
  const more = document.getElementById("history-more");
  const count = document.getElementById("history-count");
  count.textContent = reportHistory.loaded ? `${reportHistory.total} rapor` : "";

  if (reportHistory.loaded && !reportHistory.items.length) {
    const cta = el("button", { class: "btn-primary", text: "Rakip & Yorum Analizine Git", attrs: { type: "button" } });
    cta.addEventListener("click", () => navigate("rakip-analizi"));
    box.replaceChildren(
      el("div", { class: "flex flex-col items-center gap-3 px-6 py-14 text-center" }, [
        el("span", { class: "grid h-12 w-12 place-items-center rounded-full bg-navy-50 text-xl", text: "🗂️", attrs: { "aria-hidden": "true" } }),
        el("p", { class: "text-base font-semibold text-slate-900", text: "Henüz kayıtlı raporunuz yok" }),
        el("p", { class: "max-w-md text-sm text-slate-600", text: "Bir ürününüz için pazar analizi başlattığınızda sonuçlar burada tarih sırasıyla saklanır." }),
        cta,
      ]),
    );
    more.hidden = true;
    return;
  }

  const head = el("thead", { class: "bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500" }, [
    el("tr", {}, [
      ["Tarih", ""], ["Ürün", ""], ["Satış Fiyatı", "text-right"], ["Kâr Durumu", ""],
      ["Önerilen Strateji", ""], ["Rakip", "text-right"], ["Şikâyet Oranı", "text-right"], ["", ""],
    ].map(([text, cls]) => el("th", { class: `whitespace-nowrap px-4 py-3 ${cls}`, text, attrs: { scope: "col" } }))),
  ]);
  const body = el("tbody", { class: "divide-y divide-slate-100" }, reportHistory.items.map(historyRow));
  box.replaceChildren(
    el("div", { class: "overflow-x-auto" }, [el("table", { class: "min-w-full text-sm" }, [head, body])]),
  );
  more.hidden = reportHistory.items.length >= reportHistory.total;
}

function renderHistorySkeleton() {
  document.getElementById("history-list").replaceChildren(
    el("div", { class: "space-y-3 p-5", attrs: { "aria-hidden": "true" } },
      Array.from({ length: 5 }, () => el("span", { class: "skeleton block h-10 w-full" }))),
  );
}

async function loadHistory({ append = false } = {}) {
  if (reportHistory.loading) return;
  reportHistory.loading = true;
  const more = document.getElementById("history-more");
  const box = document.getElementById("history-list");
  box.setAttribute("aria-busy", "true");
  if (append) setBusy(more, true, "Yükleniyor...");
  else renderHistorySkeleton();

  const offset = append ? reportHistory.items.length : 0;
  try {
    const page = await api.get(`/api/reports/history?limit=${HISTORY_PAGE_SIZE}&offset=${offset}`);
    reportHistory.items = append ? [...reportHistory.items, ...page.items] : page.items;
    reportHistory.total = page.total;
    reportHistory.loaded = true;
    renderHistory();
  } catch (error) {
    if (error.handled) return;
    if (append) {
      toast(error.message, "error");
    } else {
      const retry = el("button", { class: "btn-secondary", text: "Tekrar Dene", attrs: { type: "button" } });
      retry.addEventListener("click", () => loadHistory());
      box.replaceChildren(
        el("div", { class: "flex flex-col items-start gap-3 p-5 sm:flex-row sm:items-center sm:justify-between" }, [
          el("p", { class: "text-sm font-medium text-coral-800", text: `Raporlar yüklenemedi. ${error.message}` }),
          retry,
        ]),
      );
    }
  } finally {
    reportHistory.loading = false;
    box.removeAttribute("aria-busy");
    setBusy(more, false);
  }
}

// --- Kayıt ---

registerView("genel-bakis", {
  onShow: ({ firstVisit }) => loadSummary({ force: firstVisit }),
});

registerView("gecmis-raporlar", {
  onShow: () => loadHistory(),
});

const overviewVisible = () => document.querySelector('[data-view="genel-bakis"]')?.hidden === false;

window.addEventListener(PRODUCTS_CHANGED_EVENT, () => {
  summaryLoadedAt = 0;
  // Örnek veri Genel Bakış'tan yüklendiyse rakamlar hemen yenilenir.
  if (overviewVisible()) loadSummary({ force: true });
});
window.addEventListener(REPORTS_CHANGED_EVENT, () => {
  summaryLoadedAt = 0;
});

document.getElementById("overview-refresh")?.addEventListener("click", () => loadSummary({ force: true }));
document.getElementById("history-more")?.addEventListener("click", () => loadHistory({ append: true }));
document.getElementById("overview-empty-cta")?.addEventListener("click", () => navigate("urunler"));
