/**
 * Gestor de stock (inventario): tabla de stock con filtros, alta y edición
 * de productos, registro de movimientos y kardex por producto.
 */
(function () {
  const fmtInt = n => Number(n).toLocaleString("es-PE");
  const fmtMoney = n => "S/ " + Number(n).toLocaleString("es-PE", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const $ = id => document.getElementById(id);

  const REASONS = {
    SALIDA: ["Venta mostrador", "Venta obra", "Devolución a proveedor", "Consumo interno"],
    AJUSTE: ["Merma", "Producto dañado", "Diferencia de conteo", "Inventario inicial"],
  };
  const TYPE_TAG = {
    ENTRADA: '<span class="tag tag-green">Entrada</span>',
    SALIDA: '<span class="tag tag-red">Salida</span>',
    AJUSTE: '<span class="tag tag-gray">Ajuste</span>',
  };
  const STATUS = {
    SIN_STOCK: { tag: '<span class="tag tag-red">Sin stock</span>', order: 0 },
    CRITICO: { tag: '<span class="tag tag-red">Crítico</span>', order: 1 },
    BAJO: { tag: '<span class="tag tag-amber">Bajo</span>', order: 2 },
    OK: { tag: '<span class="tag tag-green">OK</span>', order: 3 },
  };

  const els = {
    tabs: document.querySelectorAll("#type-tabs .tab"),
    form: $("move-form"),
    product: $("f-product"),
    productList: $("product-list"),
    qty: $("f-qty"),
    qtyLabel: $("qty-label"),
    supplierField: $("supplier-field"),
    supplier: $("f-supplier"),
    reason: $("f-reason"),
    reasonLabel: $("reason-label"),
    reasonList: $("reason-list"),
    submit: $("btn-register"),
    message: $("form-message"),
    kardexTitle: $("kardex-title"),
    kardexWrap: $("kardex-wrap"),
    exportBtn: $("btn-export-kardex"),
    kFrom: $("k-from"),
    kTo: $("k-to"),
    stockWrap: $("stock-wrap"),
    search: $("s-search"),
    category: $("s-category"),
    status: $("s-status"),
    inactive: $("s-inactive"),
    count: $("s-count"),
  };

  let type = "ENTRADA";
  let products = [];      // todos, incluidos inactivos
  let categories = [];
  let current = null;     // producto seleccionado (respuesta del kardex)
  let movements = [];
  let totalMovements = 0;

  const label = p => `${p.code} · ${p.name}`;
  const active = () => products.filter(p => p.active);

  function flash(container, text, kind) {
    container.innerHTML = text ? `<div class="flash flash-${kind}">${esc(text)}</div>` : "";
  }
  const showMessage = (text, kind) => flash(els.message, text, kind);

  async function sendJSON(url, method, payload) {
    const res = await fetch(url, {
      method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.error || `Error ${res.status}`);
    return body;
  }

  function formatDateTime(iso) {
    if (!iso) return "—";
    const [d, t] = iso.split("T");
    return `${d.split("-").reverse().join("/")}${t ? " " + t.slice(0, 5) : ""}`;
  }

  // ---------------------------------------------------------------------
  // Tabla de stock
  // ---------------------------------------------------------------------

  function renderKpis() {
    const list = active();
    const value = list.reduce((s, p) => s + p.stockValue, 0);
    const low = list.filter(p => p.status !== "OK").length;
    const zero = list.filter(p => p.stock === 0).length;
    $("k-products").textContent = fmtInt(list.length);
    $("k-products-sub").textContent = `en ${new Set(list.map(p => p.categoryId)).size} categorías`;
    $("k-value").textContent = fmtMoney(value);
    $("k-value-sub").textContent = `${fmtInt(list.reduce((s, p) => s + p.stock, 0))} unidades en almacén`;
    $("k-low").textContent = fmtInt(low);
    $("k-zero").textContent = fmtInt(zero);
  }

  function filteredProducts() {
    const term = els.search.value.trim().toLowerCase();
    const cat = els.category.value;
    const st = els.status.value;
    return products
      .filter(p => els.inactive.checked || p.active)
      .filter(p => !term || p.code.toLowerCase().includes(term) || p.name.toLowerCase().includes(term))
      .filter(p => !cat || String(p.categoryId) === cat)
      .filter(p => !st || (st === "ALERTA" ? p.status !== "OK" : p.status === st))
      .sort((a, b) => (STATUS[a.status].order - STATUS[b.status].order) || a.code.localeCompare(b.code));
  }

  function renderStock() {
    const rows = filteredProducts();
    els.count.textContent = `${fmtInt(rows.length)} de ${fmtInt(active().length)} productos`;
    if (!rows.length) {
      renderEmpty(els.stockWrap, products.length ? "Ningún producto coincide con los filtros"
        : "Aún no hay productos. Crea uno con “+ Nuevo producto” o ejecuta seed_inventory.py");
      return;
    }
    els.stockWrap.innerHTML = `<table><thead><tr>
        <th>Código</th><th>Producto</th><th>Categoría</th><th class="num">Stock</th><th class="num">Mínimo</th>
        <th>Estado</th><th class="num">Costo</th><th class="num">Precio</th><th class="num">Valor</th>
        <th>Último movimiento</th><th></th>
      </tr></thead><tbody>${rows.map(p => `<tr data-id="${p.id}" class="${current && current.id === p.id ? "is-selected" : ""}${p.active ? "" : " is-inactive"}">
        <td>${esc(p.code)}</td>
        <td>${esc(p.name)}${p.priceCode ? ' <span class="tag tag-gray" title="Se compara con los precios de la competencia">precios</span>' : ""}</td>
        <td>${esc(p.category)}</td>
        <td class="num">${fmtInt(p.stock)} <span class="unit">${esc(p.unit)}</span></td>
        <td class="num">${fmtInt(p.minStock)}</td>
        <td>${STATUS[p.status].tag}${p.active ? "" : ' <span class="tag tag-gray">Inactivo</span>'}</td>
        <td class="num">${fmtMoney(p.cost)}</td>
        <td class="num">${fmtMoney(p.salePrice)}</td>
        <td class="num">${fmtMoney(p.stockValue)}</td>
        <td>${formatDateTime(p.lastMovement)}</td>
        <td class="row-actions">
          <button type="button" class="link-btn" data-action="kardex">Kardex</button>
          <button type="button" class="link-btn" data-action="edit">Editar</button>
        </td></tr>`).join("")}</tbody></table>`;
  }

  els.stockWrap.addEventListener("click", e => {
    const tr = e.target.closest("tr[data-id]");
    if (!tr) return;
    const p = products.find(x => x.id === Number(tr.dataset.id));
    if (!p) return;
    if (e.target.dataset.action === "edit") { openProductModal(p); return; }
    selectProduct(p, e.target.dataset.action === "kardex" ? "kardex-card" : "move-card");
  });
  [els.search, els.category, els.status, els.inactive].forEach(el =>
    el.addEventListener(el.tagName === "INPUT" && el.type === "search" ? "input" : "change", renderStock));

  $("btn-export-stock").addEventListener("click", () => {
    const ws = XLSX.utils.json_to_sheet(filteredProducts().map(p => ({
      "Código": p.code, "Producto": p.name, "Categoría": p.category, "Unidad": p.unit,
      "Stock": p.stock, "Mínimo": p.minStock, "Estado": p.status.replace("_", " "),
      "Costo": p.cost, "Precio de venta": p.salePrice, "Valor a costo": p.stockValue,
      "Activo": p.active ? "Sí" : "No", "Último movimiento": formatDateTime(p.lastMovement),
    })));
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, "Stock");
    XLSX.writeFile(wb, `stock_${localDateISO()}.xlsx`);
  });

  async function loadProducts() {
    products = await fetchJSON("/api/inventory/products?all=1");
    els.productList.innerHTML = active().map(p => `<option value="${esc(label(p))}">`).join("");
    renderKpis();
    renderStock();
  }

  // ---------------------------------------------------------------------
  // Movimientos
  // ---------------------------------------------------------------------

  function setType(newType) {
    type = newType;
    els.tabs.forEach(t => t.classList.toggle("active", t.dataset.type === type));
    const isEntry = type === "ENTRADA";
    els.supplierField.style.visibility = isEntry ? "visible" : "hidden";
    els.reasonLabel.textContent = isEntry ? "Guía de remisión" : "Motivo";
    els.reason.required = type === "AJUSTE";
    els.reason.value = "";
    els.reason.placeholder = isEntry ? "Ej. T001-004512" : (type === "AJUSTE" ? "Obligatorio" : "Ej. Venta mostrador");
    els.reasonList.innerHTML = (REASONS[type] || []).map(r => `<option value="${esc(r)}">`).join("");
    els.qtyLabel.textContent = type === "AJUSTE" ? "Cantidad (+ suma / − resta)" : "Cantidad";
    els.qty.min = type === "AJUSTE" ? "" : "1";
    showMessage("", "");
    updatePreview();
  }

  function delta() {
    const q = parseInt(els.qty.value, 10);
    if (!Number.isFinite(q) || q === 0) return null;
    return type === "SALIDA" ? -Math.abs(q) : (type === "ENTRADA" ? Math.abs(q) : q);
  }

  function updateCards() {
    const set = (id, v) => { $(id).textContent = v; };
    if (!current) {
      ["st-current", "st-min", "st-after", "st-price"].forEach(id => set(id, "—"));
      ["st-unit", "st-alert", "st-after-sub", "st-cost"].forEach(id => set(id, " "));
      return;
    }
    set("st-current", fmtInt(current.stock));
    set("st-unit", current.unit);
    set("st-min", fmtInt(current.minStock));
    set("st-alert", current.openAlert ? `alerta desde ${formatDateTime(current.openAlert.createdAt)}` : "sin alerta");
    set("st-price", fmtMoney(current.salePrice));
    set("st-cost", "costo " + fmtMoney(current.cost));
    updatePreview();
  }

  function updatePreview() {
    const valueEl = $("st-after");
    const subEl = $("st-after-sub");
    valueEl.classList.remove("is-ok", "is-warn", "is-danger");
    const d = delta();
    if (!current || d === null) {
      valueEl.textContent = "—";
      subEl.textContent = " ";
      return;
    }
    const after = current.stock + d;
    valueEl.textContent = fmtInt(after);
    if (after < 0) {
      valueEl.classList.add("is-danger");
      subEl.textContent = "no hay stock suficiente";
    } else if (current.minStock > 0 && after <= current.minStock) {
      valueEl.classList.add("is-warn");
      subEl.textContent = "queda en o bajo el mínimo";
    } else {
      valueEl.classList.add("is-ok");
      subEl.textContent = "supera el mínimo";
    }
  }

  async function submitMovement(e) {
    e.preventDefault();
    if (!current) { showMessage("Elige un producto de la lista.", "error"); return; }
    const d = delta();
    if (d === null) { showMessage("Ingresa una cantidad distinta de cero.", "error"); return; }
    els.submit.disabled = true;
    try {
      const body = await sendJSON("/api/inventory/movements", "POST", {
        productId: current.id,
        type,
        quantity: type === "AJUSTE" ? d : Math.abs(d),
        supplierId: type === "ENTRADA" ? (els.supplier.value || null) : null,
        reason: els.reason.value,
      });
      let msg = `${type === "ENTRADA" ? "Entrada" : type === "SALIDA" ? "Salida" : "Ajuste"} registrada. Stock actual: ${fmtInt(body.product.stock)} ${body.product.unit}.`;
      if (body.alertOpened) msg += " Se generó una alerta de stock mínimo.";
      showMessage(msg, "success");
      els.qty.value = "";
      els.reason.value = "";
      await Promise.all([loadKardex(current.id), loadProducts()]);
    } catch (err) {
      showMessage(err.message, "error");
    } finally {
      els.submit.disabled = false;
    }
  }

  // ---------------------------------------------------------------------
  // Kardex
  // ---------------------------------------------------------------------

  function describe(m) {
    if (m.supplier && m.reason) return `${m.supplier} · ${m.reason}`;
    return m.supplier || m.reason || "";
  }

  function renderKardex() {
    els.exportBtn.disabled = !movements.length;
    if (!current) {
      els.kardexTitle.textContent = "Kardex";
      renderEmpty(els.kardexWrap, "Elige un producto de la tabla o del formulario para ver su kardex");
      return;
    }
    const shown = movements.length < totalMovements ? ` · últimos ${fmtInt(movements.length)} de ${fmtInt(totalMovements)}` : "";
    els.kardexTitle.textContent = `Kardex · ${current.code} · ${current.name}${shown}`;
    if (!movements.length) { renderEmpty(els.kardexWrap, "No hay movimientos en ese rango de fechas"); return; }
    let entries = 0, exits = 0;
    movements.forEach(m => { if (m.quantity > 0) entries += m.quantity; else exits -= m.quantity; });
    els.kardexWrap.innerHTML = `<p class="kardex-summary">Entradas: <b>+${fmtInt(entries)}</b> · Salidas: <b>−${fmtInt(exits)}</b> · ${fmtInt(movements.length)} movimientos en el rango</p>
      <table><thead><tr>
        <th>Fecha</th><th>Tipo</th><th class="num">Cantidad</th><th class="num">Stock resultante</th>
        <th>Proveedor / motivo</th><th>Usuario</th>
      </tr></thead><tbody>${movements.map(m => `<tr>
        <td>${formatDateTime(m.createdAt)}</td>
        <td>${TYPE_TAG[m.type] || esc(m.type)}</td>
        <td class="num">${m.quantity > 0 ? "+" : "−"}${fmtInt(Math.abs(m.quantity))}</td>
        <td class="num">${fmtInt(m.resultingStock)}</td>
        <td>${esc(describe(m))}</td>
        <td>${esc(m.user)}</td></tr>`).join("")}</tbody></table>`;
  }

  async function loadKardex(productId) {
    const params = new URLSearchParams();
    if (els.kFrom.value) params.set("desde", els.kFrom.value);
    if (els.kTo.value) params.set("hasta", els.kTo.value);
    const data = await fetchJSON(`/api/inventory/products/${productId}/kardex?${params}`);
    current = data.product;
    movements = data.movements;
    totalMovements = data.total;
    updateCards();
    renderKardex();
    renderStock();
  }

  function selectProduct(p, scrollTo) {
    els.product.value = label(p);
    showMessage("", "");
    loadKardex(p.id).then(() => {
      if (scrollTo) $(scrollTo).scrollIntoView({ behavior: "smooth", block: "start" });
    }).catch(err => showMessage(err.message, "error"));
  }

  function selectFromInput() {
    const text = els.product.value.trim();
    const p = active().find(x => label(x) === text)
      || active().find(x => x.code.toLowerCase() === text.toLowerCase());
    if (!p) {
      current = null;
      movements = [];
      updateCards();
      renderKardex();
      renderStock();
      return;
    }
    selectProduct(p);
  }

  els.exportBtn.addEventListener("click", () => {
    if (!current) return;
    const ws = XLSX.utils.json_to_sheet(movements.map(m => ({
      "Fecha": formatDateTime(m.createdAt), "Tipo": m.type, "Cantidad": m.quantity,
      "Stock resultante": m.resultingStock, "Proveedor / motivo": describe(m), "Usuario": m.user,
    })));
    const wb = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(wb, ws, "Kardex");
    XLSX.writeFile(wb, `kardex_${current.code}_${localDateISO()}.xlsx`);
  });
  [els.kFrom, els.kTo].forEach(el => el.addEventListener("change", () => {
    if (current) loadKardex(current.id).catch(err => showMessage(err.message, "error"));
  }));

  // ---------------------------------------------------------------------
  // Alta y edición de productos / proveedores
  // ---------------------------------------------------------------------

  const pm = {
    modal: $("product-modal"), form: $("product-form"), title: $("pm-title"),
    code: $("pm-code"), name: $("pm-name"), category: $("pm-category"), unit: $("pm-unit"),
    min: $("pm-min"), cost: $("pm-cost"), price: $("pm-price"), initial: $("pm-initial"),
    initialField: $("pm-initial-field"), priceCode: $("pm-pricecode"), active: $("pm-active"),
    activeField: $("pm-active-field"), hint: $("pm-hint"), message: $("pm-message"), save: $("pm-save"),
  };
  let editing = null;

  function openProductModal(p) {
    editing = p || null;
    pm.title.textContent = p ? `Editar ${p.code}` : "Nuevo producto";
    pm.code.value = p ? p.code : "";
    pm.code.disabled = !!p;
    pm.name.value = p ? p.name : "";
    pm.category.value = p ? String(p.categoryId) : (els.category.value || (categories[0] && String(categories[0].id)) || "");
    pm.unit.value = p ? p.unit : "unidad";
    pm.min.value = p ? p.minStock : 5;
    pm.cost.value = p ? p.cost : "";
    pm.price.value = p ? p.salePrice : "";
    pm.initial.value = 0;
    pm.initialField.style.display = p ? "none" : "";
    pm.priceCode.value = p ? (p.priceCode || "") : "";
    pm.active.checked = p ? p.active : true;
    pm.activeField.style.display = p ? "" : "none";
    pm.hint.textContent = p
      ? "El stock no se edita aquí: se cambia con una entrada, salida o ajuste, para que quede en el kardex."
      : "El stock inicial se registra en el kardex como un ajuste “Inventario inicial”.";
    flash(pm.message, "", "");
    pm.modal.showModal();
    (p ? pm.name : pm.code).focus();
  }

  pm.form.addEventListener("submit", async e => {
    e.preventDefault();
    const payload = {
      name: pm.name.value, categoryId: pm.category.value, unit: pm.unit.value,
      minStock: pm.min.value, cost: pm.cost.value, salePrice: pm.price.value, priceCode: pm.priceCode.value,
    };
    pm.save.disabled = true;
    try {
      let saved;
      if (editing) {
        saved = await sendJSON(`/api/inventory/products/${editing.id}`, "PUT", { ...payload, active: pm.active.checked });
      } else {
        saved = await sendJSON("/api/inventory/products", "POST", { ...payload, code: pm.code.value, initialStock: pm.initial.value });
      }
      pm.modal.close();
      await loadProducts();
      const fresh = products.find(x => x.id === saved.id);
      if (fresh && fresh.active) selectProduct(fresh);
      showMessage(`${editing ? "Producto actualizado" : "Producto creado"}: ${saved.code}.`, "success");
    } catch (err) {
      flash(pm.message, err.message, "error");
    } finally {
      pm.save.disabled = false;
    }
  });
  $("pm-cancel").addEventListener("click", () => pm.modal.close());
  $("btn-new-product").addEventListener("click", () => openProductModal(null));

  const sm = { modal: $("supplier-modal"), form: $("supplier-form"), message: $("sm-message") };
  $("btn-new-supplier").addEventListener("click", () => {
    sm.form.reset();
    flash(sm.message, "", "");
    sm.modal.showModal();
    $("sm-ruc").focus();
  });
  $("sm-cancel").addEventListener("click", () => sm.modal.close());
  sm.form.addEventListener("submit", async e => {
    e.preventDefault();
    try {
      const s = await sendJSON("/api/inventory/suppliers", "POST", {
        ruc: $("sm-ruc").value, name: $("sm-name").value, phone: $("sm-phone").value, email: $("sm-email").value,
      });
      els.supplier.insertAdjacentHTML("beforeend", `<option value="${s.id}">${esc(s.name)}</option>`);
      els.supplier.value = String(s.id);
      sm.modal.close();
    } catch (err) {
      flash(sm.message, err.message, "error");
    }
  });

  // ---------------------------------------------------------------------
  // Inicio
  // ---------------------------------------------------------------------

  els.tabs.forEach(t => t.addEventListener("click", () => setType(t.dataset.type)));
  els.product.addEventListener("change", selectFromInput);
  els.qty.addEventListener("input", updatePreview);
  els.form.addEventListener("submit", submitMovement);

  setType("ENTRADA");
  Promise.all([
    loadProducts(),
    fetchJSON("/api/inventory/categories").then(rows => {
      categories = rows;
      const opts = rows.map(c => `<option value="${c.id}">${esc(c.code)}</option>`).join("");
      els.category.insertAdjacentHTML("beforeend", opts);
      pm.category.innerHTML = opts;
    }),
    fetchJSON("/api/inventory/suppliers").then(rows => {
      els.supplier.insertAdjacentHTML("beforeend",
        rows.map(s => `<option value="${s.id}">${esc(s.name)}</option>`).join(""));
    }),
  ]).then(() => {
    const params = new URLSearchParams(location.search);
    const code = params.get("code");
    if (params.get("estado")) { els.status.value = params.get("estado"); renderStock(); }
    if (code) {
      const p = active().find(x => x.code.toLowerCase() === code.toLowerCase());
      if (p) selectProduct(p, "move-card");
    }
  }).catch(err => showMessage(err.message, "error"));
})();
