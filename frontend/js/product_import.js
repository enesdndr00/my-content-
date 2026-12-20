// Excel'den toplu ürün ekleme penceresi. Dosyayı sunucu doğrular ve geçerli satırları kaydeder.

import { api } from "./api.js";
import { el, setBusy, toast } from "./ui.js";

const MAX_FILE_BYTES = 300_000;
const IMPORT_TIMEOUT_MS = 60_000;
const TEMPLATE_HEADER = [
  "Ürün Adı", "Pazaryeri", "Stok Kodu", "Kategori", "Alış Maliyeti", "Satış Fiyatı", "KDV Oranı",
  "Komisyon Oranı", "Kargo Gideri", "Paketleme Gideri", "Kampanya İndirimi", "Reklam Gideri",
  "İade Oranı", "İade Başına Gider",
].join(";");
// Türkçe Excel'in UTF-8 dosyayı doğru açması için başa BOM eklenir.
const TEMPLATE_EXAMPLE = "Çelik Termos 750 ml;Trendyol;TRM-750;Mutfak;150,00;349,90;20;18;35;5;;;;";

const $ = (id) => document.getElementById(id);
let onImported = () => {};

function showFileError(message) {
  const box = $("import-file-error");
  box.textContent = message ?? "";
  box.hidden = !message;
}

function renderResult(result) {
  const box = $("import-result");
  if (!result) {
    box.replaceChildren();
    return;
  }
  const summary = el("p", {
    class: "text-sm font-semibold text-slate-900",
    text: `${result.created} ürün eklendi · ${result.skipped.length} satır atlandı · ${result.errors.length} satır hatalı`,
  });
  const nodes = [summary];
  const issueList = (title, items, tone) =>
    items.length
      ? el("div", { class: "mt-3" }, [
          el("p", { class: `text-xs font-semibold uppercase tracking-wide ${tone}`, text: title }),
          el(
            "ul",
            { class: "mt-1 max-h-48 space-y-1 overflow-y-auto text-sm text-slate-700" },
            items.map((item) =>
              el("li", {}, [
                el("span", { class: "font-medium", text: `Satır ${item.line}` }),
                item.name ? el("span", { text: ` · ${item.name}` }) : null,
                el("span", { class: "block text-xs text-slate-500", text: item.message }),
              ]),
            ),
          ),
        ])
      : null;
  nodes.push(issueList("Atlanan satırlar", result.skipped, "text-slate-500"));
  nodes.push(issueList("Hatalı satırlar (düzeltip tekrar yükleyin)", result.errors, "text-coral-700"));
  box.replaceChildren(...nodes.filter(Boolean));
}

function downloadTemplate() {
  const blob = new Blob([`\uFEFF${TEMPLATE_HEADER}\r\n${TEMPLATE_EXAMPLE}\r\n`], {
    type: "text/csv;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "fiyatradar-urun-sablonu.csv";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

function resetDialog() {
  $("import-file").value = "";
  showFileError("");
  renderResult(null);
}

async function submit() {
  const file = $("import-file").files?.[0];
  if (!file) {
    showFileError("Lütfen önce bir CSV dosyası seçin.");
    return;
  }
  if (file.size > MAX_FILE_BYTES) {
    showFileError("Dosya en fazla 300 KB olabilir. Ürünleri daha küçük parçalara bölün.");
    return;
  }
  showFileError("");
  renderResult(null);
  const button = $("import-submit");
  setBusy(button, true, "Ürünler ekleniyor...");
  try {
    const result = await api.post("/api/products/import", undefined, {
      rawBody: file,
      contentType: "text/csv; charset=utf-8",
      timeoutMs: IMPORT_TIMEOUT_MS,
    });
    renderResult(result);
    if (result.created) {
      toast(`${result.created} ürün eklendi.`, "success");
      onImported();
    }
  } catch (error) {
    if (!error.handled) showFileError(error.message);
  } finally {
    setBusy(button, false);
  }
}

/** Ürün ekranı bir kez çağırır. `onImported` yeni ürünler kaydedildiğinde çalışır. */
export function initProductImport({ onImported: handler }) {
  onImported = handler;
  const dialog = $("import-dialog");
  $("product-import").addEventListener("click", () => {
    if (dialog.open) return;
    resetDialog();
    dialog.showModal();
  });
  $("import-template").addEventListener("click", downloadTemplate);
  $("import-submit").addEventListener("click", submit);
  $("import-close").addEventListener("click", () => dialog.close());
  $("import-file").addEventListener("change", () => {
    const file = $("import-file").files?.[0];
    showFileError(file && file.size > MAX_FILE_BYTES ? "Dosya en fazla 300 KB olabilir." : "");
  });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}
