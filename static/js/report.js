/* IGUALO · Ventana de reportes (anuncios y perfiles). */
(function () {
  "use strict";
  var ov = document.getElementById("rpModal");
  if (!ov) return;
  var form = ov.querySelector("[data-rp-form]"), done = ov.querySelector("[data-rp-done]");
  var err = ov.querySelector("[data-rp-error]"), desc = ov.querySelector("#rp-desc");
  var submit = ov.querySelector("[data-rp-submit]"), lastFocus = null;

  function open() {
    lastFocus = document.activeElement;
    form.hidden = false; done.hidden = true; err.hidden = true;
    ov.hidden = false; requestAnimationFrame(function () { ov.classList.add("is-open"); });
    document.documentElement.style.overflow = "hidden";
    if (window.lucide) window.lucide.createIcons();
    var first = ov.querySelector("input[name=reason]"); if (first) first.focus();
  }
  function close() {
    ov.classList.remove("is-open");
    setTimeout(function () { ov.hidden = true; }, 180);
    document.documentElement.style.overflow = "";
    if (lastFocus) lastFocus.focus();
  }
  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-report-open]")) { e.preventDefault(); open(); }
    else if (e.target.closest("[data-rp-close]") || e.target === ov) close();
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !ov.hidden) close(); });
  form.addEventListener("change", function () {
    var r = form.querySelector("input[name=reason]:checked");
    var other = r && r.value === "other";
    ov.querySelector("[data-rp-optional]").textContent = other ? "(obligatorio)" : "(opcional)";
    desc.required = other; err.hidden = true;
  });
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var r = form.querySelector("input[name=reason]:checked");
    if (!r) { err.textContent = "Elegí un motivo."; err.hidden = false; return; }
    if (r.value === "other" && desc.value.trim().length < 10) { err.textContent = "Contanos brevemente qué pasó (mínimo 10 caracteres)."; err.hidden = false; desc.focus(); return; }
    submit.disabled = true;
    fetch("/reportar/", {
      method: "POST", credentials: "same-origin", body: new FormData(form),
      headers: { "X-CSRFToken": form.querySelector("[name=csrfmiddlewaretoken]").value, "X-Requested-With": "XMLHttpRequest" }
    }).then(function (res) { return res.json().then(function (d) { return { ok: res.ok, d: d }; }); })
      .then(function (x) {
        submit.disabled = false;
        if (!x.ok) { err.textContent = x.d.message || "No se pudo enviar. Intentá de nuevo."; err.hidden = false; return; }
        if (x.d.updated) ov.querySelector("[data-rp-done-msg]").textContent = "Ya lo habías reportado: actualizamos tu reporte. Nuestro equipo lo va a revisar.";
        form.reset(); form.hidden = true; done.hidden = false;
        if (window.lucide) window.lucide.createIcons();
      })
      .catch(function () { submit.disabled = false; err.textContent = "No se pudo enviar. Revisá tu conexión."; err.hidden = false; });
  });
})();
