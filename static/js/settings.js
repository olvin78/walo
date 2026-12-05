/* IGUALO · Configuración: secciones, fotos, cambios sin guardar, mapa, plan y verificación. */
(function () {
  "use strict";
  var root = document.getElementById("cf");
  if (!root) return;
  var form = document.getElementById("profileForm");
  var toast = document.getElementById("cfToast");
  var toastTimer = null;

  function showToast(msg, error) {
    toast.querySelector("span").textContent = msg;
    toast.classList.toggle("is-error", !!error);
    toast.classList.add("is-on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toast.classList.remove("is-on"); }, 4200);
  }
  // Avisos del servidor (p. ej. "Cambios guardados")
  if (toast.querySelector("span").textContent.trim()) {
    toast.classList.add("is-on");
    toastTimer = setTimeout(function () { toast.classList.remove("is-on"); }, 4200);
  }

  /* ---------------- secciones (#perfil, #cuenta, #plan, #verificacion) ---------------- */
  var panes = Array.prototype.slice.call(root.querySelectorAll("[data-cf-pane]"));
  var navs = Array.prototype.slice.call(root.querySelectorAll("[data-cf-nav]"));
  var sectionField = root.querySelector("[data-cf-section-field]");
  var ALIASES = { "tab-verify": "verificacion", "tab-plan": "plan", "tab-security": "cuenta", "tab-general": "perfil" };

  function show(name, scroll) {
    name = ALIASES[name] || name;
    if (!panes.some(function (p) { return p.getAttribute("data-cf-pane") === name; })) name = "perfil";
    panes.forEach(function (p) { p.hidden = p.getAttribute("data-cf-pane") !== name; });
    navs.forEach(function (a) {
      var on = a.getAttribute("data-cf-nav") === name;
      a.classList.toggle("is-on", on);
      if (on) { a.setAttribute("aria-current", "page"); a.scrollIntoView({ block: "nearest", inline: "center" }); }
      else a.removeAttribute("aria-current");
    });
    if (sectionField) sectionField.value = name;
    if (name === "perfil") initMap();
    if (name !== "verificacion") stopCamera();
    if (scroll && window.innerWidth < 900) {
      var top = root.querySelector(".cf-main").getBoundingClientRect().top + window.scrollY - 140;
      if (window.scrollY > top) window.scrollTo({ top: top, behavior: "smooth" });
    }
  }
  navs.forEach(function (a) {
    a.addEventListener("click", function (e) {
      e.preventDefault();
      var name = a.getAttribute("data-cf-nav");
      history.replaceState(null, "", "#" + name);
      show(name, true);
    });
  });
  window.addEventListener("hashchange", function () { show(location.hash.slice(1)); });

  /* ---------------- cambios sin guardar ---------------- */
  var savebar = root.querySelector("[data-cf-savebar]");
  var tracked = Array.prototype.slice.call(form.querySelectorAll("input[name], textarea[name]")).filter(function (el) {
    return ["csrfmiddlewaretoken", "toggle_plan", "section"].indexOf(el.name) === -1 && el.type !== "submit";
  });
  var initial = {};
  tracked.forEach(function (el) { initial[el.name] = el.type === "file" ? "" : el.value; });
  var dirty = false, submitting = false;

  function check() {
    dirty = tracked.some(function (el) { return (el.type === "file" ? (el.files.length ? "x" : "") : el.value) !== initial[el.name]; });
    savebar.hidden = !dirty;
    document.body.classList.toggle("cf-has-savebar", dirty);
  }
  form.addEventListener("input", check);
  form.addEventListener("change", check);
  form.addEventListener("submit", function () { submitting = true; });
  window.addEventListener("beforeunload", function (e) {
    if (dirty && !submitting) { e.preventDefault(); e.returnValue = ""; }
  });
  root.querySelector("[data-cf-discard]").addEventListener("click", function () {
    submitting = true; location.reload();
  });
  root.querySelector("[data-cf-save]").addEventListener("click", function () {
    var b = this; setTimeout(function () { b.disabled = true; b.lastChild.textContent = " Guardando…"; }, 0);
  });

  /* ---------------- fotos ---------------- */
  var MAX_MB = 8;
  var originals = { cover: root.querySelector("[data-cf-cover]").style.backgroundImage, avatar: root.querySelector("[data-cf-avatar]").innerHTML };

  function setAvatar(src) {
    var box = root.querySelector("[data-cf-avatar]");
    var img = box.querySelector("img");
    var letter = box.querySelector("span");
    if (src) {
      if (!img) { img = document.createElement("img"); img.alt = ""; box.insertBefore(img, box.firstChild); }
      img.src = src; if (letter) letter.hidden = true;
    } else {
      if (img) img.remove();
      if (letter) letter.hidden = false;
      else { letter = document.createElement("span"); letter.textContent = (root.querySelector(".cf-hero-av").textContent || "?").trim().charAt(0); box.insertBefore(letter, box.firstChild); }
    }
  }

  root.querySelectorAll("[data-cf-file]").forEach(function (input) {
    input.addEventListener("change", function () {
      var kind = input.getAttribute("data-cf-file");
      var f = input.files && input.files[0];
      if (!f) return;
      if (!/^image\/(jpeg|png|webp)$/.test(f.type)) { input.value = ""; showToast("Usá una imagen JPG, PNG o WebP.", true); check(); return; }
      if (f.size > MAX_MB * 1024 * 1024) { input.value = ""; showToast("La imagen pesa más de " + MAX_MB + " MB.", true); check(); return; }
      var url = URL.createObjectURL(f);
      if (kind === "cover") root.querySelector("[data-cf-cover]").style.backgroundImage = "url(" + url + ")";
      else setAvatar(url);
      root.querySelector('[data-cf-remove-field="' + kind + '"]').value = "";
      root.querySelectorAll('[data-cf-remove="' + kind + '"]').forEach(function (b) { b.hidden = false; });
      check();
    });
  });
  root.querySelectorAll("[data-cf-remove]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var kind = btn.getAttribute("data-cf-remove");
      root.querySelector('[data-cf-file="' + kind + '"]').value = "";
      root.querySelector('[data-cf-remove-field="' + kind + '"]').value = "true";
      if (kind === "cover") root.querySelector("[data-cf-cover]").style.backgroundImage = "";
      else setAvatar(null);
      root.querySelectorAll('[data-cf-remove="' + kind + '"]').forEach(function (b) { b.hidden = true; });
      check();
    });
  });

  /* ---------------- descripción ---------------- */
  var bio = root.querySelector("[data-cf-bio]");
  var count = root.querySelector("[data-cf-count]");
  function bioCount() { count.textContent = bio.value.length + "/500"; count.classList.toggle("is-near", bio.value.length > 450); }
  bio.addEventListener("input", bioCount); bioCount();
  root.querySelectorAll("[data-cf-add]").forEach(function (b) {
    b.addEventListener("click", function () {
      var t = b.getAttribute("data-cf-add");
      if (bio.value.indexOf(t) !== -1) { showToast("Ya está en tu descripción"); return; }
      var v = bio.value.trim();
      bio.value = (v ? v + (/[.!?]$/.test(v) ? " " : ". ") : "") + t;
      bio.value = bio.value.slice(0, 500);
      bio.dispatchEvent(new Event("input", { bubbles: true }));
      bio.focus();
    });
  });

  /* ---------------- mapa ---------------- */
  var map = null, marker = null;
  var latInput = document.getElementById("latInput"), lngInput = document.getElementById("lngInput");
  var locInput = document.getElementById("locationInput");
  var status = root.querySelector("[data-cf-status]");

  function setStatus(msg, kind) { status.textContent = msg || ""; status.className = "cf-status" + (kind ? " is-" + kind : ""); }
  function setPoint(lat, lng, zoom) {
    latInput.value = lat.toFixed(6); lngInput.value = lng.toFixed(6);
    if (map) { marker.setLatLng([lat, lng]); map.flyTo([lat, lng], zoom || Math.max(map.getZoom(), 14), { duration: 0.9 }); }
    form.dispatchEvent(new Event("input"));
  }

  function initMap() {
    if (map) { setTimeout(function () { map.invalidateSize(); }, 60); return; }
    if (typeof L === "undefined") { window.addEventListener("load", initMap, { once: true }); return; }
    var lat = parseFloat(root.getAttribute("data-lat")) || 12.115;
    var lng = parseFloat(root.getAttribute("data-lng")) || -86.236;
    var has = !!root.getAttribute("data-lat");
    map = L.map("profileMap", { minZoom: 6, maxZoom: 18, scrollWheelZoom: false, attributionControl: false })
      .setView([lat, lng], has ? 15 : 8);
    // Satélite de Esri (sin clave), limpio: solo la foto y los nombres de los lugares.
    var ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/";
    ["World_Imagery", "Reference/World_Boundaries_and_Places"].forEach(function (path) {
      L.tileLayer(ESRI + path + "/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19, maxNativeZoom: 18 })
        .on("tileerror", function () { if (path === "World_Imagery") root.querySelector(".cf-map").classList.add("is-error"); })
        .addTo(map);
    });
    var icon = L.divIcon({ className: "cf-pin", html: "<span></span>", iconSize: [34, 44], iconAnchor: [17, 42] });
    marker = L.marker([lat, lng], { draggable: true, icon: icon }).addTo(map);
    marker.on("dragend", function () { var p = marker.getLatLng(); setPoint(p.lat, p.lng); });
    map.on("click", function (e) { setPoint(e.latlng.lat, e.latlng.lng); });
    map.on("focus", function () { map.scrollWheelZoom.enable(); });
    setTimeout(function () { map.invalidateSize(); }, 150);
  }

  /* Buscador de lugares: primero la lista local (ciudades, pueblos y barrios de Nicaragua,
     coordenadas reales de OpenStreetMap); si no está, Nominatim. */
  var places = null, placesLoading = null;
  var list = root.querySelector("[data-cf-places]");
  var hits = [], active = -1;
  var KIND = { c: "Ciudad", t: "Ciudad", v: "Pueblo", n: "Barrio" };
  function norm(t) { return (t || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9 ]/g, " ").replace(/\s+/g, " ").trim(); }
  function loadPlaces() {
    if (places || placesLoading) return placesLoading;
    placesLoading = fetch(root.getAttribute("data-places-url")).then(function (r) { return r.json(); }).then(function (d) {
      places = d.map(function (p) { return { name: p[0], lat: p[1], lng: p[2], kind: p[3], parent: p[4], key: norm(p[0]), pkey: norm(p[4]) }; });
      return places;
    }).catch(function () { places = []; return places; });
    return placesLoading;
  }
  function label(p) { return p.parent ? p.name + ", " + p.parent : p.name; }
  function findPlaces(q) {
    q = norm(q.replace(/,?\s*nicaragua\s*$/i, ""));
    if (!q || !places) return [];
    var parts = q.split(" ").filter(Boolean);
    var scored = [];
    for (var i = 0; i < places.length; i++) {
      var p = places[i], full = p.key + " " + p.pkey, s = -1;
      if (p.key === q) s = 0;
      else if (p.key.indexOf(q) === 0) s = 1;
      else if (parts.every(function (w) { return full.indexOf(w) !== -1; })) s = 2;
      if (s < 0) continue;
      scored.push({ p: p, s: s * 10 + "ctvn".indexOf(p.kind) * 2 + (p.kind === "t" ? 1 : 0) });
    }
    scored.sort(function (a, b) { return a.s - b.s || a.p.name.length - b.p.name.length; });
    return scored.slice(0, 7).map(function (x) { return x.p; });
  }
  function renderList() {
    list.innerHTML = "";
    hits.forEach(function (p, i) {
      var li = document.createElement("li");
      li.setAttribute("role", "option"); li.id = "cfPlace" + i;
      li.className = i === active ? "is-on" : "";
      var b = document.createElement("b"); b.textContent = p.name;
      var sm = document.createElement("small"); sm.textContent = KIND[p.kind] + (p.parent ? " · " + p.parent : "");
      li.appendChild(b); li.appendChild(sm);
      li.addEventListener("mousedown", function (e) { e.preventDefault(); pick(p); });
      list.appendChild(li);
    });
    list.hidden = !hits.length;
    locInput.setAttribute("aria-expanded", hits.length ? "true" : "false");
    if (active >= 0) locInput.setAttribute("aria-activedescendant", "cfPlace" + active); else locInput.removeAttribute("aria-activedescendant");
  }
  function closeList() { hits = []; active = -1; renderList(); }
  function pick(p) {
    locInput.value = label(p);
    closeList();
    setPoint(p.lat, p.lng, p.kind === "n" ? 16 : p.kind === "v" ? 15 : 14);
    setStatus("📍 " + label(p) + " · " + KIND[p.kind].toLowerCase(), "ok");
  }
  locInput.addEventListener("focus", loadPlaces);
  locInput.addEventListener("input", function () {
    loadPlaces().then(function () { hits = findPlaces(locInput.value); active = hits.length ? 0 : -1; renderList(); });
  });
  locInput.addEventListener("blur", function () { setTimeout(closeList, 120); });
  locInput.addEventListener("keydown", function (e) {
    if (e.key === "ArrowDown" && hits.length) { e.preventDefault(); active = (active + 1) % hits.length; renderList(); }
    else if (e.key === "ArrowUp" && hits.length) { e.preventDefault(); active = (active - 1 + hits.length) % hits.length; renderList(); }
    else if (e.key === "Escape" && hits.length) { e.stopPropagation(); closeList(); }
    else if (e.key === "Enter") { e.preventDefault(); if (hits.length && active >= 0) pick(hits[active]); else search(); }
  });

  function search() {
    var q = locInput.value.trim();
    if (!q) { locInput.focus(); return; }
    loadPlaces().then(function () {
      var local = findPlaces(q);
      if (local.length) { pick(local[0]); return; }
      remoteSearch(q);
    });
  }
  function remoteSearch(q) {
    setStatus("Buscando…");
    var full = /nicaragua/i.test(q) ? q : q + ", Nicaragua";
    fetch("https://nominatim.openstreetmap.org/search?format=json&addressdetails=1&countrycodes=ni&limit=5&q=" + encodeURIComponent(full))
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d || !d.length) { setStatus("No encontramos «" + q + "» en Nicaragua. Probá con otro nombre.", "err"); return; }
        var best = d[0], a = best.address || {};
        setPoint(parseFloat(best.lat), parseFloat(best.lon), 15);
        var place = a.road || a.suburb || a.neighbourhood || a.city || a.town || a.village || best.display_name.split(",")[0];
        var city = a.city || a.town || a.village || a.county || "";
        locInput.value = city && city !== place ? place + ", " + city : place;
        form.dispatchEvent(new Event("input"));
        setStatus("📍 " + best.display_name, "ok");
      })
      .catch(function () { setStatus("No se pudo buscar ahora. Revisá tu conexión.", "err"); });
  }
  root.querySelector("[data-cf-search]").addEventListener("click", search);

  root.querySelector("[data-cf-geo]").addEventListener("click", function () {
    if (!navigator.geolocation) { setStatus("Tu navegador no permite obtener la ubicación.", "err"); return; }
    setStatus("Obteniendo tu ubicación…");
    navigator.geolocation.getCurrentPosition(function (pos) {
      setPoint(pos.coords.latitude, pos.coords.longitude, 15);
      var la = pos.coords.latitude, ln = pos.coords.longitude;
      loadPlaces().then(function () {
        var best = null, bd = 1e9, k = Math.cos(la * Math.PI / 180);
        places.forEach(function (p) {
          var d = Math.pow(p.lat - la, 2) + Math.pow((p.lng - ln) * k, 2);
          if (d < bd) { bd = d; best = p; }
        });
        if (best && bd < 0.0009) { // ~3 km
          locInput.value = label(best); form.dispatchEvent(new Event("input"));
          setStatus("📍 Estás cerca de " + label(best), "ok");
        } else setStatus("📍 Ubicación actualizada. Escribí el nombre de tu barrio o ciudad.", "ok");
      });
    }, function () { setStatus("No diste permiso para usar tu ubicación.", "err"); }, { enableHighAccuracy: true, timeout: 10000 });
  });

  /* ---------------- plan (funciones usadas por los botones) ---------------- */
  function modal(id, open) {
    var m = document.getElementById(id);
    if (!m) return;
    m.classList.toggle("open", open);
    m.setAttribute("aria-hidden", open ? "false" : "true");
    document.documentElement.style.overflow = open ? "hidden" : "";
  }
  window.openUpgradeModal = function () { modal("planUpgradeModal", true); };
  window.closeUpgradeModal = function () { modal("planUpgradeModal", false); };
  window.openPlanModal = function () { modal("planChangeModal", true); };
  window.closePlanModal = function () { modal("planChangeModal", false); };
  window.submitPlanChange = function () {
    document.getElementById("toggle-plan-field").value = "1";
    submitting = true; form.submit();
  };
  root.querySelectorAll(".cf-modal").forEach(function (m) {
    m.addEventListener("click", function (e) { if (e.target === m) modal(m.id, false); });
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") root.querySelectorAll(".cf-modal.open").forEach(function (m) { modal(m.id, false); });
  });
  form.querySelectorAll('[name="stripe_pay"], [name="paypal_pay"]').forEach(function (b) {
    b.addEventListener("click", function () { submitting = true; });
  });

  /* ---------------- verificación: selfie guiada ----------------
     Comprobaciones en vivo (luz, cara centrada, distancia) y foto automática.
     La detección de caras (MediaPipe) corre en el navegador: la imagen no sale
     del dispositivo hasta tocar «Enviar». Si no carga, queda el modo básico. */
  var vf = root.querySelector("[data-vf]");
  var stream = null, shotData = null, loopId = null, detector = null, detectorTried = false;
  var okTicks = 0, counting = false, countTimer = null;
  function stopCamera() {
    if (loopId) { cancelAnimationFrame(loopId); loopId = null; }
    clearTimeout(countTimer); counting = false;
    if (stream) { stream.getTracks().forEach(function (t) { t.stop(); }); stream = null; }
  }
  if (vf) {
    var video = document.getElementById("webcam");
    var steps = vf.querySelectorAll("[data-vf-step]");
    var hint = vf.querySelector("[data-vf-hint]"), ring = vf.querySelector("[data-vf-ring]");
    var countEl = vf.querySelector("[data-vf-count]"), modeEl = vf.querySelector("[data-vf-mode]");
    var probe = document.createElement("canvas"); probe.width = 48; probe.height = 36;
    var pctx = probe.getContext("2d", { willReadFrequently: true });
    var MP = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14";

    function go(name) {
      steps.forEach(function (s) { s.hidden = s.getAttribute("data-vf-step") !== name; });
      vf.setAttribute("data-at", name);
    }
    function setCheck(name, state) { // state: true | false | null (no disponible)
      var li = vf.querySelector('[data-vf-check="' + name + '"]');
      li.classList.toggle("is-ok", state === true); li.classList.toggle("is-bad", state === false); li.classList.toggle("is-na", state === null);
    }
    function loadDetector() {
      if (detectorTried) return Promise.resolve(detector);
      detectorTried = true;
      var timeout = new Promise(function (_, rej) { setTimeout(function () { rej(new Error("timeout")); }, 9000); });
      var load = import(MP + "/vision_bundle.mjs").then(function (m) {
        return m.FilesetResolver.forVisionTasks(MP + "/wasm").then(function (fs) {
          return m.FaceDetector.createFromOptions(fs, {
            baseOptions: { modelAssetPath: "https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite" },
            runningMode: "VIDEO", minDetectionConfidence: 0.6
          });
        });
      });
      return Promise.race([load, timeout]).then(function (d) { detector = d; return d; }).catch(function () { detector = null; return null; });
    }

    function brightness() {
      var vw = video.videoWidth, vh = video.videoHeight;
      pctx.drawImage(video, vw * .25, vh * .15, vw * .5, vh * .6, 0, 0, 48, 36);
      var d = pctx.getImageData(0, 0, 48, 36).data, sum = 0;
      for (var i = 0; i < d.length; i += 4) sum += d[i] * .299 + d[i + 1] * .587 + d[i + 2] * .114;
      return sum / (d.length / 4);
    }

    var lastT = 0;
    function tick(t) {
      loopId = requestAnimationFrame(tick);
      if (t - lastT < 140 || !video.videoWidth) return;
      lastT = t;
      var lum = brightness();
      var light = lum > 70 && lum < 215;
      var msg = !light ? (lum <= 70 ? "Buscá más luz 💡" : "Hay demasiada luz de frente") : "";
      var face = null, dist = null;
      if (detector) {
        var res = detector.detectForVideo(video, performance.now());
        var dets = (res && res.detections) || [];
        if (dets.length > 1) { face = false; msg = msg || "Que salga solo una persona"; }
        else if (!dets.length) { face = false; dist = false; msg = msg || "Ubicá tu cara dentro del círculo"; }
        else {
          var b = dets[0].boundingBox, vw = video.videoWidth, vh = video.videoHeight;
          var cx = (b.originX + b.width / 2) / vw, cy = (b.originY + b.height / 2) / vh;
          face = Math.abs(cx - .5) < .12 && Math.abs(cy - .46) < .15;
          var size = b.width / Math.min(vw, vh);
          dist = size > .2 && size < .62;
          msg = msg || (!face ? "Centrá tu cara en el círculo" : size <= .2 ? "Acercate un poco" : size >= .62 ? "Alejate un poco" : "");
        }
      }
      setCheck("light", light); setCheck("face", detector ? face : null); setCheck("dist", detector ? dist : null);
      var checks = detector ? [light, face, dist] : [light];
      var okN = checks.filter(Boolean).length;
      ring.style.strokeDasharray = Math.round(100 * okN / checks.length) + " 100";
      var allOk = okN === checks.length;
      ring.classList.toggle("is-ok", allOk);
      if (!allOk) {
        okTicks = 0;
        if (counting) { counting = false; clearTimeout(countTimer); countEl.textContent = ""; }
        hint.textContent = msg; hint.classList.remove("is-ok");
        return;
      }
      if (!detector) { hint.textContent = "Buena luz ✓ Mirá a la cámara y tocá «Tomar foto»"; hint.classList.add("is-ok"); return; }
      hint.textContent = "¡Perfecto! No te muevas…"; hint.classList.add("is-ok");
      okTicks++;
      if (okTicks >= 4 && !counting) countdown(3);
    }
    function countdown(n) {
      counting = true; countEl.textContent = n; countEl.classList.remove("is-pop"); void countEl.offsetWidth; countEl.classList.add("is-pop");
      countTimer = setTimeout(function () {
        if (!counting) return;
        if (n > 1) countdown(n - 1); else { countEl.textContent = ""; counting = false; snap(); }
      }, 750);
    }

    function startCamera() {
      go("camera");
      hint.textContent = "Preparando la cámara…"; hint.classList.remove("is-ok");
      modeEl.textContent = "";
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        go("intro"); showToast("Tu navegador no permite usar la cámara. Subí una selfie.", true); return;
      }
      navigator.mediaDevices.getUserMedia({ video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 960 } }, audio: false })
        .then(function (s) {
          stream = s; video.srcObject = s;
          return video.play().catch(function () {});
        })
        .then(function () {
          if (!stream) return;
          hint.textContent = "Cargando el detector de caras…";
          return loadDetector().then(function (d) {
            modeEl.textContent = d ? "Detección de cara activa: la foto se toma sola cuando todo está bien." : "Modo básico: revisamos la luz; tomá la foto vos.";
            if (stream && !loopId) loopId = requestAnimationFrame(tick);
          });
        })
        .catch(function () {
          stopCamera(); go("intro");
          showToast("No pudimos usar la cámara. Revisá los permisos o subí una selfie.", true);
        });
    }

    function toJpeg(source, w, h, mirror) {
      var c = document.getElementById("canvas"), scale = Math.min(1, 1280 / Math.max(w, h));
      c.width = Math.round(w * scale); c.height = Math.round(h * scale);
      var ctx = c.getContext("2d");
      ctx.save(); if (mirror) { ctx.translate(c.width, 0); ctx.scale(-1, 1); }
      ctx.drawImage(source, 0, 0, c.width, c.height); ctx.restore();
      return c.toDataURL("image/jpeg", 0.9);
    }
    function review(data) {
      shotData = data;
      vf.querySelector("[data-vf-shot]").src = data;
      var st = vf.querySelector("[data-vf-status]"); st.textContent = ""; st.className = "cf-status";
      go("review");
    }
    function snap() {
      if (!video.videoWidth) return;
      var flash = vf.querySelector("[data-vf-flash]"); flash.classList.remove("is-on"); void flash.offsetWidth; flash.classList.add("is-on");
      var data = toJpeg(video, video.videoWidth, video.videoHeight, true);
      stopCamera(); review(data);
    }

    vf.querySelector("[data-vf-start]").addEventListener("click", startCamera);
    vf.querySelector("[data-vf-snap]").addEventListener("click", function () { clearTimeout(countTimer); counting = false; snap(); });
    vf.querySelector("[data-vf-cancel]").addEventListener("click", function () { stopCamera(); go("intro"); });
    vf.querySelector("[data-vf-retake]").addEventListener("click", startCamera);
    vf.querySelector("[data-vf-file]").addEventListener("change", function () {
      var f = this.files && this.files[0]; if (!f) return;
      if (!/^image\//.test(f.type)) { showToast("Elegí una imagen.", true); return; }
      var img = new Image();
      img.onload = function () { review(toJpeg(img, img.naturalWidth, img.naturalHeight, false)); URL.revokeObjectURL(img.src); };
      img.onerror = function () { showToast("No pudimos leer esa imagen.", true); };
      img.src = URL.createObjectURL(f);
      this.value = "";
    });
    vf.querySelector("[data-vf-send]").addEventListener("click", function () {
      if (!shotData) return;
      var b = this, st = vf.querySelector("[data-vf-status]");
      b.disabled = true; st.textContent = "Enviando…"; st.className = "cf-status";
      var fd = new FormData();
      fd.append("image", shotData);
      fd.append("csrfmiddlewaretoken", form.querySelector("[name=csrfmiddlewaretoken]").value);
      fetch(root.getAttribute("data-verify-url"), { method: "POST", body: fd, credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" } })
        .then(function (r) { return r.json(); })
        .then(function (d) {
          b.disabled = false;
          if (d.status === "success") { if (d.message) vf.querySelector("[data-vf-done-msg]").textContent = d.message; go("done"); }
          else { st.textContent = d.message || "No se pudo enviar. Probá de nuevo."; st.className = "cf-status is-err"; }
        })
        .catch(function () { b.disabled = false; st.textContent = "Sin conexión. Probá de nuevo."; st.className = "cf-status is-err"; });
    });
    go("intro");
  }

  show(location.hash.slice(1));
})();
