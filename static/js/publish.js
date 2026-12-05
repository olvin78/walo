/* =========================================================================
   IGUALO · Publicar / editar anuncio: mejoras sobre la lógica existente
   (las fotos, categorías y validación siguen en el script de la plantilla).
   ========================================================================= */
(function () {
  "use strict";
  var $ = function (s, c) { return (c || document).querySelector(s); };
  var $$ = function (s, c) { return Array.prototype.slice.call((c || document).querySelectorAll(s)); };
  var root = $("#px");
  if (!root) return;

  var CITIES = JSON.parse(($("#px-cities") || {}).textContent || "[]");
  var HINTS = JSON.parse(($("#px-price-hints") || {}).textContent || "{}");
  var title = $("#form-title"), desc = $("#form-description"), price = $("#form-price");
  var negotiable = $("#form-negotiable"), category = $("#form-category");
  var cityInput = $("#px-city"), cityQ = $("#px-city-q"), barrio = $("#form-location");
  var fmt = function (n) { return Number(n).toLocaleString("en-US", { maximumFractionDigits: 0 }); };
  var norm = function (t) { return (t || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); };

  /* ---------- Contadores ---------- */
  function counters() {
    $$("[data-px-counter]").forEach(function (c) {
      var el = document.getElementById(c.dataset.pxCounter); if (!el) return;
      var n = el.value.length, max = +c.dataset.max;
      c.textContent = c.dataset.pxCounter === "form-description" ? n + " caracteres" : n + "/" + max;
      c.classList.toggle("is-over", c.dataset.pxCounter === "form-title" && n > max);
    });
    var tt = $("[data-px-title-tip]");
    if (tt) {
      var n = title.value.trim().length;
      tt.textContent = n === 0 ? "Incluí marca, modelo y lo más importante." :
        n < 15 ? "Agregá un poco más de detalle (marca, modelo, capacidad…)." :
        n > 80 ? "Un poco largo: los títulos cortos se leen mejor." : "¡Buen título! 👍";
      tt.classList.toggle("is-ok", n >= 15 && n <= 80);
    }
    var dt = $("[data-px-desc-tip]");
    if (dt) {
      var d = desc.value.trim().length;
      dt.textContent = d >= 80 ? "¡Bien detallado! 👍" : "Mínimo recomendado: 80 caracteres (te faltan " + (80 - d) + ").";
      dt.classList.toggle("is-ok", d >= 80);
    }
  }

  /* ---------- Rango de precio de la categoría ---------- */
  function priceHint() {
    var box = $("[data-px-price-hint]"); if (!box) return;
    var h = HINTS[category.value];
    if (!h || negotiable.checked) { box.hidden = true; return; }
    var catName = (category.options[category.selectedIndex] || {}).text || "esta categoría";
    var txt = "En " + catName.replace(/^\S+\s/, "") + " la mayoría publica entre C$ " + fmt(h.low) + " y C$ " + fmt(h.high) + ".";
    var v = parseFloat(price.value);
    if (v > 0) {
      if (v < h.low * 0.6) txt += " Tu precio está muy por debajo: revisalo.";
      else if (v > h.high * 1.6) txt += " Tu precio está alto para la categoría.";
      else txt += " Tu precio está dentro de lo habitual.";
    }
    $("span", box).textContent = txt;
    box.hidden = false;
  }

  /* ---------- Municipio (buscador) ---------- */
  var list = $(".px-combo-list"), active = -1, shown = [];
  function renderCities() {
    var q = norm(cityQ.value.trim());
    // Primero los municipios cuyo nombre coincide; después los del departamento
    var rank = function (c) { var n = norm(c.name); return n === q ? 0 : n.indexOf(q) === 0 ? 1 : n.indexOf(q) !== -1 ? 2 : 3; };
    shown = (q ? CITIES.filter(function (c) { return norm(c.name + " " + c.dept).indexOf(q) !== -1; })
                     .sort(function (a, b) { return rank(a) - rank(b); }) : CITIES).slice(0, 40);
    active = shown.length ? 0 : -1;
    list.innerHTML = shown.length ? shown.map(function (c, i) {
      return '<li role="option" data-i="' + i + '" class="' + (i === 0 ? "is-active" : "") + '"><b>' + escapeHtml(c.name) + "</b><small>" + escapeHtml(c.dept) + "</small></li>";
    }).join("") : '<li class="px-combo-empty">No encontramos ese municipio</li>';
    list.hidden = false;
  }
  function pickCity(c) {
    cityInput.value = c.id; cityQ.value = c.name + ", " + c.dept; list.hidden = true;
    cityQ.classList.add("is-set"); refresh();
  }
  function escapeHtml(s) { return String(s).replace(/[&<>"']/g, function (ch) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]; }); }
  if (cityQ) {
    if (cityInput.value) cityQ.classList.add("is-set");
    cityQ.addEventListener("focus", function () { cityQ.select(); renderCities(); });
    cityQ.addEventListener("input", function () { cityInput.value = ""; cityQ.classList.remove("is-set"); renderCities(); refresh(); });
    cityQ.addEventListener("keydown", function (e) {
      if (list.hidden) return;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        active = Math.max(0, Math.min(shown.length - 1, active + (e.key === "ArrowDown" ? 1 : -1)));
        $$("li", list).forEach(function (li, i) { li.classList.toggle("is-active", i === active); if (i === active) li.scrollIntoView({ block: "nearest" }); });
      } else if (e.key === "Enter") { e.preventDefault(); if (shown[active]) pickCity(shown[active]); }
      else if (e.key === "Escape") list.hidden = true;
    });
    list.addEventListener("mousedown", function (e) { var li = e.target.closest("li[data-i]"); if (li) { e.preventDefault(); pickCity(shown[+li.dataset.i]); } });
    cityQ.addEventListener("blur", function () {
      setTimeout(function () { list.hidden = true; }, 120);
      // Si escribió el nombre exacto, elegirlo solo
      if (!cityInput.value) {
        var q = norm(cityQ.value.split(",")[0].trim());
        var exact = CITIES.filter(function (c) { return norm(c.name) === q; });
        if (exact.length === 1) pickCity(exact[0]);
      }
    });
  }

  /* ---------- Frases rápidas para la descripción ---------- */
  var snippets = $("[data-px-snippets]");
  if (snippets) snippets.addEventListener("click", function (e) {
    var b = e.target.closest("[data-snippet]"); if (!b) return;
    var t = b.dataset.snippet, v = desc.value;
    desc.value = v + (v && !/\n$/.test(v) ? "\n" : "") + t;
    desc.focus(); desc.setSelectionRange(desc.value.length, desc.value.length);
    desc.dispatchEvent(new Event("input"));
  });

  /* ---------- Fotos: arrastrar y soltar ---------- */
  var drop = $("[data-px-drop]"), fileInput = $("#image-input");
  if (drop && fileInput) {
    ["dragenter", "dragover"].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("is-drop"); }); });
    ["dragleave", "drop"].forEach(function (ev) { drop.addEventListener(ev, function () { drop.classList.remove("is-drop"); }); });
    drop.addEventListener("drop", function (e) {
      e.preventDefault();
      var files = Array.prototype.filter.call(e.dataTransfer.files || [], function (f) { return /^image\//.test(f.type); });
      if (!files.length) return;
      var dt = new DataTransfer(); files.forEach(function (f) { dt.items.add(f); });
      fileInput.files = dt.files;
      window.handleNewImages(fileInput);
    });
    var add = $(".add-slot", drop);
    if (add) add.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); } });
  }
  var lastCount = -1;  // -1: aún no se contó (no desplazar al cargar)
  var grid = document.getElementById("image-management-grid");
  var photoCount = function () { return typeof window.totalSlides === "function" ? window.totalSlides() : 0; };

  /* ---------- Vista previa extra y calidad ---------- */
  function refresh() {
    counters();
    priceHint();
    var n = photoCount();
    var pc = $("[data-px-photo-count]"); if (pc) { pc.textContent = n + "/10"; pc.classList.toggle("is-ok", n >= 3); }
    // Móvil: al añadir fotos, llevar el carrusel hasta la última
    if (grid && lastCount >= 0 && n > lastCount && window.matchMedia("(max-width: 639px)").matches) {
      setTimeout(function () { grid.scrollTo({ left: grid.scrollWidth, behavior: "smooth" }); }, 120);
    }
    lastCount = n;
    var empty = $("[data-px-pempty]"); if (empty) empty.hidden = n > 0;
    var pr = $("#preview-price"); if (pr && price.value) pr.textContent = fmt(price.value);
    var cond = $("input[name=condition]:checked"), badge = $("[data-px-pcond]");
    if (badge) { badge.hidden = !(cond && cond.value); badge.textContent = cond && cond.value === "new" ? "Nuevo" : "Usado"; }
    var loc = $("#preview-location");
    if (loc) {
      var cityName = cityInput.value && cityQ.value ? cityQ.value.split(",")[0] : "";
      loc.textContent = cityName || barrio.value.trim() || "Ubicación";
    }

    var checks = {
      photos: n >= 3,
      title: title.value.trim().length >= 15,
      category: !!category.value,
      price: negotiable.checked || parseFloat(price.value) > 0,
      desc: desc.value.trim().length >= 80,
      city: !!cityInput.value
    };
    var ok = 0;
    Object.keys(checks).forEach(function (k) {
      var li = $('[data-check="' + k + '"]'); if (li) li.classList.toggle("is-ok", checks[k]);
      if (checks[k]) ok++;
    });
    var pct = Math.round(ok / 6 * 100);
    $("[data-px-score]").textContent = pct + "%";
    var ring = $("[data-px-ring]"); if (ring) ring.style.strokeDashoffset = String(119.4 * (1 - pct / 100));
    var label = $("[data-px-score-label]");
    label.textContent = pct === 100 ? "¡Anuncio excelente!" : pct >= 67 ? "¡Casi listo!" : n === 0 ? "Empezá por las fotos" : "Completá los detalles";
    root.classList.toggle("is-complete", pct === 100);
  }

  // Engancharse a las funciones existentes de la plantilla
  ["updateStudioPreview", "updatePublishScore", "renderImageGrid", "updatePreviewCarousel"].forEach(function (name) {
    var orig = window[name];
    if (typeof orig !== "function") return;
    window[name] = function () { var r = orig.apply(this, arguments); try { refresh(); } catch (e) {} return r; };
  });
  [title, desc, price, barrio].forEach(function (el) { if (el) el.addEventListener("input", refresh); });
  $$("input[name=condition]").forEach(function (r) { r.addEventListener("change", refresh); });
  if (category) category.addEventListener("change", refresh);
  if (negotiable) negotiable.addEventListener("change", refresh);
  // Al quitar fotos existentes/pendientes, la plantilla oculta nodos: observarlos
  if (grid && window.MutationObserver) new MutationObserver(function () { refresh(); }).observe(grid, { childList: true, subtree: true, attributes: true, attributeFilter: ["style"] });

  /* ---------- Vista previa en móvil ---------- */
  var aside = $("[data-px-aside]");
  $$("[data-px-preview-open]").forEach(function (b) { b.addEventListener("click", function () { aside.classList.add("is-open"); document.documentElement.style.overflow = "hidden"; }); });
  $$("[data-px-preview-close]").forEach(function (b) { b.addEventListener("click", function () { aside.classList.remove("is-open"); document.documentElement.style.overflow = ""; }); });
  if (aside) aside.addEventListener("click", function (e) { if (e.target === aside) { aside.classList.remove("is-open"); document.documentElement.style.overflow = ""; } });

  refresh();
  setTimeout(refresh, 300);
})();

