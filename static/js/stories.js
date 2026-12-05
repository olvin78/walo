/* =========================================================================
   IGUALO · Historias (estilo Instagram): barra, editor y visor.
   - El editor trabaja en coordenadas de "historia" (1080×1920) y al publicar
     compone una imagen JPEG con el fondo, los textos y los stickers.
   - La música sale solo de la biblioteca CC (comando story_music).
   ========================================================================= */
(function () {
  "use strict";
  var cfg = window.ST_CONFIG;
  if (!cfg) return;

  var W = 1080, H = 1920;
  var DATA = JSON.parse((document.getElementById("st-data") || {}).textContent || "[]");
  var LIB = JSON.parse((document.getElementById("st-music") || {}).textContent || "[]");
  var $ = function (s, c) { return (c || document).querySelector(s); };
  var $$ = function (s, c) { return Array.prototype.slice.call((c || document).querySelectorAll(s)); };
  var icons = function () { if (window.lucide) window.lucide.createIcons(); };
  var clamp = function (v, a, b) { return Math.max(a, Math.min(b, v)); };
  var esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };
  var lockScroll = function (on) { document.documentElement.classList.toggle("st-lock", on); };

  // Las canciones (~1 MB) se descargan una vez y se reproducen desde memoria:
  // así siempre se puede saltar al fragmento elegido, sea cual sea el servidor.
  var blobCache = {};
  function audioSrc(url) {
    if (!blobCache[url]) {
      blobCache[url] = fetch(url, { credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw r; return r.blob(); })
        .then(function (b) { return URL.createObjectURL(b); })
        .catch(function () { delete blobCache[url]; return url; });
    }
    return blobCache[url];
  }
  function loadTrack(audio, url, start, then) {
    audioSrc(url).then(function (src) {
      if (audio.dataset.track !== url) { audio.dataset.track = url; audio.src = src; }
      seekTo(audio, start, then);
    });
  }

  // Saltar a "start" aunque el servidor no permita peticiones por rangos
  // (p. ej. el servidor de desarrollo): reintenta cuando haya más audio descargado.
  function seekTo(audio, start, then) {
    var t0 = Date.now();
    var attempt = function () {
      try { audio.currentTime = start; } catch (e) {}
      if (Math.abs(audio.currentTime - start) < 0.6 || start === 0 || Date.now() - t0 > 8000) {
        audio.removeEventListener("progress", attempt);
        audio.removeEventListener("canplaythrough", attempt);
        if (then) then();
        then = null;
      }
    };
    audio.addEventListener("progress", attempt);
    audio.addEventListener("canplaythrough", attempt);
    if (audio.readyState >= 1) attempt(); else audio.addEventListener("loadedmetadata", attempt, { once: true });
  }

  /* ------------------------------------------------------------------ Vistas */
  var SEEN_KEY = "igualo_st_seen";
  var seen = new Set();
  try { seen = new Set(JSON.parse(localStorage.getItem(SEEN_KEY) || "[]")); } catch (e) {}
  function markSeen(id) {
    if (seen.has(id)) return;
    seen.add(id);
    try { localStorage.setItem(SEEN_KEY, JSON.stringify(Array.from(seen).slice(-500))); } catch (e) {}
    refreshTray();
  }
  function refreshTray() {
    var scroll = $(".st-tray-scroll");
    if (!scroll) return;
    var items = $$(".st-item[data-st-user]", scroll);
    items.forEach(function (b) {
      var all = b.dataset.stIds.split(",").map(Number).every(function (i) { return seen.has(i); });
      b.classList.toggle("is-seen", all);
      b.querySelector(".st-ring").classList.toggle("is-seen", all);
    });
    items.sort(function (a, b) { return a.classList.contains("is-seen") - b.classList.contains("is-seen"); })
      .forEach(function (i) { scroll.appendChild(i); });
    var me = DATA.find(function (g) { return g.is_me; });
    var meRing = $("[data-st-open-me]");
    if (meRing) {
      meRing.classList.toggle("has-stories", !!me);
      meRing.classList.toggle("is-seen", !!me && me.stories.every(function (s) { return seen.has(s.id); }));
    }
  }

  /* =================================================================== VISOR */
  var V = {
    el: $("#stViewer"), card: $("#stVCard"), img: $("#stVImg"), bars: $("#stVBars"),
    audio: $("#stVAudio"), name: $("#stVName"), ago: $("#stVAgo"), avatar: $("#stVAvatar"),
    user: $("#stVUser"), music: $("#stVMusic"), musicTxt: $("#stVMusicTxt"), foot: $("#stVFoot"),
    mute: $("#stVMute"), pause: $("#stVPause"), more: $("#stVMore"), menu: $("#stVMenu"), backdrop: $("#stVBackdrop")
  };
  var gi = 0, si = 0, dur = 6000, elapsed = 0, last = 0, raf = 0, paused = false, waiting = true, holding = false;
  var muted = localStorage.getItem("igualo_st_muted") === "1";

  function openViewer(groupIndex) {
    if (!DATA[groupIndex]) return;
    gi = groupIndex;
    var g = DATA[gi];
    si = Math.max(0, g.stories.findIndex(function (s) { return !seen.has(s.id); }));
    V.el.hidden = false;
    lockScroll(true);
    requestAnimationFrame(function () { V.el.classList.add("is-open"); });
    show();
  }
  function closeViewer() {
    cancelAnimationFrame(raf);
    V.audio.pause();
    V.el.classList.remove("is-open");
    V.menu.hidden = true;
    setTimeout(function () { V.el.hidden = true; }, reduceMotion() ? 0 : 220);
    lockScroll(false);
  }
  function reduceMotion() { return window.matchMedia("(prefers-reduced-motion: reduce)").matches; }

  function show() {
    var g = DATA[gi], s = g.stories[si];
    if (!s) return closeViewer();
    cancelAnimationFrame(raf);
    V.menu.hidden = true;
    paused = false; waiting = true; elapsed = 0;
    setPauseIcon();

    // Barras de progreso
    V.bars.innerHTML = g.stories.map(function (_, i) {
      return '<span class="st-bar"><i style="width:' + (i < si ? 100 : 0) + '%"></i></span>';
    }).join("");

    // Cabecera
    V.name.textContent = g.is_me ? "Tu historia" : g.name;
    V.ago.textContent = s.ago;
    V.avatar.innerHTML = g.avatar ? '<img src="' + esc(g.avatar) + '" alt="">' : esc((g.name || "?").charAt(0).toUpperCase());
    V.user.href = g.profile_url;

    // Imagen
    V.img.classList.remove("is-loaded");
    V.backdrop.style.backgroundImage = 'url("' + s.img + '")';
    V.img.onload = V.img.onerror = function () { V.img.classList.add("is-loaded"); waiting = false; last = performance.now(); };
    V.img.src = s.img;

    // Música
    if (s.music) {
      V.music.hidden = false;
      V.musicTxt.textContent = s.music.title + " · " + s.music.artist;
      V.mute.hidden = false;
      dur = 15000;
      var start = s.music.start || 0, myId = s.id;
      V.audio.muted = muted;
      V.audio.pause();
      loadTrack(V.audio, s.music.url, start, function () {
        if (DATA[gi] && DATA[gi].stories[si] && DATA[gi].stories[si].id === myId && !paused) {
          var p = V.audio.play(); if (p && p.catch) p.catch(function () {});
        }
      });
    } else {
      V.music.hidden = true; V.mute.hidden = true; V.audio.pause(); dur = 6000;
    }
    setMuteIcon();

    // Pie
    if (g.is_me) {
      V.foot.innerHTML = '<span class="st-v-own"><i data-lucide="clock-3"></i> Se borra en ' + s.expires_in_h + ' h</span>' +
        '<button type="button" class="st-v-btn st-v-btn--danger" data-st-v-delete><i data-lucide="trash-2"></i> Eliminar</button>';
    } else {
      V.foot.innerHTML = '<a class="st-v-reply" href="' + esc(g.chat_url) + '"><i data-lucide="message-circle"></i> Enviar mensaje a ' + esc(g.name.split(" ")[0]) + '</a>' +
        '<a class="st-v-btn" href="' + esc(g.profile_url) + '" aria-label="Ver perfil"><i data-lucide="user"></i></a>';
    }
    icons();
    markSeen(s.id);

    // Precarga de la siguiente
    var nx = g.stories[si + 1] || (DATA[gi + 1] && DATA[gi + 1].stories[0]);
    if (nx) { var pre = new Image(); pre.src = nx.img; }

    last = performance.now();
    raf = requestAnimationFrame(tick);
  }

  function tick(now) {
    if (!paused && !waiting && !holding) elapsed += now - last;
    last = now;
    var bar = V.bars.children[si];
    if (bar) bar.firstChild.style.width = Math.min(100, elapsed / dur * 100) + "%";
    if (elapsed >= dur) return next();
    raf = requestAnimationFrame(tick);
  }
  function next() { var g = DATA[gi]; if (si < g.stories.length - 1) { si++; show(); } else nextUser(); }
  function prev() { if (si > 0) { si--; show(); } else if (gi > 0) { gi--; si = DATA[gi].stories.length - 1; show(); } else { elapsed = 0; } }
  function nextUser() { if (gi < DATA.length - 1) { gi++; si = Math.max(0, DATA[gi].stories.findIndex(function (s) { return !seen.has(s.id); })); show(); } else closeViewer(); }
  function prevUser() { if (gi > 0) { gi--; si = 0; show(); } }
  function setPaused(p) { paused = p; setPauseIcon(); if (DATA[gi].stories[si].music && !muted) { if (p) V.audio.pause(); else { var q = V.audio.play(); if (q && q.catch) q.catch(function () {}); } } }
  function setPauseIcon() { V.pause.innerHTML = '<i data-lucide="' + (paused ? "play" : "pause") + '"></i>'; V.pause.setAttribute("aria-label", paused ? "Reanudar" : "Pausar"); icons(); }
  function setMuteIcon() { V.mute.innerHTML = '<i data-lucide="' + (muted ? "volume-x" : "volume-2") + '"></i>'; icons(); }

  if (V.el) {
    $$("[data-st-v-close]", V.el).forEach(function (b) { b.addEventListener("click", closeViewer); });
    $("[data-st-v-nextuser]", V.el).addEventListener("click", nextUser);
    $("[data-st-v-prevuser]", V.el).addEventListener("click", prevUser);
    V.pause.addEventListener("click", function () { setPaused(!paused); });
    V.mute.addEventListener("click", function () {
      muted = !muted; localStorage.setItem("igualo_st_muted", muted ? "1" : "0");
      V.audio.muted = muted; if (!muted && !paused) { var q = V.audio.play(); if (q && q.catch) q.catch(function () {}); }
      setMuteIcon();
    });
    V.more.addEventListener("click", function (e) {
      e.stopPropagation();
      var g = DATA[gi], s = g.stories[si];
      var html = '<button type="button" data-st-v-share><i data-lucide="share-2"></i> Compartir</button>';
      if (g.is_me) html += '<button type="button" data-st-v-delete class="is-danger"><i data-lucide="trash-2"></i> Eliminar historia</button>';
      else html += '<a href="' + esc(g.profile_url) + '"><i data-lucide="user"></i> Ver perfil de ' + esc(g.name) + '</a>';
      if (s.music && s.music.page) html += '<a href="' + esc(s.music.page) + '" target="_blank" rel="noopener"><i data-lucide="music-2"></i> Créditos: ' + esc(s.music.title) + ' · ' + esc(s.music.artist) + ' (' + esc(s.music.license) + ')</a>';
      V.menu.innerHTML = html; V.menu.hidden = !V.menu.hidden; paused = !V.menu.hidden || paused; icons();
    });
    V.el.addEventListener("click", function (e) {
      if (e.target.closest("[data-st-v-share]")) { shareCurrent(); return; }
      if (e.target.closest("[data-st-v-copy]")) { copyLink(e.target.closest("[data-st-v-copy]")); return; }
      if (e.target.closest("[data-st-v-delete]")) deleteCurrent();
      else if (!e.target.closest("#stVMenu") && !e.target.closest("#stVMore") && !V.menu.hidden) { V.menu.hidden = true; paused = false; }
    });

    // Tocar / mantener / deslizar
    var down = null;
    V.card.addEventListener("pointerdown", function (e) {
      if (e.target.closest("button, a, .st-v-menu")) return;
      down = { x: e.clientX, y: e.clientY, t: Date.now(), zone: e.target.closest("[data-st-v-prev]") ? "prev" : (e.target.closest("[data-st-v-next]") ? "next" : null) };
      down.timer = setTimeout(function () { holding = true; V.card.classList.add("is-holding"); if (DATA[gi].stories[si].music) V.audio.pause(); }, 180);
    });
    var endPress = function (e) {
      if (!down) return;
      clearTimeout(down.timer);
      var dx = e.clientX - down.x, dy = e.clientY - down.y, quick = Date.now() - down.t < 260;
      var wasHolding = holding;
      holding = false; V.card.classList.remove("is-holding");
      if (wasHolding && DATA[gi] && DATA[gi].stories[si].music && !paused && !muted) { var q = V.audio.play(); if (q && q.catch) q.catch(function () {}); }
      if (dy > 90 && Math.abs(dy) > Math.abs(dx)) closeViewer();
      else if (Math.abs(dx) > 70 && Math.abs(dx) > Math.abs(dy)) { if (dx < 0) nextUser(); else prevUser(); }
      else if (quick && !wasHolding && down.zone === "prev") prev();
      else if (quick && !wasHolding && down.zone === "next") next();
      down = null;
    };
    V.card.addEventListener("pointerup", endPress);
    V.card.addEventListener("pointercancel", function () { if (down) clearTimeout(down.timer); down = null; holding = false; V.card.classList.remove("is-holding"); });
    V.el.addEventListener("click", function (e) { if (e.target === V.el || e.target === V.backdrop) closeViewer(); });
    document.addEventListener("keydown", function (e) {
      if (V.el.hidden) return;
      if (e.key === "Escape") closeViewer();
      else if (e.key === "ArrowRight") next();
      else if (e.key === "ArrowLeft") prev();
      else if (e.key === " ") { e.preventDefault(); setPaused(!paused); }
    });
    document.addEventListener("visibilitychange", function () { if (document.hidden && !V.el.hidden) setPaused(true); });
  }

  /* ---------- Compartir ---------- */
  function shareInfo() {
    var g = DATA[gi], s = g.stories[si];
    var url = (cfg.siteUrl || location.origin) + g.profile_url;
    var who = g.is_me ? "mi historia" : "la historia de " + g.name;
    var text = "Mirá " + who + " en IGUALO 👀";
    return { g: g, s: s, url: url, text: text };
  }
  function shareCurrent() {
    var info = shareInfo();
    var fallback = function () { showShareOptions(info); };
    if (!navigator.share) return fallback();
    // Con imagen (celular): permite publicarla, p. ej., en un estado de WhatsApp
    fetch(info.s.img, { credentials: "same-origin" })
      .then(function (r) { return r.blob(); })
      .then(function (blob) {
        var file = new File([blob], "historia-igualo.jpg", { type: blob.type || "image/jpeg" });
        var data = { title: "IGUALO", text: info.text + "\n" + info.url, files: [file] };
        if (navigator.canShare && navigator.canShare(data)) return navigator.share(data);
        return navigator.share({ title: "IGUALO", text: info.text, url: info.url });
      })
      .then(function () { V.menu.hidden = true; paused = false; })
      .catch(function (err) {
        if (err && err.name === "AbortError") { V.menu.hidden = true; paused = false; return; }
        fallback();
      });
  }
  function showShareOptions(info) {
    var msg = encodeURIComponent(info.text + " " + info.url);
    V.menu.innerHTML =
      '<p class="st-v-menu-title">Compartir</p>' +
      '<a href="https://wa.me/?text=' + msg + '" target="_blank" rel="noopener"><span class="st-share-ic st-share-ic--wa">' +
        '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2.05 22l5.25-1.38a9.9 9.9 0 0 0 4.74 1.2c5.46 0 9.91-4.45 9.91-9.91A9.85 9.85 0 0 0 12.04 2Zm4.52 11.99c-.25-.12-1.47-.72-1.69-.81-.23-.08-.39-.12-.56.13-.16.24-.64.8-.78.97-.15.16-.29.18-.54.06-.25-.12-1.04-.38-1.99-1.22-.73-.66-1.23-1.46-1.37-1.71-.14-.25-.02-.38.11-.5.11-.11.25-.29.37-.43.13-.15.17-.25.25-.42.08-.16.04-.31-.02-.43-.06-.12-.56-1.34-.76-1.84-.2-.48-.41-.42-.56-.42h-.48c-.17 0-.43.06-.66.31-.23.25-.87.85-.87 2.07 0 1.22.89 2.4 1.01 2.56.12.17 1.75 2.67 4.23 3.74 2.07.82 2.49.66 2.94.62.45-.04 1.47-.6 1.67-1.18.21-.58.21-1.07.15-1.18-.06-.1-.22-.16-.47-.28Z"/></svg>' +
      '</span> WhatsApp</a>' +
      '<a href="https://www.facebook.com/sharer/sharer.php?u=' + encodeURIComponent(info.url) + '" target="_blank" rel="noopener"><span class="st-share-ic st-share-ic--fb">f</span> Facebook</a>' +
      '<button type="button" data-st-v-copy data-url="' + esc(info.url) + '"><span class="st-share-ic"><i data-lucide="link"></i></span> Copiar enlace</button>';
    V.menu.hidden = false; paused = true; icons();
  }
  function copyLink(btn) {
    var url = btn.dataset.url;
    var done = function () { btn.innerHTML = '<span class="st-share-ic st-share-ic--ok"><i data-lucide="check"></i></span> ¡Enlace copiado!'; icons(); setTimeout(function () { V.menu.hidden = true; paused = false; }, 900); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(url).then(done, function () { window.prompt("Copiá el enlace:", url); });
    else { window.prompt("Copiá el enlace:", url); }
  }

  function deleteCurrent() {
    var g = DATA[gi], s = g.stories[si];
    if (!g.is_me || !window.confirm("¿Eliminar esta historia?")) return;
    fetch(cfg.deleteUrl + s.id + "/", { method: "POST", headers: { "X-CSRFToken": cfg.csrf, "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw r; return r.json(); })
      .then(function () {
        g.stories.splice(si, 1);
        if (!g.stories.length) { DATA.splice(gi, 1); closeViewer(); refreshTray(); return; }
        si = Math.min(si, g.stories.length - 1); show();
      })
      .catch(function () { window.alert("No se pudo eliminar. Intentá de nuevo."); });
  }

  // Abrir desde la barra
  document.addEventListener("click", function (e) {
    var item = e.target.closest(".st-item[data-st-user]");
    if (item) { openViewer(DATA.findIndex(function (g) { return String(g.user_id) === item.dataset.stUser; })); return; }
    if (e.target.closest("[data-st-open-me]")) {
      var me = DATA.findIndex(function (g) { return g.is_me; });
      if (me >= 0) openViewer(me); else openEditor();
      return;
    }
    if (e.target.closest("[data-st-create]")) openEditor();
  });

  /* ================================================================== EDITOR */
  var E = {
    el: $("#stEditor"), start: $("[data-st-start]"), studio: $("[data-st-studio]"), file: $("#stFile"),
    stage: $("#stStage"), bg: $("#stBg"), layers: $("#stLayers"), trash: $("#stTrash"),
    gv: $(".st-guide--v"), gh: $(".st-guide--h"), hint: $("#stHint"), chip: $("#stMusicChip"),
    texter: $("#stTexter"), audio: $("#stPreviewAudio"), share: $("#stShare"), publishing: $("#stPublishing")
  };
  if (!E.el) return;

  var FONTS = {
    clasico: { label: "Clásico", family: "Inter, system-ui, sans-serif", weight: 700 },
    moderno: { label: "Moderno", family: '"Space Grotesk", Inter, sans-serif', weight: 700 },
    neon: { label: "Neón", family: "Sora, Inter, sans-serif", weight: 700, glow: true },
    maquina: { label: "Máquina", family: '"Courier New", Courier, monospace', weight: 700 },
    fuerte: { label: "Fuerte", family: "Montserrat, Inter, sans-serif", weight: 900, upper: true }
  };
  var COLORS = ["#ffffff", "#0b1120", "#22c55e", "#facc15", "#fb923c", "#ef4444", "#ec4899", "#a855f7", "#3b82f6", "#22d3ee", "#a3e635", "#fde68a"];
  var GRADIENTS = [
    ["#16a34a", "#0d9488"], ["#7c3aed", "#db2777"], ["#f97316", "#facc15"], ["#0ea5e9", "#6366f1"],
    ["#111827", "#334155"], ["#be123c", "#f97316"], ["#065f46", "#84cc16"], ["#1e3a8a", "#0f766e"]
  ];
  var FILTERS = {
    none: { label: "Normal", css: "none" },
    vivid: { label: "Vívido", css: "saturate(1.35) contrast(1.08)" },
    warm: { label: "Cálido", css: "sepia(.22) saturate(1.25) brightness(1.03)" },
    cool: { label: "Frío", css: "hue-rotate(-12deg) saturate(1.1) brightness(1.05)" },
    bw: { label: "B/N", css: "grayscale(1) contrast(1.12)" },
    vintage: { label: "Vintage", css: "sepia(.45) contrast(.95) brightness(1.05) saturate(.9)" },
    drama: { label: "Drama", css: "contrast(1.35) brightness(.92) saturate(1.1)" }
  };
  var TAGS = [
    { label: "Disponible", emoji: "✅", v: "green" }, { label: "Oferta", emoji: "🔥", v: "red" },
    { label: "Envío gratis", emoji: "🚚", v: "light" }, { label: "Nuevo", emoji: "✨", v: "amber" },
    { label: "Escribime", emoji: "💬", v: "dark" }, { label: "Últimas unidades", emoji: "⏳", v: "amber" },
    { label: "Vendido", emoji: "🤝", v: "dark" }, { label: "Precio negociable", emoji: "💸", v: "light" }
  ];
  var EMOJIS = "😍🔥✨💯🙌👏😎🥳❤️💚⭐🎉📦🛍️💸🏷️🚚📍📱💻🚗🏍️🏠🛋️👟👗⌚🎮📚🐶🌴☀️🌋🇳🇮👀🤩😂🙏✅".match(/(\p{Extended_Pictographic}(️)?(‍\p{Extended_Pictographic}(️)?)*|\p{Regional_Indicator}{2})/gu) || [];

  var state = null;
  function fresh() {
    return { mode: null, photo: null, bg: { x: 0, y: 0, s: 1 }, filter: "none", gradient: 0, layers: [], music: null, seq: 0, dirty: false };
  }

  function openEditor() {
    state = fresh();
    E.layers.innerHTML = "";
    E.start.hidden = false; E.studio.hidden = true;
    E.chip.hidden = true;
    E.el.hidden = false; lockScroll(true);
    requestAnimationFrame(function () { E.el.classList.add("is-open"); });
    icons();
  }
  function closeEditor(force) {
    if (!force && state && state.dirty && !window.confirm("¿Descartar esta historia?")) return;
    E.audio.pause();
    closeSheets(); E.texter.hidden = true;
    E.el.classList.remove("is-open");
    setTimeout(function () { E.el.hidden = true; }, 200);
    lockScroll(false);
  }
  $$("[data-st-close]", E.el).forEach(function (b) { b.addEventListener("click", function () { closeEditor(false); }); });
  $$("[data-st-pick]", E.el).forEach(function (b) { b.addEventListener("click", function () { E.file.click(); }); });
  E.file.addEventListener("change", function () { if (E.file.files[0]) loadPhoto(E.file.files[0]); E.file.value = ""; });
  $("[data-st-textmode]", E.el).addEventListener("click", function () { startStudio("text"); openTexter(null); });

  // Arrastrar y soltar una imagen
  E.el.addEventListener("dragover", function (e) { e.preventDefault(); E.el.classList.add("is-drop"); });
  E.el.addEventListener("dragleave", function () { E.el.classList.remove("is-drop"); });
  E.el.addEventListener("drop", function (e) {
    e.preventDefault(); E.el.classList.remove("is-drop");
    var f = e.dataTransfer.files && e.dataTransfer.files[0];
    if (f && /^image\//.test(f.type)) loadPhoto(f);
  });

  function loadPhoto(file) {
    var url = URL.createObjectURL(file);
    var img = new Image();
    img.onload = function () { state.photo = img; state.bg = { x: 0, y: 0, s: 1 }; startStudio("photo"); };
    img.onerror = function () { window.alert("No se pudo abrir esa imagen."); };
    img.src = url;
  }

  function startStudio(mode) {
    state.mode = mode; state.dirty = true;
    E.start.hidden = true; E.studio.hidden = false;
    E.el.classList.toggle("is-textmode", mode === "text");
    $$("[data-st-photo-only]", E.el).forEach(function (b) { b.hidden = mode !== "photo"; });
    $$("[data-st-text-only]", E.el).forEach(function (b) { b.hidden = mode !== "text"; });
    E.hint.textContent = mode === "photo" ? "Arrastrá para mover · pellizcá para ampliar · tocá para escribir" : "Tocá la pantalla para escribir";
    E.hint.classList.remove("is-gone");
    setTimeout(function () { E.hint.classList.add("is-gone"); }, 3500);
    resize(); icons();
  }

  /* ---------- Tamaño y fondo ---------- */
  var k = 0.3;
  function resize() {
    if (E.studio.hidden) return;
    k = E.stage.clientWidth / W;
    E.stage.style.setProperty("--k", k);
    var dpr = Math.min(window.devicePixelRatio || 1, 2);
    E.bg.width = Math.round(E.stage.clientWidth * dpr);
    E.bg.height = Math.round(E.stage.clientHeight * dpr);
    renderBg();
  }
  if (window.ResizeObserver) new ResizeObserver(resize).observe(E.stage);
  window.addEventListener("resize", resize);

  function drawBg(ctx, scale) {
    ctx.save();
    ctx.scale(scale, scale);
    if (state.mode === "photo" && state.photo) {
      ctx.fillStyle = "#000"; ctx.fillRect(0, 0, W, H);
      var img = state.photo;
      var base = Math.max(W / img.naturalWidth, H / img.naturalHeight) * state.bg.s;
      var w = img.naturalWidth * base, h = img.naturalHeight * base;
      if ("filter" in ctx) ctx.filter = FILTERS[state.filter].css;
      ctx.drawImage(img, W / 2 + state.bg.x - w / 2, H / 2 + state.bg.y - h / 2, w, h);
      if ("filter" in ctx) ctx.filter = "none";
    } else {
      var gcol = GRADIENTS[state.gradient];
      var gr = ctx.createLinearGradient(0, 0, W, H);
      gr.addColorStop(0, gcol[0]); gr.addColorStop(1, gcol[1]);
      ctx.fillStyle = gr; ctx.fillRect(0, 0, W, H);
    }
    ctx.restore();
  }
  function renderBg() {
    var ctx = E.bg.getContext("2d");
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, E.bg.width, E.bg.height);
    drawBg(ctx, E.bg.width / W);
  }
  function clampBg() {
    if (!state.photo) return;
    var img = state.photo;
    var base = Math.max(W / img.naturalWidth, H / img.naturalHeight) * state.bg.s;
    var mx = Math.max(0, (img.naturalWidth * base - W) / 2), my = Math.max(0, (img.naturalHeight * base - H) / 2);
    state.bg.x = clamp(state.bg.x, -mx, mx); state.bg.y = clamp(state.bg.y, -my, my);
  }

  /* ---------- Capas ---------- */
  function addLayer(L) {
    L.id = ++state.seq;
    L.x = L.x == null ? W / 2 : L.x; L.y = L.y == null ? H / 2 : L.y; L.s = L.s || 1; L.r = L.r || 0;
    L.el = document.createElement("div");
    L.el.className = "st-layer st-layer--" + L.kind;
    L.el.dataset.id = L.id;
    E.layers.appendChild(L.el);
    state.layers.push(L);
    paint(L); place(L);
    state.dirty = true;
    return L;
  }
  function place(L) {
    L.el.style.setProperty("--x", L.x); L.el.style.setProperty("--y", L.y);
    L.el.style.setProperty("--s", L.s); L.el.style.setProperty("--r", L.r);
  }
  function paint(L) {
    if (L.kind === "text") {
      var f = FONTS[L.font];
      L.el.dataset.font = L.font; L.el.dataset.bg = L.bgMode; L.el.dataset.align = L.align;
      L.el.style.setProperty("--fs", L.fs);
      L.el.style.setProperty("--c", L.color);
      L.el.style.setProperty("--on", contrast(L.color));
      L.el.style.fontFamily = f.family; L.el.style.fontWeight = f.weight;
      L.el.innerHTML = '<span class="st-text-in">' + esc(f.upper ? L.text.toUpperCase() : L.text) + "</span>";
    } else if (L.kind === "emoji") {
      L.el.textContent = L.char;
    } else if (L.kind === "tag") {
      L.el.dataset.v = L.v;
      L.el.innerHTML = '<span class="st-tag-in">' + esc(L.emoji ? L.emoji + " " + L.label : L.label) + "</span>";
    } else if (L.kind === "music") {
      L.el.innerHTML = '<span class="st-msticker">' + (L.cover ? '<img src="' + esc(L.cover) + '" alt="">' : '<span class="st-msticker-ph">♫</span>') +
        '<span class="st-msticker-txt"><b>' + esc(L.title) + "</b><small>" + esc(L.artist) + '</small></span><span class="st-msticker-eq"><i></i><i></i><i></i></span></span>';
    }
  }
  function removeLayer(L) {
    L.el.remove();
    state.layers = state.layers.filter(function (x) { return x !== L; });
    if (L.kind === "music") setMusic(null, true);
  }
  function contrast(hex) {
    var c = hex.replace("#", ""); if (c.length === 3) c = c.split("").map(function (x) { return x + x; }).join("");
    var r = parseInt(c.substr(0, 2), 16), g = parseInt(c.substr(2, 2), 16), b = parseInt(c.substr(4, 2), 16);
    return (r * 299 + g * 587 + b * 114) / 1000 > 150 ? "#0b1120" : "#ffffff";
  }

  /* ---------- Gestos en el lienzo ---------- */
  var ptrs = new Map(), gest = null;
  E.stage.addEventListener("pointerdown", function (e) {
    if (e.target.closest(".st-top, .st-music-chip, button")) return;
    E.stage.setPointerCapture(e.pointerId);
    ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
    var layerEl = e.target.closest(".st-layer");
    if (ptrs.size === 1) {
      var L = layerEl ? state.layers.find(function (x) { return String(x.id) === layerEl.dataset.id; }) : null;
      if (L) { E.layers.appendChild(L.el); state.layers.splice(state.layers.indexOf(L), 1); state.layers.push(L); }
      gest = { target: L, sx: e.clientX, sy: e.clientY, ox: L ? L.x : state.bg.x, oy: L ? L.y : state.bg.y, t: Date.now(), moved: false };
    } else if (ptrs.size === 2 && gest) {
      var pts = Array.from(ptrs.values());
      gest.pinch = { d: dist(pts), a: ang(pts), s: gest.target ? gest.target.s : state.bg.s, r: gest.target ? gest.target.r : 0 };
      gest.moved = true;
    }
  });
  E.stage.addEventListener("pointermove", function (e) {
    if (!ptrs.has(e.pointerId) || !gest) return;
    ptrs.set(e.pointerId, { x: e.clientX, y: e.clientY });
    var T = gest.target;
    if (ptrs.size >= 2 && gest.pinch) {
      var pts = Array.from(ptrs.values()), ratio = dist(pts) / gest.pinch.d;
      if (T) { T.s = clamp(gest.pinch.s * ratio, .25, 6); T.r = gest.pinch.r + (ang(pts) - gest.pinch.a); place(T); }
      else if (state.photo) { state.bg.s = clamp(gest.pinch.s * ratio, 1, 5); clampBg(); renderBg(); }
      return;
    }
    var dx = (e.clientX - gest.sx) / k, dy = (e.clientY - gest.sy) / k;
    if (Math.abs(dx) + Math.abs(dy) > 6 / k) gest.moved = true;
    if (!gest.moved) return;
    if (T) {
      var nx = gest.ox + dx, ny = gest.oy + dy;
      var snapX = Math.abs(nx - W / 2) < 18, snapY = Math.abs(ny - H / 2) < 18;
      T.x = snapX ? W / 2 : nx; T.y = snapY ? H / 2 : ny; place(T);
      E.gv.hidden = !snapX; E.gh.hidden = !snapY;
      E.trash.hidden = false;
      var tr = E.trash.getBoundingClientRect();
      var over = e.clientX > tr.left - 20 && e.clientX < tr.right + 20 && e.clientY > tr.top - 20 && e.clientY < tr.bottom + 20;
      E.trash.classList.toggle("is-hot", over); T.el.classList.toggle("is-trashing", over);
    } else if (state.photo) {
      state.bg.x = gest.ox + dx; state.bg.y = gest.oy + dy; clampBg(); renderBg();
    }
  });
  function endGesture(e) {
    if (!ptrs.has(e.pointerId)) return;
    ptrs.delete(e.pointerId);
    if (ptrs.size > 0) { if (gest) gest.pinch = null; return; }
    var g = gest; gest = null;
    E.gv.hidden = E.gh.hidden = true;
    if (!g) return;
    if (g.target && E.trash.classList.contains("is-hot")) removeLayer(g.target);
    E.trash.hidden = true; E.trash.classList.remove("is-hot");
    if (!g.moved && Date.now() - g.t < 350) {
      if (g.target && g.target.kind === "text") openTexter(g.target);
      else if (g.target && g.target.kind === "tag" && g.target.cycle) { g.target.v = g.target.cycle[(g.target.cycle.indexOf(g.target.v) + 1) % g.target.cycle.length]; paint(g.target); }
      else if (!g.target) openTexter(null);
    }
  }
  E.stage.addEventListener("pointerup", endGesture);
  E.stage.addEventListener("pointercancel", endGesture);
  E.stage.addEventListener("wheel", function (e) {
    e.preventDefault();
    var layerEl = e.target.closest(".st-layer");
    var L = layerEl ? state.layers.find(function (x) { return String(x.id) === layerEl.dataset.id; }) : null;
    var f = Math.exp(-e.deltaY * 0.0015);
    if (L) { if (e.shiftKey) L.r += e.deltaY * 0.003; else L.s = clamp(L.s * f, .25, 6); place(L); }
    else if (state.photo) { state.bg.s = clamp(state.bg.s * f, 1, 5); clampBg(); renderBg(); }
  }, { passive: false });
  function dist(p) { return Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y) || 1; }
  function ang(p) { return Math.atan2(p[1].y - p[0].y, p[1].x - p[0].x); }

  /* ---------- Herramientas ---------- */
  $$("[data-st-tool]", E.el).forEach(function (b) {
    b.addEventListener("click", function () {
      var t = b.dataset.stTool;
      if (t === "text") openTexter(null);
      else if (t === "stickers") openSheet("stSheetStickers");
      else if (t === "music") { openSheet("stSheetMusic"); renderMusic(); }
      else if (t === "filters") { openSheet("stSheetFilters"); renderFilters(); }
      else if (t === "bg") { openSheet("stSheetBg"); renderGradients(); }
    });
  });
  function openSheet(id) { closeSheets(); var s = document.getElementById(id); s.hidden = false; requestAnimationFrame(function () { s.classList.add("is-open"); }); icons(); }
  function closeSheets() {
    $$(".st-sheet", E.el).forEach(function (s) { s.classList.remove("is-open"); s.hidden = true; });
    if (!state || !state.music) { E.audio.pause(); }
    else if (pendingTrack && state.music.track !== pendingTrack) playSegment(state.music.track, state.music.start);
    pendingTrack = null;
  }
  $$("[data-st-sheet-close]", E.el).forEach(function (b) { b.addEventListener("click", closeSheets); });
  $$(".st-sheet", E.el).forEach(function (s) { s.addEventListener("click", function (e) { if (e.target === s) closeSheets(); }); });

  /* ---------- Texto ---------- */
  var tEdit = null, tDraft = null;
  var ta = $("[data-st-textarea]", E.texter), sizeIn = $("[data-st-size]", E.texter);
  function openTexter(L) {
    if (state.mode == null) startStudio("text");
    closeSheets();
    tEdit = L;
    tDraft = L ? { text: L.text, font: L.font, color: L.color, bgMode: L.bgMode, align: L.align, fs: L.fs }
               : { text: "", font: "clasico", color: "#ffffff", bgMode: state.mode === "photo" ? 2 : 0, align: "center", fs: 72 };
    if (L) L.el.hidden = true;
    E.texter.hidden = false;
    ta.value = tDraft.text; sizeIn.value = tDraft.fs;
    renderTexter();
    setTimeout(function () { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }, 30);
  }
  function renderTexter() {
    var f = FONTS[tDraft.font];
    ta.style.fontFamily = f.family; ta.style.fontWeight = f.weight;
    ta.style.textTransform = f.upper ? "uppercase" : "none";
    ta.style.textAlign = tDraft.align;
    ta.style.fontSize = Math.round(tDraft.fs * 0.5) + "px";
    var field = ta.parentNode;
    field.dataset.bg = tDraft.bgMode; field.dataset.font = tDraft.font;
    field.style.setProperty("--c", tDraft.color); field.style.setProperty("--on", contrast(tDraft.color));
    $("[data-st-fonts]", E.texter).innerHTML = Object.keys(FONTS).map(function (key) {
      var ff = FONTS[key];
      return '<button type="button" class="st-font' + (key === tDraft.font ? " is-on" : "") + '" data-font="' + key + '" style="font-family:' + ff.family.replace(/"/g, "&quot;") + ';font-weight:' + ff.weight + '">' + ff.label + "</button>";
    }).join("");
    $("[data-st-colors]", E.texter).innerHTML = COLORS.map(function (c) {
      return '<button type="button" class="st-color' + (c === tDraft.color ? " is-on" : "") + '" data-color="' + c + '" style="--sw:' + c + '" aria-label="Color ' + c + '"></button>';
    }).join("");
    var alignBtn = $("[data-st-align]", E.texter);
    alignBtn.innerHTML = '<i data-lucide="align-' + (tDraft.align === "left" ? "left" : tDraft.align === "right" ? "right" : "center") + '"></i>';
    $("[data-st-textbg]", E.texter).dataset.mode = tDraft.bgMode;
    icons(); autoGrow();
  }
  function autoGrow() { ta.style.height = "auto"; ta.style.height = Math.min(ta.scrollHeight, window.innerHeight * 0.5) + "px"; }
  ta.addEventListener("input", function () { tDraft.text = ta.value; autoGrow(); });
  sizeIn.addEventListener("input", function () { tDraft.fs = +sizeIn.value; renderTexter(); });
  E.texter.addEventListener("click", function (e) {
    var b;
    if ((b = e.target.closest("[data-font]"))) { tDraft.font = b.dataset.font; renderTexter(); ta.focus(); }
    else if ((b = e.target.closest("[data-color]"))) { tDraft.color = b.dataset.color; renderTexter(); ta.focus(); }
    else if (e.target.closest("[data-st-align]")) { tDraft.align = { center: "left", left: "right", right: "center" }[tDraft.align]; renderTexter(); ta.focus(); }
    else if (e.target.closest("[data-st-textbg]")) { tDraft.bgMode = (tDraft.bgMode + 1) % 3; renderTexter(); ta.focus(); }
    else if (e.target.closest("[data-st-text-done]") || e.target === E.texter) finishText();
  });
  ta.addEventListener("keydown", function (e) { if (e.key === "Escape") finishText(); });
  function finishText() {
    var text = ta.value.replace(/\s+$/g, "");
    E.texter.hidden = true;
    if (tEdit) {
      if (!text.trim()) removeLayer(tEdit);
      else { Object.assign(tEdit, tDraft, { text: text }); tEdit.el.hidden = false; paint(tEdit); }
    } else if (text.trim()) {
      addLayer(Object.assign({ kind: "text" }, tDraft, { text: text }));
    }
    tEdit = null;
  }

  /* ---------- Stickers ---------- */
  var tagsBox = $("[data-st-tags]", E.el);
  tagsBox.innerHTML =
    '<form class="st-tag-input" data-st-price><span>💲 Precio</span><input inputmode="numeric" placeholder="1500" maxlength="9" aria-label="Precio en córdobas"><button type="submit">Añadir</button></form>' +
    '<form class="st-tag-input" data-st-place><span>📍 Lugar</span><input placeholder="Managua" maxlength="28" aria-label="Lugar"><button type="submit">Añadir</button></form>' +
    TAGS.map(function (t, i) { return '<button type="button" class="st-tag-pick" data-v="' + t.v + '" data-tag="' + i + '">' + t.emoji + " " + esc(t.label) + "</button>"; }).join("") +
    '<button type="button" class="st-tag-pick" data-v="light" data-time>🕒 Hora</button>';
  tagsBox.addEventListener("click", function (e) {
    var b = e.target.closest("[data-tag]");
    if (b) { var t = TAGS[+b.dataset.tag]; addLayer({ kind: "tag", label: t.label, emoji: t.emoji, v: t.v, cycle: ["light", "dark", "green", "amber", "red"], y: H * 0.62 }); closeSheets(); }
    if (e.target.closest("[data-time]")) {
      var d = new Date(); addLayer({ kind: "tag", label: String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"), emoji: "🕒", v: "light", cycle: ["light", "dark", "green", "amber", "red"], y: H * 0.3 }); closeSheets();
    }
  });
  tagsBox.addEventListener("submit", function (e) {
    e.preventDefault();
    var form = e.target, val = form.querySelector("input").value.trim();
    if (!val) return form.querySelector("input").focus();
    if (form.matches("[data-st-price]")) {
      var n = parseInt(val.replace(/[^\d]/g, ""), 10); if (!n) return;
      addLayer({ kind: "tag", label: "C$ " + n.toLocaleString("en-US"), emoji: "🏷️", v: "green", cycle: ["green", "light", "dark", "amber", "red"], y: H * 0.7 });
    } else {
      addLayer({ kind: "tag", label: val, emoji: "📍", v: "light", cycle: ["light", "dark", "green", "amber", "red"], y: H * 0.78 });
    }
    form.reset(); closeSheets();
  });
  $("[data-st-emojis]", E.el).innerHTML = EMOJIS.map(function (c) { return '<button type="button" data-emoji="' + c + '">' + c + "</button>"; }).join("");
  $("[data-st-emojis]", E.el).addEventListener("click", function (e) {
    var b = e.target.closest("[data-emoji]");
    if (b) { addLayer({ kind: "emoji", char: b.dataset.emoji, fs: 150, x: W / 2 + (Math.random() - .5) * 300, y: H * 0.4 + (Math.random() - .5) * 300 }); closeSheets(); }
  });

  /* ---------- Filtros y fondos ---------- */
  function renderFilters() {
    var box = $("[data-st-filters]", E.el);
    var thumb = state.photo ? state.photo.src : "";
    box.innerHTML = Object.keys(FILTERS).map(function (key) {
      return '<button type="button" class="st-filter' + (key === state.filter ? " is-on" : "") + '" data-filter="' + key + '"><span style="background-image:url(\'' + thumb + '\');filter:' + FILTERS[key].css + '"></span>' + FILTERS[key].label + "</button>";
    }).join("");
  }
  $("[data-st-filters]", E.el).addEventListener("click", function (e) {
    var b = e.target.closest("[data-filter]"); if (!b) return;
    state.filter = b.dataset.filter; renderBg(); renderFilters();
  });
  function renderGradients() {
    $("[data-st-gradients]", E.el).innerHTML = GRADIENTS.map(function (g, i) {
      return '<button type="button" class="st-grad' + (i === state.gradient ? " is-on" : "") + '" data-grad="' + i + '" style="background:linear-gradient(135deg,' + g[0] + "," + g[1] + ')" aria-label="Fondo ' + (i + 1) + '"></button>';
    }).join("");
  }
  $("[data-st-gradients]", E.el).addEventListener("click", function (e) {
    var b = e.target.closest("[data-grad]"); if (!b) return;
    state.gradient = +b.dataset.grad; renderBg(); renderGradients();
  });

  /* ---------- Música ---------- */
  var moodSel = "mix", pendingTrack = null, mixOrder = null;
  var musicQ = $("[data-st-music-q]", E.el), tracksBox = $("[data-st-tracks]", E.el), trim = $("[data-st-trim]", E.el);
  var trimRange = $("[data-st-trim-range]", E.el), trimTime = $("[data-st-trim-time]", E.el);
  function mix() {
    // "Para vos": mezcla variada alternando estilos
    if (mixOrder) return mixOrder;
    var byMood = {};
    LIB.forEach(function (t) { (byMood[t.mood] = byMood[t.mood] || []).push(t); });
    Object.keys(byMood).forEach(function (m) { byMood[m].sort(function () { return Math.random() - .5; }); });
    var out = [], moods = Object.keys(byMood).sort(function () { return Math.random() - .5; });
    while (out.length < LIB.length) moods.forEach(function (m) { var t = byMood[m].shift(); if (t) out.push(t); });
    return (mixOrder = out);
  }
  function renderMusic() {
    var moods = Array.from(new Set(LIB.map(function (t) { return t.mood; })));
    $("[data-st-moods]", E.el).innerHTML = ['<button type="button" data-mood="mix" class="' + (moodSel === "mix" ? "is-on" : "") + '">✨ Para vos</button>']
      .concat(moods.map(function (m) { return '<button type="button" data-mood="' + esc(m) + '" class="' + (moodSel === m ? "is-on" : "") + '">' + esc(m) + "</button>"; })).join("");
    if (!LIB.length) { tracksBox.innerHTML = '<p class="st-empty">La biblioteca de música todavía no está instalada.</p>'; return; }
    var q = (musicQ.value || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
    var list = (moodSel === "mix" ? mix() : LIB.filter(function (t) { return t.mood === moodSel; })).filter(function (t) {
      return !q || (t.title + " " + t.artist + " " + t.mood).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").indexOf(q) !== -1;
    });
    var current = state.music && state.music.track;
    tracksBox.innerHTML = list.length ? list.map(function (t) {
      var i = LIB.indexOf(t), on = (pendingTrack || current) === t;
      return '<button type="button" class="st-track' + (on ? " is-on" : "") + '" data-track="' + i + '">' +
        (t.cover ? '<img src="' + esc(t.cover) + '" alt="" loading="lazy">' : '<span class="st-track-ph">♫</span>') +
        '<span class="st-track-txt"><b>' + esc(t.title) + "</b><small>" + esc(t.artist) + " · " + esc(t.mood) + "</small></span>" +
        '<span class="st-track-play"><i data-lucide="' + (on && !E.audio.paused ? "pause" : "play") + '"></i></span></button>';
    }).join("") : '<p class="st-empty">No encontramos canciones con esa búsqueda.</p>';
    icons();
  }
  // Mantener el icono ▶/⏸ de la lista al día
  ["play", "pause"].forEach(function (ev) {
    E.audio.addEventListener(ev, function () { if (!$("#stSheetMusic").hidden) renderMusic(); });
  });
  $("[data-st-moods]", E.el).addEventListener("click", function (e) { var b = e.target.closest("[data-mood]"); if (b) { moodSel = b.dataset.mood; renderMusic(); } });
  musicQ.addEventListener("input", renderMusic);
  tracksBox.addEventListener("click", function (e) {
    var b = e.target.closest("[data-track]"); if (!b) return;
    var t = LIB[+b.dataset.track];
    if (pendingTrack === t && !E.audio.paused) { E.audio.pause(); renderMusic(); return; }
    pendingTrack = t;
    trim.hidden = false;
    var max = Math.max(0, (t.seconds || 30) - 15);
    trimRange.max = max; trimRange.value = Math.min(max, state.music && state.music.track === t ? state.music.start : Math.min(8, max));
    drawWave(t);
    updateTrimTime();
    playSegment(t, +trimRange.value);
    renderMusic();
  });
  trimRange.addEventListener("input", function () { updateTrimTime(); if (pendingTrack) playSegment(pendingTrack, +trimRange.value); });
  function updateTrimTime() {
    var s = +trimRange.value, f = function (x) { return Math.floor(x / 60) + ":" + String(Math.floor(x % 60)).padStart(2, "0"); };
    trimTime.textContent = f(s) + " – " + f(s + 15);
    var max = +trimRange.max || 1;
    $("[data-st-wave]", E.el).style.setProperty("--a", (s / (max + 15) * 100) + "%");
    $("[data-st-wave]", E.el).style.setProperty("--b", ((s + 15) / (max + 15) * 100) + "%");
  }
  function drawWave(t) {
    var seed = 0; for (var i = 0; i < t.title.length; i++) seed = (seed * 31 + t.title.charCodeAt(i)) % 9973;
    var bars = ""; for (var j = 0; j < 48; j++) { seed = (seed * 7919 + 17) % 9973; bars += '<i style="height:' + (25 + seed % 70) + '%"></i>'; }
    $("[data-st-wave]", E.el).innerHTML = bars;
  }
  var segTimer = null;
  function playSegment(t, start) {
    clearInterval(segTimer);
    E.audio.preload = "auto";
    loadTrack(E.audio, t.url, start, function () {
      var p = E.audio.play(); if (p && p.catch) p.catch(function () {});
      clearInterval(segTimer);
      segTimer = setInterval(function () { if (E.audio.currentTime > start + 15 || E.audio.ended) { try { E.audio.currentTime = start; } catch (e) {} if (E.audio.paused) E.audio.play().catch(function () {}); } }, 250);
    });
  }
  $("[data-st-music-done]", E.el).addEventListener("click", function () {
    if (!pendingTrack) return;
    setMusic({ track: pendingTrack, start: +trimRange.value });
    pendingTrack = null;
    closeSheets();
  });
  function setMusic(m, fromLayer) {
    state.music = m;
    var sticker = state.layers.find(function (L) { return L.kind === "music"; });
    if (!m) {
      E.chip.hidden = true; E.audio.pause(); clearInterval(segTimer);
      if (sticker && !fromLayer) removeLayer(sticker);
      return;
    }
    $("span", E.chip).textContent = m.track.title + " · " + m.track.artist;
    E.chip.hidden = false;
    if (sticker) { Object.assign(sticker, { title: m.track.title, artist: m.track.artist, cover: m.track.cover }); paint(sticker); }
    else addLayer({ kind: "music", title: m.track.title, artist: m.track.artist, cover: m.track.cover, y: H * 0.8 });
    playSegment(m.track, m.start);
    icons();
  }
  $("[data-st-music-remove]", E.el).addEventListener("click", function () { setMusic(null); });

  /* ---------- Componer la imagen final (1080×1920) ---------- */
  function rr(ctx, x, y, w, h, r) {
    r = Math.min(r, w / 2, h / 2);
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  function wrapLines(ctx, text, maxW) {
    var out = [];
    text.split("\n").forEach(function (para) {
      var words = para.split(/(\s+)/), line = "";
      words.forEach(function (w) {
        var test = line + w;
        if (ctx.measureText(test.trim()).width > maxW && line.trim()) { out.push(line.trim()); line = w.trimStart(); }
        else line = test;
      });
      out.push(line.trim());
    });
    return out;
  }
  var TAGC = { light: ["#ffffff", "#0b1120"], dark: ["rgba(11,17,32,.88)", "#ffffff"], green: ["#22c55e", "#04130a"], amber: ["#facc15", "#2b1d00"], red: ["#ef4444", "#ffffff"] };
  function loadImg(src) { return new Promise(function (res) { var i = new Image(); i.onload = function () { res(i); }; i.onerror = function () { res(null); }; i.src = src; }); }

  function drawLayer(ctx, L, cover) {
    ctx.save();
    ctx.translate(L.x, L.y); ctx.rotate(L.r); ctx.scale(L.s, L.s);
    ctx.textBaseline = "middle";
    if (L.kind === "text") {
      var f = FONTS[L.font], fs = L.fs, txt = f.upper ? L.text.toUpperCase() : L.text;
      ctx.font = f.weight + " " + fs + "px " + f.family;
      var padX = fs * .32, padY = fs * .1, lh = fs * 1.25;
      var lines = wrapLines(ctx, txt, 900 - padX * 2);
      var widths = lines.map(function (l) { return ctx.measureText(l).width; });
      var maxW = Math.max.apply(null, widths.concat([1]));
      var top = -(lines.length * lh) / 2;
      lines.forEach(function (line, i) {
        if (!line) return;
        var w = widths[i], cy = top + lh * i + lh / 2;
        var x = L.align === "left" ? -maxW / 2 : L.align === "right" ? maxW / 2 - w : -w / 2;
        if (L.bgMode === 1 || L.bgMode === 2) {
          ctx.fillStyle = L.bgMode === 1 ? L.color : "rgba(0,0,0,.5)";
          rr(ctx, x - padX, cy - lh / 2 - padY + fs * .06, w + padX * 2, lh + padY * 2 - fs * .12, fs * .28); ctx.fill();
        }
        var color = L.bgMode === 1 ? contrast(L.color) : L.color;
        if (f.glow && L.bgMode !== 1) {
          ctx.shadowColor = L.color; ctx.shadowBlur = fs * .55; ctx.fillStyle = "#ffffff";
          ctx.fillText(line, x, cy); ctx.shadowBlur = fs * .25; ctx.fillText(line, x, cy);
        } else {
          if (L.bgMode === 0) { ctx.shadowColor = "rgba(0,0,0,.35)"; ctx.shadowBlur = fs * .18; ctx.shadowOffsetY = fs * .04; }
          ctx.fillStyle = color; ctx.fillText(line, x, cy);
        }
        ctx.shadowColor = "transparent"; ctx.shadowBlur = 0; ctx.shadowOffsetY = 0;
      });
    } else if (L.kind === "emoji") {
      ctx.textAlign = "center";
      ctx.font = L.fs + 'px "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif';
      ctx.fillText(L.char, 0, 0);
    } else if (L.kind === "tag") {
      var label = L.emoji ? L.emoji + " " + L.label : L.label;
      ctx.font = '800 48px Inter, "Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji", sans-serif';
      var tw = ctx.measureText(label).width, th = 92, c = TAGC[L.v] || TAGC.light;
      ctx.shadowColor = "rgba(0,0,0,.3)"; ctx.shadowBlur = 24; ctx.shadowOffsetY = 8;
      ctx.fillStyle = c[0]; rr(ctx, -tw / 2 - 36, -th / 2, tw + 72, th, th / 2); ctx.fill();
      ctx.shadowColor = "transparent"; ctx.fillStyle = c[1]; ctx.fillText(label, -tw / 2, 2);
    } else if (L.kind === "music") {
      var cw = 640, ch = 160;
      ctx.shadowColor = "rgba(0,0,0,.35)"; ctx.shadowBlur = 30; ctx.shadowOffsetY = 10;
      ctx.fillStyle = "#ffffff"; rr(ctx, -cw / 2, -ch / 2, cw, ch, 34); ctx.fill();
      ctx.shadowColor = "transparent";
      if (cover) { ctx.save(); rr(ctx, -cw / 2 + 22, -ch / 2 + 22, 116, 116, 20); ctx.clip(); ctx.drawImage(cover, -cw / 2 + 22, -ch / 2 + 22, 116, 116); ctx.restore(); }
      else { ctx.fillStyle = "#22c55e"; rr(ctx, -cw / 2 + 22, -ch / 2 + 22, 116, 116, 20); ctx.fill(); ctx.fillStyle = "#fff"; ctx.font = "700 60px Inter"; ctx.textAlign = "center"; ctx.fillText("♫", -cw / 2 + 80, 2); ctx.textAlign = "start"; }
      var tx = -cw / 2 + 162, maxT = cw - 162 - 70;
      ctx.fillStyle = "#0b1120"; ctx.font = "800 40px Inter, sans-serif";
      ctx.fillText(fit(ctx, L.title, maxT), tx, -22);
      ctx.fillStyle = "#64748b"; ctx.font = "600 32px Inter, sans-serif";
      ctx.fillText(fit(ctx, L.artist, maxT), tx, 28);
      ctx.fillStyle = "#22c55e";
      [30, 52, 38].forEach(function (h, i) { rr(ctx, cw / 2 - 64 + i * 16, -h / 2, 10, h, 5); ctx.fill(); });
    }
    ctx.restore();
  }
  function fit(ctx, s, max) { if (ctx.measureText(s).width <= max) return s; while (s.length > 1 && ctx.measureText(s + "…").width > max) s = s.slice(0, -1); return s + "…"; }

  function compose() {
    var c = document.createElement("canvas"); c.width = W; c.height = H;
    var ctx = c.getContext("2d");
    drawBg(ctx, 1);
    var musicL = state.layers.find(function (L) { return L.kind === "music"; });
    var ready = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
    return ready.then(function () { return musicL && musicL.cover ? loadImg(musicL.cover) : null; }).then(function (cover) {
      state.layers.forEach(function (L) { if (!L.el.hidden) drawLayer(ctx, L, cover); });
      return new Promise(function (res) { c.toBlob(res, "image/jpeg", 0.9); });
    });
  }

  E.share.addEventListener("click", function () {
    if (!state || !state.mode) return;
    if (state.mode === "text" && !state.layers.length) { openTexter(null); return; }
    E.publishing.hidden = false; E.share.disabled = true;
    compose().then(function (blob) {
      var fd = new FormData();
      fd.append("image", blob, "historia.jpg");
      if (state.music) { fd.append("audio_url", state.music.track.url); fd.append("audio_start", state.music.start); }
      var firstText = state.layers.find(function (L) { return L.kind === "text"; });
      fd.append("metadata", JSON.stringify({ v: 2, mode: state.mode, caption: firstText ? firstText.text.slice(0, 200) : "" }));
      return fetch(cfg.uploadUrl, { method: "POST", body: fd, headers: { "X-CSRFToken": cfg.csrf, "X-Requested-With": "XMLHttpRequest" }, credentials: "same-origin" });
    }).then(function (r) {
      if (!r.ok) throw r;
      state.dirty = false; E.audio.pause();
      window.location.reload();
    }).catch(function () {
      E.publishing.hidden = true; E.share.disabled = false;
      window.alert("No se pudo publicar la historia. Revisá tu conexión e intentá de nuevo.");
    });
  });

  document.addEventListener("keydown", function (e) {
    if (E.el.hidden || !E.texter.hidden) return;
    if (e.key === "Escape") { if ($$(".st-sheet.is-open", E.el).length) closeSheets(); else closeEditor(false); }
  });

  refreshTray();
  window.IgualoStories = { openEditor: openEditor, openViewer: openViewer };
})();
