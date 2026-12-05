/* IGUALO · Mis anuncios: filtros, búsqueda, orden, cambio de estado y eliminar. */
(function () {
  "use strict";
  var root = document.getElementById("ml");
  if (!root) return;
  var list = root.querySelector("[data-ml-list]");
  var items = list ? Array.prototype.slice.call(list.querySelectorAll(".ml-item")) : [];
  var tabs = Array.prototype.slice.call(root.querySelectorAll("[data-ml-tab]"));
  var search = root.querySelector("[data-ml-search]");
  var sort = root.querySelector("[data-ml-sort]");
  var none = root.querySelector("[data-ml-none]");
  var toast = document.getElementById("mlToast");
  var statusUrl = root.getAttribute("data-status-url");
  var tab = "all", onlyTips = false, toastTimer = null, undoFn = null;

  var LABELS = { active: "Activo", paused: "Pausado", sold: "Vendido", expired: "Expirado" };
  var EMPTY = {
    all: ["No hay anuncios aquí", "Probá con otra búsqueda."],
    active: ["No tenés anuncios activos", "Reactivá uno pausado o publicá algo nuevo."],
    paused: ["Nada en pausa", "Pausá un anuncio cuando no puedas atender mensajes por un tiempo."],
    sold: ["Todavía no marcaste ventas", "Cuando vendas algo, marcalo como vendido: sumá confianza en tu perfil."],
    expired: ["Sin anuncios expirados", ""],
    reserved: ["Nada reservado", "Marcá «Reservar» cuando estés cerrando un trato: el anuncio sigue visible con la etiqueta."],
    boosted: ["Ningún anuncio impulsado ahora", "Tocá «✦ Impulsar» en un anuncio para darle el borde dorado."]
  };

  function csrf() { var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/); return m ? decodeURIComponent(m[1]) : ""; }
  function norm(t) { return (t || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); }

  function showToast(msg, undo) {
    toast.querySelector("span").textContent = msg;
    var u = toast.querySelector("[data-ml-undo]");
    undoFn = undo || null; u.hidden = !undo;
    toast.classList.add("is-on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toast.classList.remove("is-on"); undoFn = null; }, 5000);
  }
  toast.querySelector("[data-ml-undo]").addEventListener("click", function () {
    toast.classList.remove("is-on");
    if (undoFn) { var f = undoFn; undoFn = null; f(); }
  });

  /* ---------- estado visual de cada fila ---------- */
  function paint(li) {
    var st = li.getAttribute("data-status");
    li.querySelector("[data-pill]").textContent = LABELS[st] || st;
    li.querySelector("[data-ribbon]").textContent = st === "sold" ? "Vendido" : st === "paused" ? "En pausa" : st === "expired" ? "Expirado" : "";
    li.querySelector('[data-act="paused"]').hidden = st !== "active";
    li.querySelector('[data-act="active"]').hidden = st === "active";
    li.querySelector("[data-active-label]").textContent = st === "sold" ? "Volver a publicar" : st === "expired" ? "Renovar" : "Reactivar";
    li.querySelector('[data-act="sold"]').hidden = st === "sold";
    var reserved = li.getAttribute("data-reserved") === "1" && st === "active";
    li.querySelector('[data-act="reserved"]').hidden = st !== "active" || reserved;
    li.querySelector('[data-act="available"]').hidden = !reserved;
    li.querySelector("[data-reserved-pill]").hidden = !reserved;
    li.classList.toggle("is-reserved", reserved);
    var boost = li.querySelector(".ml-btn-boost"); if (boost) boost.hidden = st !== "active";
    li.classList.toggle("is-boosted", li.getAttribute("data-boosted") === "1" && st === "active");
  }
  items.forEach(paint);

  // «Tu primer destacado es gratis»: lleva al primer anuncio activo
  var gift = root.querySelector("[data-ml-gift]");
  var firstActive = items.filter(function (li) { return li.getAttribute("data-status") === "active"; })[0];
  if (gift && firstActive) {
    var b = firstActive.querySelector(".ml-btn-boost");
    if (b) { gift.setAttribute("data-url", b.getAttribute("data-url")); gift.setAttribute("data-title", b.getAttribute("data-title")); gift.hidden = false; }
  }

  function counts() {
    var c = { all: items.length, active: 0, paused: 0, sold: 0, expired: 0 };
    items.forEach(function (li) { c[li.getAttribute("data-status")]++; });
    c.reserved = items.filter(function (li) { return li.getAttribute("data-reserved") === "1" && li.getAttribute("data-status") === "active"; }).length;
    var rt = root.querySelector("[data-reserved-tab]"); if (rt) rt.hidden = !c.reserved;
    Object.keys(c).forEach(function (k) {
      root.querySelectorAll('[data-count="' + k + '"], [data-kpi="' + k + '"]').forEach(function (el) { el.textContent = c[k]; });
    });
  }

  /* ---------- filtros ---------- */
  function apply() {
    var q = norm(search ? search.value.trim() : "");
    var shown = 0;
    items.forEach(function (li) {
      var ok = (tab === "all" || li.getAttribute("data-status") === tab || (tab === "boosted" && li.getAttribute("data-boosted") === "1" && li.getAttribute("data-status") === "active") ||
         (tab === "reserved" && li.getAttribute("data-reserved") === "1" && li.getAttribute("data-status") === "active")) &&
        (!q || norm(li.getAttribute("data-title")).indexOf(q) !== -1) &&
        (!onlyTips || (li.getAttribute("data-status") === "active" && li.getAttribute("data-tips") !== "0"));
      li.hidden = !ok;
      if (ok) shown++;
    });
    if (none) {
      none.hidden = shown > 0 || !items.length;
      var e = q ? ["Sin resultados para “" + search.value.trim() + "”", "Revisá cómo lo escribiste."] : EMPTY[tab] || EMPTY.all;
      none.querySelector("[data-ml-none-title]").textContent = e[0];
      none.querySelector("[data-ml-none-text]").textContent = e[1];
    }
  }
  function setTab(name) {
    tab = name;
    tabs.forEach(function (t) {
      var on = t.getAttribute("data-ml-tab") === name;
      t.classList.toggle("is-on", on); t.setAttribute("aria-selected", on ? "true" : "false");
    });
    apply();
  }
  tabs.forEach(function (t) { t.addEventListener("click", function () { onlyTips = false; setTab(t.getAttribute("data-ml-tab")); }); });
  if (search) search.addEventListener("input", apply);

  var improve = root.querySelector("[data-ml-improve]");
  if (improve) improve.addEventListener("click", function () {
    onlyTips = true; if (search) search.value = ""; setTab("active");
    list.scrollIntoView({ behavior: "smooth", block: "start" });
    showToast("Mostrando los anuncios que pueden mejorar");
  });

  if (sort) sort.addEventListener("change", function () {
    var v = sort.value;
    var num = function (li, k) { return parseFloat(li.getAttribute("data-" + k)) || 0; };
    var cmp = {
      "new": function (a, b) { return num(b, "created") - num(a, "created"); },
      "old": function (a, b) { return num(a, "created") - num(b, "created"); },
      "views": function (a, b) { return num(b, "views") - num(a, "views") || num(b, "created") - num(a, "created"); },
      "fav": function (a, b) { return num(b, "fav") - num(a, "fav") || num(b, "created") - num(a, "created"); },
      "chat": function (a, b) { return num(b, "chat") - num(a, "chat") || num(b, "created") - num(a, "created"); },
      "price-desc": function (a, b) { return num(b, "price") - num(a, "price"); },
      "price-asc": function (a, b) { return num(a, "price") - num(b, "price"); }
    }[v];
    items.slice().sort(cmp).forEach(function (li) { list.appendChild(li); });
  });

  /* ---------- cambiar estado ---------- */
  function setStatus(li, status, silent) {
    var prev = li.getAttribute("data-status");
    li.classList.add("is-busy");
    return fetch(statusUrl.replace("/0/", "/" + li.getAttribute("data-id") + "/"), {
      method: "POST", credentials: "same-origin",
      headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
      body: new URLSearchParams({ status: status })
    }).then(function (r) { return r.json(); }).then(function (d) {
      li.classList.remove("is-busy");
      if (!d.ok) { showToast(d.message || "No se pudo cambiar el estado"); return; }
      li.setAttribute("data-status", d.status);
      li.setAttribute("data-reserved", d.reserved ? "1" : "0");
      paint(li); counts(); apply();
      if (silent) return;
      var back = status === "reserved" ? "available" : status === "available" ? "reserved" : prev;
      var undo = function () { setStatus(li, back, true).then(function () { showToast("Listo, lo dejamos como estaba"); }); };
      if (status === "reserved") showToast("🤝 Reservado: sigue visible para todos con la etiqueta", undo);
      else if (status === "available") showToast("Reserva quitada: vuelve a estar disponible", undo);
      else if (d.status === "sold") { celebrate(li); showToast("¡Felicidades por la venta! 🎉", undo); }
      else if (d.status === "paused") showToast("Anuncio en pausa: ya no aparece en búsquedas", undo);
      else showToast("Anuncio publicado de nuevo ✅", undo);
    }).catch(function () { li.classList.remove("is-busy"); showToast("Sin conexión. Probá de nuevo."); });
  }

  function celebrate(li) {
    var box = li.querySelector(".ml-thumb");
    var colors = ["#22c55e", "#fbbf24", "#2dd4bf", "#fb7185", "#a78bfa"];
    for (var i = 0; i < 18; i++) {
      var s = document.createElement("i");
      s.className = "ml-confetti";
      s.style.background = colors[i % colors.length];
      s.style.setProperty("--x", (Math.random() * 160 - 80) + "px");
      s.style.setProperty("--y", (-40 - Math.random() * 80) + "px");
      s.style.setProperty("--r", (Math.random() * 540) + "deg");
      s.style.left = (30 + Math.random() * 40) + "%";
      box.appendChild(s);
      setTimeout(s.remove.bind(s), 1100);
    }
  }

  /* ---------- menú ⋯ ---------- */
  function closeMenus(except) {
    root.querySelectorAll(".ml-menu").forEach(function (m) {
      if (m === except) return;
      m.hidden = true;
      var b = m.parentNode.querySelector("[data-ml-more]"); if (b) b.setAttribute("aria-expanded", "false");
      m.closest(".ml-item") && m.closest(".ml-item").classList.remove("has-menu");
    });
  }

  root.addEventListener("click", function (e) {
    var act = e.target.closest("[data-act]");
    if (act) { setStatus(act.closest(".ml-item"), act.getAttribute("data-act")); return; }

    var more = e.target.closest("[data-ml-more]");
    if (more) {
      var menu = more.parentNode.querySelector(".ml-menu");
      closeMenus(menu);
      menu.hidden = !menu.hidden;
      more.setAttribute("aria-expanded", menu.hidden ? "false" : "true");
      more.closest(".ml-item").classList.toggle("has-menu", !menu.hidden);
      return;
    }
    var copy = e.target.closest("[data-copy]");
    if (copy) {
      var url = location.origin + copy.getAttribute("data-copy");
      (navigator.clipboard ? navigator.clipboard.writeText(url) : Promise.reject()).then(
        function () { showToast("Enlace copiado 🔗"); },
        function () { window.prompt("Copiá el enlace:", url); });
      closeMenus(); return;
    }
    var del = e.target.closest("[data-del]");
    if (del) { closeMenus(); openDelete(del.getAttribute("data-del"), del.getAttribute("data-name")); return; }
    if (!e.target.closest(".ml-menu")) closeMenus();
  });

  /* ---------- eliminar ---------- */
  var modal = document.getElementById("mlDelete");
  var lastFocus = null;
  function openDelete(action, name) {
    modal.querySelector("[data-ml-del-form]").action = action;
    modal.querySelector("[data-ml-del-name]").textContent = "«" + name + "»";
    lastFocus = document.activeElement;
    modal.hidden = false;
    document.documentElement.style.overflow = "hidden";
    modal.querySelector("[data-ml-close]").focus();
  }
  function closeDelete() {
    modal.hidden = true;
    document.documentElement.style.overflow = "";
    if (lastFocus) lastFocus.focus();
  }
  modal.addEventListener("click", function (e) { if (e.target === modal || e.target.closest("[data-ml-close]")) closeDelete(); });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    if (!modal.hidden) closeDelete(); else closeMenus();
  });
})();