/* =========================================================================
   Ordenar fotos arrastrando (ratón y táctil). La primera es la portada.
   Envía el orden al servidor en 'image_order' (e:main, e:<id>, p:<i>, n:<j>).
   ========================================================================= */
(function () {
  "use strict";
  var grid = document.getElementById("image-management-grid");
  var orderInput = document.getElementById("px-image-order");
  if (!grid || !orderInput) return;
  var keyOfFile = new WeakMap(), seq = 0, orderKeys = [];

  function newFiles() { try { return selectedFiles; } catch (e) { return []; } } // variable global de la plantilla
  function fileKey(f) { if (!keyOfFile.has(f)) keyOfFile.set(f, "f" + (++seq)); return keyOfFile.get(f); }
  function info(slot) {
    if (slot.classList.contains("add-slot") || slot.style.display === "none") return null;
    if (slot.dataset.imageId) return { key: "e:" + slot.dataset.imageId, token: "e:" + slot.dataset.imageId };
    if (slot.dataset.pendingIndex != null) return { key: "p:" + slot.dataset.pendingIndex, token: "p:" + slot.dataset.pendingIndex };
    var x = slot.querySelector("[onclick]");
    var m = x && (x.getAttribute("onclick") || "").match(/removeImage\((\d+)\)/);
    if (m) { var f = newFiles()[+m[1]]; if (f) return { key: fileKey(f), token: "n:" + m[1], file: f }; }
    return null;
  }
  function slots() { return Array.prototype.filter.call(grid.querySelectorAll(".image-slot"), function (s) { return !!info(s); }); }

  function applyOrder() {
    var list = slots(), add = grid.querySelector(".add-slot");
    var rank = {};
    list.forEach(function (s, i) { var k = info(s).key, r = orderKeys.indexOf(k); rank[k] = r < 0 ? 1e6 + i : r; });
    list.sort(function (a, b) { return rank[info(a).key] - rank[info(b).key]; });
    list.forEach(function (s) { grid.insertBefore(s, add); });
    orderKeys = list.map(function (s) { return info(s).key; });
    orderInput.value = list.map(function (s) { return info(s).token; }).join(",");
    rebuildPreview(list);
  }
  window.pxOrderedNewFiles = function () {  // para el borrador: fotos nuevas en el orden visual
    return slots().map(function (s) { return info(s).file; }).filter(Boolean);
  };

  var previewTimer = null;
  function rebuildPreview(list) {
    var car = document.getElementById("preview-carousel"); if (!car) return;
    var srcs = list.map(function (s) { var im = s.querySelector("img"); return im ? im.getAttribute("src") : ""; });
    if (srcs.some(function (x) { return !x; })) { clearTimeout(previewTimer); previewTimer = setTimeout(function () { rebuildPreview(slots()); }, 150); return; }
    var current = Array.prototype.map.call(car.querySelectorAll("img"), function (im) { return im.getAttribute("src"); });
    if (current.join("|") === srcs.join("|")) return;
    car.innerHTML = "";
    srcs.forEach(function (src) { var im = document.createElement("img"); im.src = src; im.alt = ""; im.style.cssText = "width:100%;height:100%;flex-shrink:0;object-fit:cover;"; car.appendChild(im); });
    if (typeof window.goToSlide === "function") window.goToSlide(0);
  }

  // Reaplicar el orden cada vez que la plantilla repinta la galería o la vista previa
  ["renderImageGrid", "updatePreviewCarousel", "removeExistingImage", "removePendingImage"].forEach(function (name) {
    var orig = window[name];
    if (typeof orig !== "function") return;
    window[name] = function () { var r = orig.apply(this, arguments); try { applyOrder(); } catch (e) {} return r; };
  });

  /* ---------- Arrastrar ---------- */
  var drag = null;
  grid.addEventListener("dragstart", function (e) { e.preventDefault(); }); // sin arrastre nativo de imágenes
  function begin(slot, x, y) {
    var r = slot.getBoundingClientRect();
    var ghost = slot.cloneNode(true);
    ghost.className = "image-slot px-drag-ghost";
    ghost.style.width = r.width + "px"; ghost.style.height = r.height + "px";
    document.body.appendChild(ghost);
    drag = { slot: slot, ghost: ghost, dx: x - r.left, dy: y - r.top };
    slot.classList.add("is-dragging");
    grid.classList.add("is-sorting");
    if (navigator.vibrate) navigator.vibrate(20);
    moveTo(x, y);
  }
  function moveTo(x, y) {
    if (!drag) return;
    drag.ghost.style.transform = "translate(" + (x - drag.dx) + "px," + (y - drag.dy) + "px) rotate(3deg) scale(1.05)";
    drag.ghost.style.visibility = "hidden";
    var el = document.elementFromPoint(x, y);
    drag.ghost.style.visibility = "";
    var t = el && el.closest && el.closest(".image-slot");
    if (t && t !== drag.slot && grid.contains(t) && info(t)) {
      var all = slots(), from = all.indexOf(drag.slot), to = all.indexOf(t);
      grid.insertBefore(drag.slot, from < to ? t.nextSibling : t);
    }
    // Carrusel horizontal (móvil): desplazar al acercarse a los bordes
    if (grid.scrollWidth > grid.clientWidth) {
      var gr = grid.getBoundingClientRect();
      if (x < gr.left + 40) grid.scrollLeft -= 10; else if (x > gr.right - 40) grid.scrollLeft += 10;
    }
  }
  function finish() {
    if (!drag) return;
    drag.ghost.remove();
    drag.slot.classList.remove("is-dragging");
    grid.classList.remove("is-sorting");
    drag = null;
    orderKeys = slots().map(function (s) { return info(s).key; });
    applyOrder();
    orderInput.dispatchEvent(new Event("change", { bubbles: true }));  // guarda el borrador
  }
  function draggableSlot(target) {
    if (target.closest("[onclick]") && !target.closest(".add-slot") && target.closest(".image-slot > div[onclick]")) return null; // botón ×
    var s = target.closest(".image-slot");
    return s && grid.contains(s) && info(s) ? s : null;
  }

  // Ratón
  var press = null;
  grid.addEventListener("pointerdown", function (e) {
    if (e.pointerType !== "mouse" || e.button !== 0) return;
    var s = draggableSlot(e.target); if (!s) return;
    press = { slot: s, x: e.clientX, y: e.clientY };
  });
  window.addEventListener("pointermove", function (e) {
    if (e.pointerType !== "mouse") return;
    if (press && !drag && Math.hypot(e.clientX - press.x, e.clientY - press.y) > 5) begin(press.slot, e.clientX, e.clientY);
    if (drag) { e.preventDefault(); moveTo(e.clientX, e.clientY); }
  });
  window.addEventListener("pointerup", function (e) { if (e.pointerType === "mouse") { press = null; finish(); } });

  // Táctil: mantener pulsado y arrastrar (un deslizamiento rápido sigue moviendo el carrusel)
  var hold = null;
  grid.addEventListener("touchstart", function (e) {
    var s = draggableSlot(e.target); if (!s || e.touches.length > 1) return;
    var t = e.touches[0];
    hold = { slot: s, x: t.clientX, y: t.clientY, timer: setTimeout(function () { if (hold) begin(hold.slot, hold.x, hold.y); }, 260) };
  }, { passive: true });
  grid.addEventListener("touchmove", function (e) {
    var t = e.touches[0];
    if (drag) { e.preventDefault(); moveTo(t.clientX, t.clientY); return; }
    if (hold && Math.hypot(t.clientX - hold.x, t.clientY - hold.y) > 8) { clearTimeout(hold.timer); hold = null; }
  }, { passive: false });
  ["touchend", "touchcancel"].forEach(function (ev) {
    grid.addEventListener(ev, function () { if (hold) { clearTimeout(hold.timer); hold = null; } finish(); });
  });
  grid.addEventListener("contextmenu", function (e) { if (drag || hold) e.preventDefault(); });

  applyOrder();
})();

