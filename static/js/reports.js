/**
 * Pantalla Reportes: catálogo, vista previa, descarga (Excel con openpyxl,
 * PDF con reportlab, ambos generados en el servidor) y envío por correo.
 */
(function () {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const NUMERIC = new Set(["int", "money", "pct"]);
  const ICONS = {
    stock: '<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><path d="M3.3 7L12 12l8.7-5"/><path d="M12 22V12"/>',
    reposicion: '<path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
    precios: '<path d="M20.6 13.4l-7.2 7.2a2 2 0 0 1-2.8 0L2 12V2h10l8.6 8.6a2 2 0 0 1 0 2.8z"/><path d="M7 7h.01"/>',
    kardex: '<path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/>',
  };

  let catalog = null;
  let current = null;   // clave del reporte elegido
  let loadToken = 0;

  const flash = (el, text, kind) => { el.innerHTML = text ? `<div class="flash flash-${kind}">${esc(text)}</div>` : ""; };

  function params() {
    const spec = catalog.reports.find(r => r.key === current);
    const p = new URLSearchParams();
    if (spec && spec.dated) {
      if ($("pv-from").value) p.set("desde", $("pv-from").value);
      if ($("pv-to").value) p.set("hasta", $("pv-to").value);
    }
    return p;
  }

  function renderCatalog() {
    $("report-list").innerHTML = catalog.reports.map(r => `
      <button type="button" class="report-card" data-key="${r.key}">
        <span class="report-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">${ICONS[r.key] || ""}</svg></span>
        <span class="report-name">${esc(r.title)}</span>
        <span class="report-desc">${esc(r.description)}</span>
        <span class="report-formats">Excel · PDF · correo</span>
      </button>`).join("");
    document.querySelectorAll(".report-card").forEach(b => b.addEventListener("click", () => select(b.dataset.key)));
  }

  function select(key) {
    current = key;
    document.querySelectorAll(".report-card").forEach(b => b.classList.toggle("is-selected", b.dataset.key === key));
    const spec = catalog.reports.find(r => r.key === key);
    $("pv-dates").hidden = !spec.dated;
    document.querySelectorAll("#preview-card [data-format], #pv-send").forEach(b => { b.disabled = false; });
    const url = new URL(location.href);
    url.searchParams.set("r", key);
    history.replaceState(null, "", url);
    loadPreview();
  }

  async function loadPreview() {
    const token = ++loadToken;
    flash($("pv-message"), "", "");
    $("pv-table").innerHTML = '<p class="empty">Generando…</p>';
    const res = await fetch(`/api/reports/${current}?${params()}`);
    const data = await res.json().catch(() => ({}));
    if (token !== loadToken) return;
    if (!res.ok) {
      $("pv-table").innerHTML = "";
      $("pv-totals").hidden = true;
      flash($("pv-message"), data.error || `Error ${res.status}`, "error");
      return;
    }
    $("pv-title").textContent = data.title;
    $("pv-subtitle").textContent = `${data.subtitle} · ${data.count.toLocaleString("es-PE")} filas`;

    const totals = [];
    if (data.total) totals.push(`<span>${esc(data.total.label)} total: <b>${esc(data.total.value)}</b></span>`);
    if (data.summary) data.summary.forEach(s => totals.push(`<span>${esc(s.label)}: <b>${s.value.toLocaleString("es-PE")}</b></span>`));
    $("pv-totals").innerHTML = totals.join("");
    $("pv-totals").hidden = !totals.length;

    if (!data.rows.length) { $("pv-table").innerHTML = '<p class="empty">Sin datos para este reporte</p>'; return; }
    const head = data.columns.map(c => `<th class="${NUMERIC.has(c.type) ? "num" : ""}">${esc(c.label)}</th>`).join("");
    const body = data.rows.map(r => `<tr>${data.columns.map(c => {
      let cls = NUMERIC.has(c.type) ? "num" : "";
      if (c.key === "position" || c.key === "status") cls += " tag-" + String(r[c.key]).toLowerCase().replace(/\s+/g, "-").normalize("NFD").replace(/[̀-ͯ]/g, "");
      return `<td class="${cls}">${esc(r[c.key])}</td>`;
    }).join("")}</tr>`).join("");
    const more = data.count > data.rows.length
      ? `<p class="report-more">Se muestran ${data.rows.length} de ${data.count.toLocaleString("es-PE")} filas. El archivo descargado trae todas.</p>` : "";
    $("pv-table").innerHTML = `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>${more}`;
  }

  function download(format) {
    location.href = `/api/reports/${current}.${format}?${params()}`;
  }

  function openSend() {
    const spec = catalog.reports.find(r => r.key === current);
    $("sm-report").textContent = `Reporte: ${spec.title}`;
    $("sm-to").value = $("sm-to").value || catalog.defaultEmail || "";
    $("sm-smtp").hidden = catalog.emailEnabled;
    $("sm-submit").disabled = !catalog.emailEnabled;
    flash($("sm-message"), "", "");
    $("send-modal").showModal();
  }

  async function submitSend(ev) {
    ev.preventDefault();
    const payload = { to: $("sm-to").value, format: $("sm-format").value };
    params().forEach((v, k) => { payload[k] = v; });
    $("sm-submit").disabled = true;
    flash($("sm-message"), "Enviando…", "success");
    try {
      const res = await fetch(`/api/reports/${current}/send`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `Error ${res.status}`);
      $("send-modal").close();
      flash($("pv-message"), data.message, "success");
    } catch (err) {
      flash($("sm-message"), err.message, "error");
    } finally {
      $("sm-submit").disabled = !catalog.emailEnabled;
    }
  }

  async function init() {
    try {
      catalog = await fetchJSON("/api/reports");
    } catch (err) {
      $("report-list").innerHTML = `<p class="empty">${esc(err.message)}</p>`;
      return;
    }
    const today = new Date();
    const from = new Date(today);
    from.setDate(from.getDate() - 30);
    $("pv-from").value = localDateISO(from);
    $("pv-to").value = localDateISO(today);
    renderCatalog();

    document.querySelectorAll("#preview-card [data-format]").forEach(b => b.addEventListener("click", () => download(b.dataset.format)));
    $("pv-send").addEventListener("click", openSend);
    $("pv-from").addEventListener("change", loadPreview);
    $("pv-to").addEventListener("change", loadPreview);
    $("send-form").addEventListener("submit", submitSend);
    $("sm-cancel").addEventListener("click", () => $("send-modal").close());

    const wanted = new URLSearchParams(location.search).get("r");
    select(catalog.reports.some(r => r.key === wanted) ? wanted : catalog.reports[0].key);
  }

  init();
})();
