/* IGUALO · Home v2 — interacciones y animaciones (GSAP opcional). */
(function () {
  "use strict";
  var root = document.getElementById("hx");
  if (!root) return;

  var reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;
  var $ = function (sel, ctx) { return (ctx || root).querySelector(sel); };
  var $$ = function (sel, ctx) { return Array.prototype.slice.call((ctx || root).querySelectorAll(sel)); };

  /* ---------- Tarjetas del hero: cada 4 s cambia una, por turnos ---------- */
  (function heroRotation() {
    var data = document.getElementById("heroRotation"), stage = $(".hx-stage");
    if (!data || !stage) return;
    data = JSON.parse(data.textContent);
    var EVERY = 4000, FADE = reduce ? 0 : 350;
    var cards = $$("[data-float]", stage), news = $("[data-hero-news]", stage);
    var byId = {}, turn = 0, newsAt = 0, busy = false;
    data.cards.forEach(function (c) { byId[c.id] = c; });
    var shown = cards.map(function (el) { return byId[el.getAttribute("data-id")]; });
    // En cola los que no se ven, en orden distinto en cada visita (la página puede venir de caché)
    var queue = data.cards.filter(function (c) { return shown.indexOf(c) === -1; });
    for (var i = queue.length - 1; i > 0; i--) {
      var j = Math.floor(Math.random() * (i + 1)), t = queue[i]; queue[i] = queue[j]; queue[j] = t;
    }

    function swap(el, change) {
      el.classList.add("is-swap");
      setTimeout(function () { change(); el.classList.remove("is-swap"); }, FADE);
    }

    function nextCard() {
      var slot = turn++ % cards.length, el = cards[slot];
      if (busy || !queue.length || el.matches(":hover")) return; // no cambiar lo que están por tocar
      var others = shown.filter(function (c, k) { return k !== slot && c; }).map(function (c) { return c.cat; });
      var at = queue.findIndex(function (c) { return others.indexOf(c.cat) === -1; });
      var c = queue.splice(Math.max(at, 0), 1)[0];
      var img = new Image();
      busy = true;
      img.onerror = function () { busy = false; }; // foto rota: ese anuncio ya no vuelve a la cola
      img.onload = function () { // la foto ya está descargada: el cambio no parpadea
        swap(el, function () {
          if (shown[slot]) queue.push(shown[slot]);
          shown[slot] = c;
          el.href = c.url;
          el.setAttribute("data-id", c.id);
          el.querySelector("img").src = c.img;
          el.querySelector("p").textContent = c.title;
          el.querySelector("strong").textContent = c.price;
          busy = false;
        });
      };
      img.src = c.img;
    }

    setInterval(function () {
      if (document.hidden || !stage.offsetParent) return; // en celulares el collage no se muestra
      var r = stage.getBoundingClientRect();
      if (r.bottom < 0 || r.top > window.innerHeight) return;
      nextCard();
      if (news && data.news.length > 1 && turn % 2 === 0) {
        newsAt = (newsAt + 1) % data.news.length;
        swap(news, function () { news.textContent = data.news[newsAt]; });
      }
    }, EVERY);
  })();

  /* ---------- Desplegables del buscador ---------- */
  (function dropdowns() {
    var dds = $$("[data-dd]");
    if (!dds.length) return;
    var MARGIN = 8, GAP = 8;
    var open = null, backdrop = null;
    var isSheet = function () { return window.matchMedia("(max-width: 639px)").matches; };

    dds.forEach(function (dd) {
      var btn = dd.querySelector(".hx-dd-btn");
      var panel = dd.querySelector(".hx-dd-panel");
      var input = dd.querySelector("[data-dd-input]");
      var label = dd.querySelector("[data-dd-label]");
      var filter = panel.querySelector("[data-dd-filter]");
      var empty = panel.querySelector(".hx-dd-empty");
      var options = Array.prototype.slice.call(panel.querySelectorAll('[role="option"]'));
      document.body.appendChild(panel); // fuera de cualquier contenedor que lo recorte
      var state = { dd: dd, btn: btn, panel: panel, filter: filter };

      btn.addEventListener("click", function () { open === state ? close() : show(state); });
      btn.addEventListener("keydown", function (e) {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); show(state); }
      });

      options.forEach(function (opt) {
        opt.addEventListener("click", function () { choose(opt); });
        opt.addEventListener("keydown", function (e) {
          if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(opt); }
        });
      });

      function choose(opt) {
        var val = opt.getAttribute("data-value");
        options.forEach(function (o) { o.setAttribute("aria-selected", o === opt ? "true" : "false"); });
        input.value = val;
        input.disabled = !val; // vacío = no se envía en la URL
        label.textContent = val ? optionText(opt) : label.getAttribute("data-placeholder");
        dd.classList.toggle("has-value", !!val);
        close();
        btn.focus();
      }

      if (filter) {
        filter.addEventListener("input", function () {
          var q = norm(filter.value), any = false;
          options.forEach(function (o) {
            var hit = !q || norm(optionText(o)).indexOf(q) !== -1;
            o.hidden = !hit; any = any || hit;
          });
          if (empty) empty.hidden = any;
        });
        filter.addEventListener("keydown", function (e) {
          if (e.key === "ArrowDown") { e.preventDefault(); move(state, 1); }
          if (e.key === "Enter") { e.preventDefault(); var f = visible(state)[0]; if (f) choose(f); }
        });
      }
    });

    function optionText(opt) {
      var c = opt.cloneNode(true);
      Array.prototype.forEach.call(c.querySelectorAll(".hx-dd-ic, small"), function (n) { n.remove(); });
      return c.textContent.trim();
    }
    function norm(t) { return (t || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").trim(); }
    function visible(st) { return Array.prototype.slice.call(st.panel.querySelectorAll('[role="option"]:not([hidden])')); }
    function move(st, dir) {
      var items = visible(st), i = items.indexOf(document.activeElement);
      var next = items[Math.max(0, Math.min(items.length - 1, i + dir))];
      if (next) next.focus();
    }

    function place(st) {
      var p = st.panel;
      if (isSheet()) { p.classList.add("is-sheet"); return; }
      p.classList.remove("is-sheet");
      var r = st.dd.getBoundingClientRect();
      var vw = document.documentElement.clientWidth, vh = window.innerHeight;
      var width = Math.min(Math.max(r.width, 280), vw - MARGIN * 2);
      var left = Math.min(Math.max(r.left, MARGIN), vw - width - MARGIN);
      var below = vh - r.bottom - GAP - MARGIN, above = r.top - GAP - MARGIN;
      var up = below < 260 && above > below;
      var maxH = Math.min(380, up ? above : below);
      p.style.width = width + "px";
      p.style.left = left + "px";
      p.style.maxHeight = Math.max(maxH, 160) + "px";
      if (up) { p.style.top = "auto"; p.style.bottom = (vh - r.top + GAP) + "px"; }
      else { p.style.bottom = "auto"; p.style.top = (r.bottom + GAP) + "px"; }
    }

    function show(st) {
      if (open) close(true);
      open = st;
      st.panel.hidden = false;
      st.dd.classList.add("is-open");
      st.btn.setAttribute("aria-expanded", "true");
      place(st);
      if (isSheet()) {
        backdrop = document.createElement("div");
        backdrop.className = "hx-dd-backdrop";
        backdrop.addEventListener("click", function () { close(); });
        document.body.appendChild(backdrop);
        document.documentElement.classList.add("hx-dd-lock");
      }
      var sel = st.panel.querySelector('[aria-selected="true"]');
      if (st.filter && !isSheet()) st.filter.focus();
      else if (sel) sel.focus({ preventScroll: false });
    }

    function close(silent) {
      if (!open) return;
      var st = open; open = null;
      st.panel.hidden = true;
      st.dd.classList.remove("is-open");
      st.btn.setAttribute("aria-expanded", "false");
      if (st.filter && st.filter.value) { st.filter.value = ""; st.filter.dispatchEvent(new Event("input")); }
      if (backdrop) { backdrop.remove(); backdrop = null; }
      document.documentElement.classList.remove("hx-dd-lock");
    }

    document.addEventListener("click", function (e) {
      if (!open) return;
      if (open.panel.contains(e.target) || open.dd.contains(e.target)) return;
      close();
    });
    document.addEventListener("keydown", function (e) {
      if (!open) return;
      if (e.key === "Escape") { var b = open.btn; close(); b.focus(); }
      else if (e.key === "ArrowDown" && e.target.getAttribute("role") === "option") { e.preventDefault(); move(open, 1); }
      else if (e.key === "ArrowUp" && e.target.getAttribute("role") === "option") { e.preventDefault(); move(open, -1); }
      else if (e.key === "Tab") close();
    });
    document.addEventListener("click", function (e) {
      if (open && e.target.closest("[data-dd-close]")) close();
    });
    window.addEventListener("resize", function () { if (open) place(open); });
    window.addEventListener("scroll", function () { if (open && !isSheet()) place(open); }, { passive: true });
  })();

  /* ---------- Conversación animada de la sección "Chat" ---------- */
  (function chatDemo() {
    var box = $("[data-chat]");
    if (!box || reduce || !("IntersectionObserver" in window)) return;
    var msgs = $$("[data-msg]", box), typing = $("[data-typing]", box);
    var timer = null, i = 0, running = false;
    box.classList.add("hx-chat-anim");

    function step() {
      if (!running) return;
      if (i >= msgs.length) {               // pausa y vuelve a empezar
        timer = setTimeout(function () { msgs.forEach(function (m) { m.classList.remove("is-in"); }); i = 0; step(); }, 4500);
        return;
      }
      var m = msgs[i], incoming = m.classList.contains("hx-msg-in");
      if (incoming) {                        // el otro "escribe" antes de responder
        typing.classList.add("is-on");
        timer = setTimeout(function () { typing.classList.remove("is-on"); show(m); }, 1100);
      } else {
        timer = setTimeout(function () { show(m); }, 750);
      }
    }
    function show(m) { m.classList.add("is-in"); i++; timer = setTimeout(step, 450); }

    new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting && !running) { running = true; step(); }
        else if (!e.isIntersecting && running) { running = false; clearTimeout(timer); typing.classList.remove("is-on"); }
      });
    }, { threshold: .35 }).observe(box);
  })();

  /* ---------- Filtro por pestañas del feed ---------- */
  var feed = $("[data-feed]");
  $$("[data-tab]").forEach(function (tab) {
    tab.addEventListener("click", function () {
      var slug = tab.getAttribute("data-tab");
      $$("[data-tab]").forEach(function (t) {
        var on = t === tab;
        t.classList.toggle("is-active", on);
        t.setAttribute("aria-selected", on ? "true" : "false");
      });
      var cards = $$(".hx-card", feed);
      cards.forEach(function (c) {
        c.classList.toggle("is-hidden", !!slug && c.getAttribute("data-cat") !== slug);
      });
      if (window.gsap && !reduce) {
        var shown = cards.filter(function (c) { return !c.classList.contains("is-hidden"); });
        gsap.fromTo(shown, { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: .45, stagger: .03, ease: "power2.out", overwrite: true });
      }
    });
  });

  /* ---------- Carrusel de destacados ---------- */
  var rail = $("[data-rail]");
  if (rail) {
    var prev = $("[data-rail-prev]"), next = $("[data-rail-next]");
    var step = function () { var c = rail.firstElementChild; return c ? c.getBoundingClientRect().width + 18 : 300; };
    var sync = function () {
      if (!prev) return;
      prev.disabled = rail.scrollLeft < 8;
      next.disabled = rail.scrollLeft + rail.clientWidth > rail.scrollWidth - 8;
    };
    prev && prev.addEventListener("click", function () { rail.scrollBy({ left: -step() * 2 }); });
    next && next.addEventListener("click", function () { rail.scrollBy({ left: step() * 2 }); });
    rail.addEventListener("scroll", sync, { passive: true });
    window.addEventListener("resize", sync);
    sync();
  }

  /* ---------- Favoritos ---------- */
  function csrf() {
    var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : "";
  }
  root.addEventListener("click", function (e) {
    var btn = e.target.closest("button[data-fav]");
    if (!btn) return;
    e.preventDefault();
    btn.disabled = true;
    fetch(btn.getAttribute("data-fav"), {
      method: "POST",
      headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin"
    }).then(function (r) { return r.ok ? r.json() : Promise.reject(r); })
      .then(function (data) {
        btn.classList.toggle("is-on", !!data.is_favorite);
        btn.setAttribute("aria-pressed", data.is_favorite ? "true" : "false");
        document.dispatchEvent(new CustomEvent("hx:fav", { detail: { btn: btn, on: !!data.is_favorite } }));
        if (window.gsap && !reduce) gsap.fromTo(btn, { scale: .7 }, { scale: 1, duration: .5, ease: "back.out(3)" });
      })
      .catch(function () {})
      .then(function () { btn.disabled = false; });
  });

  /* ---------- Animaciones (solo si GSAP cargó) ---------- */
  function animate() {
    if (!window.gsap || reduce) return;
    var gsap = window.gsap;
    if (window.ScrollTrigger) gsap.registerPlugin(window.ScrollTrigger);

    // Intro del hero
    var tl = gsap.timeline({ defaults: { ease: "power3.out" } });
    tl.from("[data-hero-line]", { yPercent: 110, duration: .9, stagger: .09 })
      .from("[data-hero]", { opacity: 0, y: 18, duration: .7, stagger: .08 }, "-=.55")
      .from("[data-float]", { opacity: 0, y: 60, scale: .9, duration: .9, stagger: .12, ease: "back.out(1.4)" }, "-=.9")
      .from("[data-toast]", { opacity: 0, x: 20, duration: .6, stagger: .2 }, "-=.4");

    // Flotación suave de las tarjetas
    $$("[data-float]").forEach(function (el, i) {
      gsap.to(el, { y: i % 2 ? 10 : -10, duration: 3 + i * .6, repeat: -1, yoyo: true, ease: "sine.inOut", delay: 1.2 });
    });

    // Parallax con el mouse (solo escritorio)
    var stage = $(".hx-stage");
    if (stage && finePointer) {
      var movers = $$("[data-float], [data-toast]", stage).map(function (el, i) {
        var depth = (i % 3 + 1) * 8;
        return { x: gsap.quickTo(el, "x", { duration: .8, ease: "power3" }), y: gsap.quickTo(el, "yPercent", { duration: .8, ease: "power3" }), d: depth };
      });
      stage.closest(".hx-hero").addEventListener("pointermove", function (e) {
        var r = stage.getBoundingClientRect();
        var dx = (e.clientX - (r.left + r.width / 2)) / r.width;
        var dy = (e.clientY - (r.top + r.height / 2)) / r.height;
        movers.forEach(function (m) { m.x(dx * m.d); m.y(dy * m.d / 6); });
      });
    }

    // Contadores
    $$("[data-count]").forEach(function (el) {
      var end = parseInt(el.getAttribute("data-count"), 10) || 0;
      var obj = { v: 0 };
      gsap.to(obj, { v: end, duration: 1.6, delay: .6, ease: "power2.out", onUpdate: function () { el.textContent = Math.round(obj.v).toLocaleString("es-NI"); } });
    });

    if (!window.ScrollTrigger) return;
    root.classList.add("hx-js");

    // Revelados al hacer scroll
    ScrollTrigger.batch("[data-reveal]", {
      start: "top 90%",
      once: true,
      onEnter: function (els) { gsap.to(els, { opacity: 1, y: 0, duration: .7, stagger: .06, ease: "power3.out", overwrite: true }); }
    });
    $$("[data-stagger]").forEach(function (group) {
      gsap.from(group.children, {
        opacity: 0, y: 26, duration: .6, stagger: .05, ease: "power3.out",
        scrollTrigger: { trigger: group, start: "top 88%", once: true }
      });
    });

    // Teléfono del bloque "Vender"
    var phone = $("[data-phone]");
    if (phone) {
      gsap.from(phone, { rotate: -8, y: 60, opacity: 0, duration: 1, ease: "power3.out", scrollTrigger: { trigger: phone, start: "top 85%", once: true } });
      gsap.from("[data-sold]", { scale: 0, opacity: 0, duration: .6, ease: "back.out(2)", delay: .5, scrollTrigger: { trigger: phone, start: "top 70%", once: true } });
    }
  }

  if (document.readyState === "complete" || window.gsap) animate();
  else window.addEventListener("load", animate);
})();
