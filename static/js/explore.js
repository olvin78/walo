/* IGUALO · Explorar: sugerencias del buscador, búsquedas recientes, filtros
   (panel en móvil), orden y "cargar más" automático. */
(function () {
  "use strict";
  var root = document.querySelector(".ex");
  if (!root) return;
  var EXPLORE = location.pathname;

  function esc(t) { var d = document.createElement("div"); d.textContent = t == null ? "" : String(t); return d.innerHTML; }
  function icons() { if (window.lucide) window.lucide.createIcons(); }

  /* ---------------- búsquedas recientes (solo en este dispositivo) ---------------- */
  var RKEY = "igualo_recent_searches";
  function recent() { try { return JSON.parse(localStorage.getItem(RKEY) || "[]"); } catch (e) { return []; } }
  function remember(q) {
    q = (q || "").trim(); if (!q) return;
    var r = recent().filter(function (x) { return x.toLowerCase() !== q.toLowerCase(); });
    r.unshift(q);
    try { localStorage.setItem(RKEY, JSON.stringify(r.slice(0, 6))); } catch (e) {}
  }
  var current = new URLSearchParams(location.search).get("q");
  if (current) remember(current);

  /* ---------------- sugerencias ---------------- */
  var form = root.querySelector("[data-ex-search]");
  var input = root.querySelector("[data-ex-q]");
  var box = root.querySelector("[data-ex-sug]");
  var url = root.getAttribute("data-suggest-url");
  var timer = null, emptyTimer = null, ctrl = null, items = [], active = -1, lastQ = null;

  function setOpen(on) { box.hidden = !on; input.setAttribute("aria-expanded", on ? "true" : "false"); form.classList.toggle("is-open", on); }
  function paintActive() {
    items.forEach(function (el, i) { el.classList.toggle("is-on", i === active); });
    if (active >= 0) { input.setAttribute("aria-activedescendant", items[active].id); items[active].scrollIntoView({ block: "nearest" }); }
    else input.removeAttribute("aria-activedescendant");
  }
  function render(html) {
    box.innerHTML = html;
    items = Array.prototype.slice.call(box.querySelectorAll("[data-sug]"));
    items.forEach(function (el, i) { el.id = "exSugItem" + i; });
    active = -1; setOpen(!!html); icons();
  }
  function showRecent() {
    var r = recent();
    if (!r.length) { render(""); return; }
    render('<div class="ex-sug-h"><span>Búsquedas recientes</span><button type="button" data-sug-clear>Borrar</button></div>' +
      r.map(function (q) {
        return '<a class="ex-sug-row" role="option" data-sug href="' + EXPLORE + "?q=" + encodeURIComponent(q) + '"><i data-lucide="history"></i><span>' + esc(q) + "</span></a>";
      }).join(""));
  }
  function fetchSug(q) {
    if (ctrl) ctrl.abort();
    ctrl = window.AbortController ? new AbortController() : null;
    fetch(url + "?q=" + encodeURIComponent(q), { signal: ctrl ? ctrl.signal : undefined, credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (input.value.trim() !== q) return;
        var html = '<a class="ex-sug-row ex-sug-q" role="option" data-sug href="' + EXPLORE + "?q=" + encodeURIComponent(q) + '"><i data-lucide="search"></i><span>Buscar <b>“' + esc(q) + '”</b></span><i data-lucide="corner-down-left" class="ex-sug-enter"></i></a>';
        if (d.categories.length) {
          html += '<div class="ex-sug-h"><span>Categorías</span></div>' + d.categories.map(function (c) {
            return '<a class="ex-sug-row" role="option" data-sug href="' + esc(c.url) + '"><span class="ex-sug-emoji">' + esc(c.icon) + "</span><span>" + esc(c.label) +
              (c.sub ? ' <small>en ' + esc(c.sub) + "</small>" : "") + "</span></a>";
          }).join("");
        }
        if (d.listings.length) {
          html += '<div class="ex-sug-h"><span>Anuncios</span></div>' + d.listings.map(function (l) {
            return '<a class="ex-sug-row ex-sug-item" role="option" data-sug href="' + esc(l.url) + '">' +
              (l.thumb ? '<img src="' + esc(l.thumb) + '" alt="" loading="lazy">' : '<span class="ex-sug-ph">' + esc(l.icon) + "</span>") +
              '<span class="ex-sug-txt"><b>' + esc(l.title) + "</b><small>" + esc(l.price) + (l.place ? " · " + esc(l.place) : "") + "</small></span></a>";
          }).join("");
        }
        render(html);
      })
      .catch(function () {});
  }
  function onInput() {
    var q = input.value.trim();
    if (q === lastQ) return; lastQ = q;
    clearTimeout(timer);
    if (q.length < 2) { showRecent(); return; }
    timer = setTimeout(function () { fetchSug(q); }, 160);
  }
  if (input && box) {
    input.addEventListener("input", onInput);
    // Al borrar lo buscado vuelven todos los anuncios (con una pausa, por si va a escribir otra cosa)
    input.addEventListener("input", function () {
      clearTimeout(emptyTimer);
      if (!input.value.trim() && new URLSearchParams(location.search).get("q")) emptyTimer = setTimeout(showAll, 500);
    });
    input.addEventListener("focus", function () { lastQ = null; onInput(); });
    input.addEventListener("keydown", function (e) {
      if (box.hidden || !items.length) return;
      if (e.key === "ArrowDown") { e.preventDefault(); active = (active + 1) % items.length; paintActive(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); active = (active - 1 + items.length) % items.length; paintActive(); }
      else if (e.key === "Enter" && active >= 0) { e.preventDefault(); location.href = items[active].href; }
      else if (e.key === "Escape") { setOpen(false); }
    });
    box.addEventListener("mousedown", function (e) { if (e.target.closest("[data-sug-clear]")) e.preventDefault(); });
    box.addEventListener("click", function (e) {
      if (e.target.closest("[data-sug-clear]")) { try { localStorage.removeItem(RKEY); } catch (er) {} render(""); input.focus(); }
    });
    document.addEventListener("click", function (e) { if (!form.contains(e.target)) setOpen(false); });
    form.addEventListener("submit", function (e) {
      if (!input.value.trim()) { e.preventDefault(); setOpen(false); showAll(); return; }
      remember(input.value);
    });
    form.addEventListener("click", function (e) {
      var scopeBtn = e.target.closest("[data-ex-scope-clear]");
      if (!scopeBtn) return;
      var h = form.querySelector("[data-ex-scope]"); if (h) h.remove();
      scopeBtn.remove(); input.focus();
    });
  }

  /* ---------------- filas deslizables (categorías y subcategorías) ----------------
     En ordenador: flechas, rueda del ratón y arrastrar. En móvil: deslizar con el dedo. */
  function wireScroller(row) {
    var wrap = document.createElement("div");
    wrap.className = "ex-scroller";
    row.parentNode.insertBefore(wrap, row);
    wrap.appendChild(row);
    var prev = document.createElement("button"), next = document.createElement("button");
    prev.type = next.type = "button";
    prev.className = "ex-scroll-btn is-prev"; next.className = "ex-scroll-btn is-next";
    prev.setAttribute("aria-label", "Ver anteriores"); next.setAttribute("aria-label", "Ver más");
    prev.innerHTML = '<i data-lucide="chevron-left"></i>'; next.innerHTML = '<i data-lucide="chevron-right"></i>';
    wrap.appendChild(prev); wrap.appendChild(next);

    function sync() {
      var max = row.scrollWidth - row.clientWidth;
      wrap.classList.toggle("can-prev", row.scrollLeft > 4);
      wrap.classList.toggle("can-next", row.scrollLeft < max - 4);
    }
    function by(dir) { row.scrollBy({ left: dir * row.clientWidth * 0.7, behavior: "smooth" }); }
    prev.addEventListener("click", function () { by(-1); });
    next.addEventListener("click", function () { by(1); });
    row.addEventListener("scroll", sync, { passive: true });
    window.addEventListener("resize", sync);

    // Rueda del ratón vertical → desplazamiento horizontal (solo si hay algo que deslizar)
    row.addEventListener("wheel", function (e) {
      if (row.scrollWidth <= row.clientWidth || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
      var max = row.scrollWidth - row.clientWidth;
      if ((e.deltaY < 0 && row.scrollLeft <= 0) || (e.deltaY > 0 && row.scrollLeft >= max)) return; // deja seguir la página
      e.preventDefault();
      row.scrollLeft += e.deltaY;
    }, { passive: false });

    // Arrastrar con el ratón (sin romper los clics en los chips)
    var down = false, startX = 0, startLeft = 0, moved = false;
    row.addEventListener("pointerdown", function (e) {
      if (e.pointerType !== "mouse" || e.button !== 0) return;
      down = true; moved = false; startX = e.clientX; startLeft = row.scrollLeft;
    });
    window.addEventListener("pointermove", function (e) {
      if (!down) return;
      var dx = e.clientX - startX;
      if (Math.abs(dx) > 5) { moved = true; row.classList.add("is-dragging"); }
      if (moved) row.scrollLeft = startLeft - dx;
    });
    window.addEventListener("pointerup", function () { down = false; setTimeout(function () { row.classList.remove("is-dragging"); }, 0); });
    row.addEventListener("click", function (e) { if (moved) { e.preventDefault(); e.stopPropagation(); moved = false; } }, true);
    row.addEventListener("dragstart", function (e) { e.preventDefault(); });

    sync();
    setTimeout(sync, 300);
  }
  root.querySelectorAll("[data-ex-scroll]").forEach(wireScroller);
  icons();

  /* ---------------- categoría activa visible ---------------- */
  var on = root.querySelector(".ex-cat.is-on");
  if (on && on.parentNode.scrollWidth > on.parentNode.clientWidth) {
    on.parentNode.scrollLeft = on.offsetLeft - on.parentNode.clientWidth / 2 + on.offsetWidth / 2;
    on.parentNode.dispatchEvent(new Event("scroll"));
  }

  /* ---------------- filtros ---------------- */
  var fform = root.querySelector("[data-ex-filters]");
  var sheet = root.querySelector("[data-ex-sheet]");
  var backdrop = root.querySelector(".ex-backdrop");
  var mobile = window.matchMedia("(max-width: 1023px)");

  var refreshRange = function () {};
  if (fform) {
    fform.addEventListener("submit", function (e) {
      e.preventDefault();
      // No mandar parámetros vacíos: URLs limpias y compartibles
      var p = new URLSearchParams();
      new FormData(fform).forEach(function (v, k) { if (v) p.append(k, v); });
      closeSheet();
      go(EXPLORE + (p.toString() ? "?" + p : ""));
    });
    fform.addEventListener("change", function (e) {
      if (mobile.matches) return; // en móvil se aplica con "Ver resultados"
      if (e.target.name === "min_price" || e.target.name === "max_price") return;
      fform.requestSubmit();
    });
  }

  /* ---------------- deslizador de precio (dos puntos) ---------------- */
  var range = root.querySelector("[data-ex-range]");
  if (range && fform) {
    var steps = range.getAttribute("data-steps").split(",").map(Number);
    var last = steps.length - 1;            // posición "sin límite"
    var lo = range.querySelector("[data-ex-lo]"), hi = range.querySelector("[data-ex-hi]");
    var fill = range.querySelector("[data-ex-fill]"), out = range.querySelector("[data-ex-range-out]");
    var bars = range.querySelectorAll(".ex-hist i");
    var mn = fform.elements.min_price, mx = fform.elements.max_price;
    lo.max = hi.max = last;

    function fmt(v) { return "C$ " + Number(v).toLocaleString("en-US"); }
    function idxFloor(v) { var i = 0; while (i < last && steps[i + 1] <= v) i++; return i; }
    function idxCeil(v) { var i = 0; while (i < last && steps[i] < v) i++; return i; }
    function paint() {
      var a = +lo.value, b = +hi.value;
      fill.style.left = (a / last * 100) + "%";
      fill.style.right = (100 - b / last * 100) + "%";
      Array.prototype.forEach.call(bars, function (bar, i) { bar.classList.toggle("is-in", i >= a && i < Math.max(b, a + 1)); });
      var hasMin = mn.value !== "", hasMax = mx.value !== "";
      out.textContent = !hasMin && !hasMax ? "Cualquier precio"
        : hasMin && hasMax ? fmt(mn.value) + " – " + fmt(mx.value)
        : hasMin ? "Desde " + fmt(mn.value) : "Hasta " + fmt(mx.value);
    }
    function fromInputs() {
      lo.value = mn.value === "" ? 0 : idxFloor(+mn.value);
      hi.value = mx.value === "" ? last : Math.max(idxCeil(+mx.value), +lo.value);
      paint();
    }
    function fromSlider(e) {
      var a = +lo.value, b = +hi.value;
      if (a > b - 1 && b > 0) { if (e && e.target === lo) lo.value = a = b - 1; else hi.value = b = Math.min(last, a + 1); }
      mn.value = a <= 0 ? "" : steps[a];
      mx.value = b >= last ? "" : steps[b];
      // el punto que se mueve queda encima (para poder separarlos cuando se juntan)
      lo.style.zIndex = e && e.target === lo ? 3 : 2; hi.style.zIndex = e && e.target === lo ? 2 : 3;
      paint();
    }
    [lo, hi].forEach(function (r) {
      r.addEventListener("input", fromSlider);
      r.addEventListener("change", function (e) {
        e.stopPropagation();
        if (!mobile.matches) fform.requestSubmit();
      });
    });
    [mn, mx].forEach(function (inp) { inp.addEventListener("input", fromInputs); });
    fromInputs();
    refreshRange = fromInputs;
  }

  function openSheet() {
    sheet.classList.add("is-open"); backdrop.hidden = false;
    document.documentElement.style.overflow = "hidden";
    var first = sheet.querySelector("input, select, button"); if (first) first.focus({ preventScroll: true });
  }
  function closeSheet() {
    sheet.classList.remove("is-open"); backdrop.hidden = true;
    document.documentElement.style.overflow = "";
  }
  root.addEventListener("click", function (e) { if (e.target.closest("[data-ex-open]")) openSheet(); });
  root.querySelectorAll("[data-ex-close]").forEach(function (b) { b.addEventListener("click", closeSheet); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && sheet && sheet.classList.contains("is-open")) closeSheet(); });
  mobile.addEventListener && mobile.addEventListener("change", function () { if (!mobile.matches) closeSheet(); });

  /* ---------------- alerta de búsqueda («Avisarme») ---------------- */
  root.addEventListener("click", function (e) {
    var alertBtn = e.target.closest("[data-ex-alert]");
    if (!alertBtn) return;
    alertBtn.disabled = true;
    var body = new URLSearchParams(location.search);
    fetch(alertBtn.getAttribute("data-url"), { method: "POST", credentials: "same-origin", body: body,
      headers: { "X-CSRFToken": (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1] || "", "X-Requested-With": "XMLHttpRequest" } })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        alertBtn.disabled = false;
        if (d.ok) { alertBtn.classList.add("is-on"); alertBtn.querySelector("span").textContent = "Alerta activa"; }
        exToast(d.message || "No se pudo crear la alerta.");
      })
      .catch(function () { alertBtn.disabled = false; exToast("Sin conexión. Probá de nuevo."); });
  });
  function exToast(msg) {
    var t = document.querySelector(".ex-toast");
    if (!t) { t = document.createElement("div"); t.className = "ex-toast"; t.setAttribute("role", "status"); document.body.appendChild(t); }
    t.innerHTML = ""; t.appendChild(document.createTextNode(msg + " "));
    var a = document.createElement("a"); a.href = "/favoritos/#busquedas"; a.textContent = "Ver mis alertas"; t.appendChild(a);
    t.classList.add("is-on"); clearTimeout(t._h); t._h = setTimeout(function () { t.classList.remove("is-on"); }, 4200);
  }

  /* ---------------- orden ---------------- */
  root.addEventListener("change", function (e) {
    var sortSel = e.target.closest("[data-ex-sort]");
    if (!sortSel) return;
    var p = new URLSearchParams(location.search);
    p.delete("page");
    if (sortSel.value === "-created_at") p.delete("sort"); else p.set("sort", sortSel.value);
    var qs = p.toString();
    go(EXPLORE + (qs ? "?" + qs : ""));
  });

  /* ---------------- cargar más (automático al llegar al final) ---------------- */
  var grid, more, next, loading = false, io = null, version = 0;
  function loadMore() {
    if (loading || !next || !grid) return;
    var mine = version;
    loading = true; more.classList.add("is-loading");
    var base = root.getAttribute("data-base-qs");
    fetch(EXPLORE + "?" + (base ? base + "&" : "") + "page=" + next + "&partial=1", { credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" } })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (mine !== version) return; // cambiaron los filtros mientras cargaba
        var tmp = document.createElement("div"); tmp.innerHTML = d.html;
        Array.prototype.slice.call(tmp.children).forEach(function (c) { c.classList.add("ex-in"); grid.appendChild(c); });
        icons();
        next = d.has_next ? String(d.next_page) : "";
        var shownEl = more.querySelector("[data-ex-shown]");
        var barEl = more.querySelector("[data-ex-bar]");
        if (shownEl) shownEl.textContent = d.shown;
        if (barEl && d.total) barEl.style.width = Math.round(d.shown / d.total * 100) + "%";
        var link = more.querySelector("[data-ex-more-btn]");
        if (next) { if (link) link.href = "?" + (base ? base + "&" : "") + "page=" + next; }
        else { more.innerHTML = '<p class="ex-end">Viste todos los anuncios 🎉</p>'; if (io) io.disconnect(); }
      })
      .catch(function () { more.classList.add("is-error"); })
      .then(function () { if (mine !== version) return; loading = false; more.classList.remove("is-loading"); });
  }
  function wireMore() {
    version++; loading = false;
    if (io) { io.disconnect(); io = null; }
    grid = root.querySelector("[data-ex-grid]");
    more = root.querySelector("[data-ex-more]");
    next = root.getAttribute("data-next");
    if (!more) return;
    more.querySelector("[data-ex-more-btn]").addEventListener("click", function (e) { e.preventDefault(); loadMore(); });
    if ("IntersectionObserver" in window) {
      io = new IntersectionObserver(function (entries) { if (entries[0].isIntersecting) loadMore(); }, { rootMargin: "600px 0px" });
      io.observe(more);
    }
  }
  wireMore();

  /* ---------------- cambiar filtros sin recargar ----------------
     Se pide la página completa y se reemplaza lo que cambió; así el chat ✦ no se pierde.
     Si algo falla, navega de la forma normal. */
  var here = location.pathname + location.search, trip = 0;

  function apply(doc) {
    var fresh = doc.querySelector(".ex");
    // Los carruseles de la portada de Explorar son para quien llega; aquí se quiere la lista
    fresh.querySelectorAll(".ex-popular, .ex-railbox").forEach(function (n) { n.remove(); });
    root.setAttribute("data-base-qs", fresh.getAttribute("data-base-qs"));
    root.setAttribute("data-next", fresh.getAttribute("data-next"));
    root.querySelector(".ex-main").replaceWith(document.importNode(fresh.querySelector(".ex-main"), true));
    document.title = doc.title;

    // Categorías y subcategorías
    root.querySelector("[data-ex-cats]").innerHTML = fresh.querySelector("[data-ex-cats]").innerHTML;
    var subs = root.querySelector(".ex-subs"), freshSubs = fresh.querySelector(".ex-subs");
    if (subs) subs.closest(".ex-scroller").remove();
    if (freshSubs) {
      freshSubs = document.importNode(freshSubs, true);
      root.querySelector("[data-ex-cats]").closest(".hx-wrap").appendChild(freshSubs);
      wireScroller(freshSubs);
    }

    // Buscador
    if (document.activeElement !== input || !input.value) input.value = fresh.querySelector("[data-ex-q]").value; // no pisar lo que escribe
    form.querySelectorAll("[data-ex-scope], [data-ex-scope-clear]").forEach(function (n) { n.remove(); });
    var scope = fresh.querySelector("[data-ex-scope]"), scopeBtn = fresh.querySelector("[data-ex-scope-clear]");
    if (scope) form.prepend(document.importNode(scope, true));
    if (scopeBtn) input.after(document.importNode(scopeBtn, true));

    // Panel de filtros: se copian los valores, no los controles (conservan sus eventos y el chat)
    var nf = fresh.querySelector("[data-ex-filters]");
    fform.querySelectorAll(":scope > input[type=hidden]").forEach(function (n) { n.remove(); });
    nf.querySelectorAll(":scope > input[type=hidden]").forEach(function (n) { fform.prepend(document.importNode(n, true)); });
    Array.prototype.forEach.call(nf.elements, function (n) {
      if (!n.name || n.type === "hidden") return;
      if (n.type === "radio" || n.type === "checkbox") {
        fform.querySelector('[name="' + n.name + '"][value="' + n.value + '"]').checked = n.checked;
      } else fform.elements[n.name].value = n.value;
    });
    var bars = fform.querySelectorAll(".ex-hist i");
    nf.querySelectorAll(".ex-hist i").forEach(function (n, i) { if (bars[i]) bars[i].style.cssText = n.style.cssText; });
    refreshRange();
    fform.querySelector(".ex-sheet-foot a").href = nf.querySelector(".ex-sheet-foot a").getAttribute("href");

    icons();
    wireMore();
  }

  function go(url) {
    var target = new URL(url, location.href), mine = ++trip;
    if (target.pathname !== EXPLORE) { location.href = target.href; return Promise.resolve(false); }
    target.hash = "";
    root.querySelector(".ex-main").classList.add("is-busy");
    return fetch(target.href, { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.text(); })
      .then(function (html) {
        if (mine !== trip) return false; // ya pidieron otra cosa
        apply(new DOMParser().parseFromString(html, "text/html"));
        here = target.pathname + target.search;
        if (here !== location.pathname + location.search) history.pushState(null, "", here);
        var main = root.querySelector(".ex-main");
        if (main.getBoundingClientRect().top < 0) main.scrollIntoView();
        return true;
      })
      .catch(function () { location.href = target.href; return false; });
  }
  window.addEventListener("popstate", function () { // atrás / adelante
    if (location.pathname + location.search !== here) location.reload();
  });
  root.addEventListener("click", function (e) {
    var a = e.target.closest(".ex-pill, .ex-cat, .ex-subs a");
    if (!a || !a.href || e.defaultPrevented || e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    var u = new URL(a.href);
    if (u.pathname !== EXPLORE) return;
    e.preventDefault();
    go(u.href);
  });
  // Buscador vacío = sin filtros: todos los anuncios
  function showAll() {
    if (location.search) go(EXPLORE);
    else root.querySelector(".ex-main").scrollIntoView();
  }
  window.igualoExplore = { go: go, showAll: function () { closeSheet(); showAll(); }, showResults: function () { closeSheet(); root.querySelector(".ex-main").scrollIntoView(); } };
})();
