/* Entrar / registrarse / recuperar contraseña */
(function () {
  var root = document.querySelector(".au");
  if (!root) return;

  /* Textos de ayuda dentro de los campos */
  var ph = {
    login: "tu@correo.com o tu usuario", email: "tu@correo.com", username: "ej. maria_lopez",
    password: "Tu contraseña", password1: "Mínimo 8 caracteres", password2: "Escribila otra vez"
  };
  root.querySelectorAll(".au-input input").forEach(function (inp) {
    if (ph[inp.name]) inp.placeholder = ph[inp.name];
    if (inp.name === "login" || inp.name === "email") { inp.autocomplete = inp.name === "email" ? "email" : "username"; inp.setAttribute("autocapitalize", "none"); }
    inp.addEventListener("input", function () { var f = inp.closest(".au-field"); if (f) f.classList.remove("has-error"); });
  });

  /* Ver / ocultar contraseña */
  root.querySelectorAll("[data-au-eye]").forEach(function (b) {
    b.addEventListener("click", function () {
      var inp = b.parentNode.querySelector("input"), show = inp.type === "password";
      inp.type = show ? "text" : "password";
      b.setAttribute("aria-label", show ? "Ocultar contraseña" : "Mostrar contraseña");
      b.innerHTML = '<i data-lucide="' + (show ? "eye-off" : "eye") + '"></i>';
      if (window.lucide) lucide.createIcons();
      inp.focus();
    });
  });

  /* Nombre de usuario: sugerencia desde el correo + «libre / ocupado» al momento, como en X */
  var email = root.querySelector("input[name=email]"), user = root.querySelector("input[name=username]");
  var ubox = root.querySelector("[data-au-user]");
  if (email && user && ubox) {
    var touched = !!user.value, utimer = null, ureq = 0;
    var stat = ubox.querySelector("[data-au-ustat]"), sug = ubox.querySelector("[data-au-usug]"), list = ubox.querySelector("[data-au-usug-list]");
    var hint = ubox.querySelector(".au-hint"), field = ubox.querySelector(".au-field");
    function show(d) {
      var st = d.status;
      field.classList.toggle("is-free", st === "free");
      field.classList.toggle("is-taken", st === "taken" || st === "invalid" || st === "short" || st === "long");
      stat.hidden = !d.message;
      stat.className = "au-ustat " + (d.ok ? "is-ok" : "is-bad");
      stat.textContent = d.message ? (d.ok ? "✓ " : "✕ ") + d.message : "";
      if (hint) hint.hidden = !!d.message;
      var s = d.suggestions || [];
      sug.hidden = !s.length;
      list.innerHTML = "";
      s.forEach(function (name) {
        var b = document.createElement("button");
        b.type = "button"; b.className = "au-chip-u"; b.textContent = "@" + name;
        b.addEventListener("click", function () { user.value = name; touched = true; check(); user.focus(); });
        list.appendChild(b);
      });
    }
    function check() {
      clearTimeout(utimer);
      utimer = setTimeout(function () {
        var n = ++ureq;
        var q = "?u=" + encodeURIComponent(user.value.trim()) + "&email=" + encodeURIComponent(email.value.trim());
        fetch(ubox.getAttribute("data-url") + q, { credentials: "same-origin" })
          .then(function (r) { return r.json(); })
          .then(function (d) { if (n === ureq) show(d); })
          .catch(function () {});
      }, 320);
    }
    user.addEventListener("input", function () { touched = true; check(); });
    email.addEventListener("input", function () {
      if (touched) return;
      user.value = (email.value.split("@")[0] || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9_.]/g, "").slice(0, 24);
      if (user.value) check();
    });
    if (user.value) check();
  }

  /* Medidor de seguridad + coincidencia */
  var p1 = root.querySelector("input[name=password1]"), p2 = root.querySelector("input[name=password2]");
  var meter = root.querySelector("[data-au-meter]"), match = root.querySelector("[data-au-match]");
  function score(v) {
    var s = 0;
    if (v.length >= 8) s++;
    if (v.length >= 12) s++;
    if (/[a-z]/.test(v) && /[A-Z]/.test(v)) s++;
    if (/\d/.test(v)) s++;
    if (/[^A-Za-z0-9]/.test(v)) s++;
    if (v.length < 8) s = Math.min(s, 1);
    return Math.max(1, Math.min(4, s));
  }
  function check() {
    if (meter && p1) {
      meter.hidden = !p1.value;
      var lv = score(p1.value);
      meter.setAttribute("data-lv", lv);
      meter.querySelector("[data-au-meter-txt]").textContent = ["", "Muy débil", "Débil", "Buena", "¡Muy segura!"][lv];
    }
    if (match && p1 && p2) {
      match.hidden = !p2.value;
      var ok = p1.value === p2.value;
      match.className = "au-match " + (ok ? "is-ok" : "is-bad");
      match.textContent = ok ? "✓ Las contraseñas coinciden" : "Las contraseñas no coinciden todavía";
    }
  }
  if (p1) p1.addEventListener("input", check);
  if (p2) p2.addEventListener("input", check);

  /* Botón con «cargando» al enviar */
  root.querySelectorAll("[data-au-form], .au-google-form").forEach(function (f) {
    f.addEventListener("submit", function () {
      var b = f.querySelector("button[type=submit]");
      if (b) setTimeout(function () { b.classList.add("is-busy"); b.disabled = true; }, 0);
    });
  });

  /* Foco en el primer campo con error (o el primero) en ordenador */
  var first = root.querySelector(".au-field.has-error input") || (window.matchMedia("(min-width: 981px)").matches && root.querySelector(".au-input input"));
  if (first) first.focus({ preventScroll: true });
})();