/* =========================================================================
   Borrador automático: si recargás o cerrás la página, no se pierde nada.
   - Textos y opciones -> localStorage
   - Fotos nuevas      -> IndexedDB (permite guardar archivos)
   ========================================================================= */
(function () {
  "use strict";
  var root = document.getElementById("px");
  var form = document.getElementById("publish-form");
  if (!root || !form) return;
  var KEY = root.dataset.draftKey;
  var serverState = root.dataset.serverState === "1";   // el servidor ya devolvió los datos (error al enviar)
  var banner = document.querySelector("[data-px-draft]");
  var fileInput = document.getElementById("image-input");
  var restoring = false, saveTimer = null, suppress = false;

  /* ---------- IndexedDB para las fotos ---------- */
  function idb() {
    return new Promise(function (resolve, reject) {
      if (!window.indexedDB) return reject();
      var req = indexedDB.open("igualo_drafts", 1);
      req.onupgradeneeded = function () { req.result.createObjectStore("photos"); };
      req.onsuccess = function () { resolve(req.result); };
      req.onerror = function () { reject(req.error); };
    });
  }
  function idbDo(mode, fn) {
    return idb().then(function (db) {
      return new Promise(function (resolve, reject) {
        var tx = db.transaction("photos", mode), store = tx.objectStore("photos");
        var r = fn(store);
        tx.oncomplete = function () { resolve(r && r.result); };
        tx.onerror = function () { reject(tx.error); };
      });
    });
  }
  var savePhotos = function (files) { return idbDo("readwrite", function (st) { return st.put(files, KEY); }).catch(function () {}); };
  var loadPhotos = function () { return idbDo("readonly", function (st) { return st.get(KEY); }).catch(function () { return null; }); };
  var dropPhotos = function () { return idbDo("readwrite", function (st) { return st.delete(KEY); }).catch(function () {}); };

  /* ---------- Leer / escribir el formulario ---------- */
  var val = function (id) { var el = document.getElementById(id); return el ? el.value : ""; };
  function collect() {
    var cond = form.querySelector("input[name=condition]:checked");
    return {
      v: 1, t: Date.now(),
      title: val("form-title"), price: val("form-price"),
      negotiable: document.getElementById("form-negotiable").checked,
      category: val("form-category"), subcategory: val("form-subcategory"),
      condition: cond ? cond.value : "",
      city: val("px-city"), cityLabel: val("px-city-q"), barrio: val("form-location"),
      description: val("form-description"),
      payments: Array.prototype.map.call(form.querySelectorAll("input[name=payment_methods]:checked"), function (c) { return c.value; })
    };
  }
  function hasContent(d) {
    return !!(d && (d.title || d.price || d.description || d.category || (d.photos || 0) > 0));
  }
  function save() {
    if (restoring || suppress) return;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(function () {
      var d = collect();
      var files = typeof window.pxOrderedNewFiles === "function" ? window.pxOrderedNewFiles()
                : (fileInput && fileInput.files ? Array.prototype.slice.call(fileInput.files) : []);
      d.photos = files.length;
      try { if (hasContent(d)) localStorage.setItem(KEY, JSON.stringify(d)); else localStorage.removeItem(KEY); } catch (e) {}
      savePhotos(files);
    }, 400);
  }
  function clearDraft() {
    suppress = true;
    clearTimeout(saveTimer);
    try { localStorage.removeItem(KEY); } catch (e) {}
    return dropPhotos();
  }

  function restore(d, files) {
    restoring = true;
    var set = function (id, v) { var el = document.getElementById(id); if (el && v != null) el.value = v; };
    set("form-title", d.title);
    set("form-description", d.description);
    set("form-location", d.barrio);
    var neg = document.getElementById("form-negotiable");
    neg.checked = !!d.negotiable;
    if (!d.negotiable) set("form-price", d.price);
    if (d.category && typeof window.selectCategory === "function") {
      window.selectCategory(d.category);
      if (typeof window.closeCategoryModal === "function") window.closeCategoryModal();
    }
    var cond = form.querySelector('input[name=condition][value="' + (d.condition || "") + '"]');
    if (cond) cond.checked = true;
    if (d.city) { set("px-city", d.city); set("px-city-q", d.cityLabel); document.getElementById("px-city-q").classList.add("is-set"); }
    if (Array.isArray(d.payments)) {
      form.querySelectorAll("input[name=payment_methods]").forEach(function (c) { c.checked = d.payments.indexOf(c.value) !== -1; });
    }
    if (files && files.length && fileInput && typeof window.handleNewImages === "function") {
      var dt = new DataTransfer();
      files.forEach(function (f) { dt.items.add(f); });
      fileInput.files = dt.files;
      window.handleNewImages(fileInput);
    }
    if (typeof window.updateStudioPreview === "function") window.updateStudioPreview();
    ["form-title", "form-description", "form-price"].forEach(function (id) { var el = document.getElementById(id); if (el) el.dispatchEvent(new Event("input")); });
    // La subcategoría va al final: su lista se genera a partir de la categoría
    if (d.category && d.subcategory && typeof window.selectSubcategory === "function") {
      if (typeof window.renderCustomSubcategories === "function") window.renderCustomSubcategories();
      window.selectSubcategory(d.subcategory);
      if (typeof window.closeSubcategoryModal === "function") window.closeSubcategoryModal();
    }
    restoring = false;
    if (banner) { banner.hidden = false; if (window.lucide) window.lucide.createIcons(); }
  }

  /* ---------- Arranque ---------- */
  var stored = null;
  try { stored = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) {}
  if (!serverState && stored && hasContent(stored)) {
    loadPhotos().then(function (files) {
      // Esperar a que la plantilla termine de inicializar categorías y vista previa
      setTimeout(function () { restore(stored, Array.isArray(files) ? files : []); }, 80);
    });
  } else if (serverState) {
    // El servidor ya repintó el formulario con lo enviado: el borrador antiguo sobra
    clearDraft();
  }

  // Guardar en cada cambio
  form.addEventListener("input", save);
  form.addEventListener("change", save);
  ["renderImageGrid", "selectCategory", "selectSubcategory"].forEach(function (name) {
    var orig = window[name];
    if (typeof orig !== "function") return;
    window[name] = function () { var r = orig.apply(this, arguments); save(); return r; };
  });
  document.addEventListener("click", function (e) { if (e.target.closest(".px-combo-list li")) setTimeout(save, 50); });
  window.addEventListener("pagehide", function () { if (!restoring && !suppress) { clearTimeout(saveTimer); var d = collect(); d.photos = fileInput && fileInput.files ? fileInput.files.length : 0; try { if (hasContent(d)) localStorage.setItem(KEY, JSON.stringify(d)); } catch (e) {} } });

  // Publicar: se borra el borrador (si el servidor devuelve un error, repinta los datos igual)
  form.addEventListener("submit", function (e) {
    if (e.defaultPrevented) return;   // la validación lo frenó: el borrador se queda
    clearDraft();
  });
  // Cancelar / descartar
  var cancel = form.querySelector(".px-actions a.px-btn-ghost");
  if (cancel) cancel.addEventListener("click", function () { clearDraft(); });
  // "Empezar de cero" pide confirmación dentro del mismo aviso
  var discard = document.querySelector("[data-px-draft-discard]");
  if (discard && banner) {
    discard.addEventListener("click", function () {
      banner.classList.add("is-asking");
      var yes = banner.querySelector("[data-px-draft-yes]"); if (yes) yes.focus();
    });
    banner.querySelector("[data-px-draft-no]").addEventListener("click", function () { banner.classList.remove("is-asking"); discard.focus(); });
    banner.querySelector("[data-px-draft-yes]").addEventListener("click", function () {
      this.disabled = true;
      clearDraft().then(function () { window.location.reload(); });
    });
    banner.addEventListener("keydown", function (e) { if (e.key === "Escape") banner.classList.remove("is-asking"); });
  }
})();
