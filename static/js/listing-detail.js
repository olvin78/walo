/* IGUALO · Página del anuncio: galería deslizable, visor a pantalla completa,
   favoritos, compartir, oferta, "leer más" y acciones del dueño. */
(function () {
  "use strict";
  var root = document.querySelector(".ld");
  if (!root) return;
  function csrf() { var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/); return m ? decodeURIComponent(m[1]) : ""; }
  function lock(on) { document.documentElement.style.overflow = on ? "hidden" : ""; }
  var toastEl = root.querySelector("[data-ld-toast]"), toastT = null;
  function toast(msg) {
    toastEl.textContent = msg; toastEl.classList.add("is-on");
    clearTimeout(toastT); toastT = setTimeout(function () { toastEl.classList.remove("is-on"); }, 2600);
  }

  /* ---------------- galería (deslizable con el dedo: scroll-snap) ---------------- */
  var track = root.querySelector("[data-ld-track]");
  var slides = track ? Array.prototype.slice.call(track.children) : [];
  var thumbs = Array.prototype.slice.call(root.querySelectorAll("[data-ld-thumbs] button"));
  var idxEl = root.querySelector("[data-ld-idx]");
  var current = 0;
  function go(i, smooth) {
    if (!slides.length || isNaN(i)) return;
    i = Math.max(0, Math.min(slides.length - 1, i));
    track.scrollTo({ left: slides[i].offsetLeft, behavior: smooth === false ? "auto" : "smooth" });
  }
  function onScroll() {
    var i = Math.round(track.scrollLeft / track.clientWidth);
    if (i === current) return;
    current = i;
    if (idxEl) idxEl.textContent = i + 1;
    thumbs.forEach(function (t, k) { t.classList.toggle("is-on", k === i); });
    if (thumbs[i]) thumbs[i].scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  if (track) {
    track.addEventListener("scroll", function () { window.requestAnimationFrame(onScroll); }, { passive: true });
    var prev = root.querySelector("[data-ld-prev]"), next = root.querySelector("[data-ld-next]");
    if (prev) prev.addEventListener("click", function () { go(current - 1); });
    if (next) next.addEventListener("click", function () { go(current + 1); });
    thumbs.forEach(function (t, k) { t.addEventListener("click", function () { go(k); }); });
  }

  /* ---------------- visor a pantalla completa ---------------- */
  var viewer = root.querySelector("[data-ld-viewer]");
  var vtrack = root.querySelector("[data-ld-vtrack]");
  var vcount = root.querySelector("[data-ld-vcount]");
  var imgs = slides.map(function (s) { return s.querySelector("img"); }).filter(Boolean);
  function vIndex() { return Math.round(vtrack.scrollLeft / vtrack.clientWidth); }
  function openViewer(i) {
    if (!imgs.length) return;
    if (!vtrack.children.length) {
      imgs.forEach(function (im) {
        var f = document.createElement("figure");
        var big = document.createElement("img");
        big.src = im.getAttribute("data-full") || im.src; big.alt = im.alt; big.decoding = "async";
        f.appendChild(big); vtrack.appendChild(f);
      });
    }
    viewer.hidden = false; lock(true);
    vtrack.scrollTo({ left: vtrack.clientWidth * i, behavior: "auto" });
    vcount.textContent = imgs.length > 1 ? (i + 1) + " / " + imgs.length : "";
    viewer.querySelector("[data-ld-vclose]").focus();
  }
  function closeViewer() { var i = vIndex(); viewer.hidden = true; lock(false); if (i >= 0 && i < slides.length) go(i, false); }
  imgs.forEach(function (im, i) { im.addEventListener("click", function () { openViewer(i); }); });
  var exp = root.querySelector("[data-ld-expand]");
  if (exp) exp.addEventListener("click", function () { openViewer(current); });
  if (viewer) {
    viewer.querySelector("[data-ld-vclose]").addEventListener("click", closeViewer);
    viewer.addEventListener("click", function (e) { if (e.target === viewer || e.target.tagName === "FIGURE") closeViewer(); });
    vtrack.addEventListener("scroll", function () {
      if (imgs.length > 1) vcount.textContent = (vIndex() + 1) + " / " + imgs.length;
    }, { passive: true });
  }

  /* ---------------- teclado ---------------- */
  document.addEventListener("keydown", function (e) {
    if (viewer && !viewer.hidden) {
      if (e.key === "Escape") closeViewer();
      if (e.key === "ArrowRight") vtrack.scrollBy({ left: vtrack.clientWidth, behavior: "smooth" });
      if (e.key === "ArrowLeft") vtrack.scrollBy({ left: -vtrack.clientWidth, behavior: "smooth" });
      return;
    }
    if (offer && !offer.hidden) { if (e.key === "Escape") closeOffer(); return; }
    if (e.target.closest("input, textarea, select")) return;
    if (e.key === "ArrowRight") go(current + 1);
    if (e.key === "ArrowLeft") go(current - 1);
  });

  /* ---------------- favorito ---------------- */
  var fav = root.querySelector("[data-ld-fav]");
  if (fav) fav.addEventListener("click", function () {
    fav.classList.toggle("is-on"); // respuesta inmediata
    fetch(root.getAttribute("data-fav-url"), { method: "POST", credentials: "same-origin", headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" } })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        fav.classList.toggle("is-on", !!d.is_favorite);
        fav.setAttribute("aria-pressed", d.is_favorite ? "true" : "false");
        toast(d.is_favorite ? "Guardado en favoritos ❤️" : "Quitado de favoritos");
      })
      .catch(function () { fav.classList.toggle("is-on"); toast("No se pudo guardar. Probá de nuevo."); });
  });

  /* ---------------- compartir ---------------- */
  function copyLink() {
    var url = location.origin + location.pathname;
    (navigator.clipboard ? navigator.clipboard.writeText(url) : Promise.reject()).then(
      function () { toast("Enlace copiado 🔗"); },
      function () { window.prompt("Copiá el enlace:", url); });
  }
  root.querySelectorAll("[data-ld-share]").forEach(function (shareBtn) { shareBtn.addEventListener("click", function () {
    var title = (root.querySelector(".ld-title") || {}).textContent || document.title;
    if (navigator.share) {
      navigator.share({ title: title.trim(), url: location.origin + location.pathname }).catch(function () {});
    } else {
      var box = root.querySelector(".ld-sharebox");
      box.scrollIntoView({ behavior: "smooth", block: "center" });
      box.classList.add("is-flash"); setTimeout(function () { box.classList.remove("is-flash"); }, 1200);
    }
  }); });
  root.querySelectorAll("[data-ld-copy]").forEach(function (b) { b.addEventListener("click", copyLink); });

  /* ---------------- menú ⋯ ---------------- */
  var menuBtn = root.querySelector("[data-ld-menu]");
  if (menuBtn) {
    var menu = menuBtn.nextElementSibling;
    var setMenu = function (open) { menu.hidden = !open; menuBtn.setAttribute("aria-expanded", open ? "true" : "false"); };
    menuBtn.addEventListener("click", function (e) { e.stopPropagation(); setMenu(menu.hidden); });
    menu.addEventListener("click", function () { setMenu(false); });
    document.addEventListener("click", function (e) { if (!menu.hidden && !menu.contains(e.target)) setMenu(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !menu.hidden) { setMenu(false); menuBtn.focus(); } });
  }

  /* ---------------- leer más ---------------- */
  var desc = root.querySelector("[data-ld-desc]"), more = root.querySelector("[data-ld-more]");
  if (desc && more && desc.scrollHeight > 320) {
    desc.classList.add("is-clamped"); more.hidden = false;
    more.addEventListener("click", function () {
      var open = desc.classList.toggle("is-clamped") === false;
      more.firstChild.textContent = open ? "Leer menos " : "Leer más ";
      more.classList.toggle("is-open", open);
    });
  }

  /* ---------------- oferta ---------------- */
  var offer = document.getElementById("offer-modal");
  var hint = function () {};
  function openOffer() {
    if (!offer) return;
    offer.hidden = false; lock(true);
    var inp = offer.querySelector("#offer-amount"); if (inp) { inp.focus(); inp.select(); hint(); }
  }
  function closeOffer() { offer.hidden = true; lock(false); }
  root.querySelectorAll("[data-ld-offer]").forEach(function (b) { b.addEventListener("click", openOffer); });
  if (offer) {
    offer.addEventListener("click", function (e) { if (e.target === offer || e.target.closest("[data-ld-close]")) closeOffer(); });
    var amount = offer.querySelector("#offer-amount");
    var chips = Array.prototype.slice.call(offer.querySelectorAll("[data-ld-amount]"));
    var priceEl = root.querySelector(".ld-price b");
    var listPrice = priceEl ? parseInt(priceEl.textContent.replace(/[^\d]/g, ""), 10) : 0;
    var hintEl = offer.querySelector("[data-ld-hint]");
    hint = function () {
      var v = parseInt(amount.value, 10);
      chips.forEach(function (c) { c.classList.toggle("is-on", +c.getAttribute("data-ld-amount") === v); });
      if (!hintEl) return;
      if (!listPrice || !v) { hintEl.textContent = ""; hintEl.className = "ld-offer-hint"; return; }
      var pct = Math.round((1 - v / listPrice) * 100);
      if (pct <= 0) { hintEl.textContent = "Ofrecés el precio publicado o más."; hintEl.className = "ld-offer-hint is-ok"; }
      else if (pct <= 15) { hintEl.textContent = pct + " % menos que el precio: una oferta razonable 👍"; hintEl.className = "ld-offer-hint is-ok"; }
      else if (pct <= 30) { hintEl.textContent = pct + " % menos: puede que el vendedor la negocie."; hintEl.className = "ld-offer-hint is-mid"; }
      else { hintEl.textContent = pct + " % menos: es muy baja, es probable que la rechace."; hintEl.className = "ld-offer-hint is-low"; }
    };
    if (amount) amount.addEventListener("input", hint);
    chips.forEach(function (c) { c.addEventListener("click", function () { amount.value = c.getAttribute("data-ld-amount"); hint(); amount.focus(); }); });
  }

  /* ---------------- acciones del dueño ---------------- */
  root.querySelectorAll("[data-ld-status]").forEach(function (b) {
    b.addEventListener("click", function () {
      var st = b.getAttribute("data-ld-status");
      if (st === "sold" && !window.confirm("¿Marcar como vendido? Dejará de aparecer en búsquedas.")) return;
      b.disabled = true;
      fetch(root.getAttribute("data-status-url"), {
        method: "POST", credentials: "same-origin",
        headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
        body: new URLSearchParams({ status: st })
      }).then(function (r) { return r.json(); }).then(function (d) {
        if (d.ok) location.reload(); else { b.disabled = false; toast(d.message || "No se pudo cambiar."); }
      }).catch(function () { b.disabled = false; toast("Sin conexión. Probá de nuevo."); });
    });
  });

  /* ---------------- contador de vistas (una por persona y día; el servidor filtra) ---------------- */
  var viewUrl = root.getAttribute("data-view-url");
  if (viewUrl && !root.hasAttribute("data-is-owner")) {
    setTimeout(function () {
      fetch(viewUrl, { method: "POST", credentials: "same-origin", keepalive: true }).catch(function () {});
    }, 1500); // solo si la persona se quedó a mirar
  }

  /* ---------------- «Avisarme si baja de precio» ---------------- */
  var watch = root.querySelector("[data-ld-watch]");
  if (watch && watch.querySelector("[data-ld-watch-open]")) {
    var wOpen = watch.querySelector("[data-ld-watch-open]"), wPanel = watch.querySelector("[data-ld-watch-panel]");
    var wLabel = watch.querySelector("[data-ld-watch-label]"), wMsg = watch.querySelector("[data-ld-watch-msg]");
    var wOff = watch.querySelector("[data-ld-watch-off]");
    function wPost(url, data) {
      return fetch(url, { method: "POST", credentials: "same-origin", body: new URLSearchParams(data || {}),
        headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" } }).then(function (r) { return r.json(); });
    }
    function fmt(n) { return Number(n).toLocaleString("en-US"); }
    function mark(target, on) {
      wOpen.classList.toggle("is-on", on);
      wLabel.textContent = !on ? "Avisarme si baja de precio" : target ? "Te avisamos si baja a C$ " + fmt(target) : "Te avisamos si baja de precio";
      watch.querySelectorAll("[data-target]").forEach(function (b) {
        b.classList.toggle("is-on", on && String(b.getAttribute("data-target")) === String(target || ""));
      });
      wOff.hidden = !on;
    }
    function save(target) {
      wMsg.textContent = "Guardando…"; wMsg.className = "ld-watch-msg";
      wPost(watch.getAttribute("data-set"), { target: target || "" }).then(function (d) {
        if (!d.ok) { wMsg.textContent = d.message; wMsg.className = "ld-watch-msg is-err"; return; }
        mark(d.target, true); wMsg.textContent = ""; toast(d.message);
        wPanel.hidden = true; wOpen.setAttribute("aria-expanded", "false");
      }).catch(function () { wMsg.textContent = "Sin conexión. Probá de nuevo."; wMsg.className = "ld-watch-msg is-err"; });
    }
    wOpen.addEventListener("click", function () {
      wPanel.hidden = !wPanel.hidden; wOpen.setAttribute("aria-expanded", wPanel.hidden ? "false" : "true");
    });
    watch.querySelectorAll("[data-target]").forEach(function (b) { b.addEventListener("click", function () { save(b.getAttribute("data-target")); }); });
    watch.querySelector("[data-ld-watch-form]").addEventListener("submit", function (e) {
      e.preventDefault(); var v = this.querySelector("input").value; if (v) save(v);
    });
    wOff.addEventListener("click", function () {
      wPost(watch.getAttribute("data-del")).then(function (d) { mark(null, false); toast(d.message || "Listo"); wPanel.hidden = true; });
    });
  }

  /* ---------------- barra móvil: aparece al pasar los botones principales ---------------- */
  var bar = root.querySelector("[data-ld-bar]"), actions = root.querySelector(".ld-actions");
  if (bar && actions && "IntersectionObserver" in window) {
    new IntersectionObserver(function (en) { bar.classList.toggle("is-on", !en[0].isIntersecting && en[0].boundingClientRect.top < 0); })
      .observe(actions);
  }
})();
