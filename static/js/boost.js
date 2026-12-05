/* IGUALO · Impulsar un anuncio con fichas ✦ */
(function () {
  "use strict";
  var modal = document.getElementById("boModal");
  if (!modal) return;
  var url = "", balance = parseInt(modal.querySelector("[data-bo-balance]").textContent, 10) || 0;
  var go = modal.querySelector("[data-bo-go]"), need = modal.querySelector("[data-bo-need]");
  var msg = modal.querySelector("[data-bo-msg]");
  var buyBase = modal.getAttribute("data-buy-url");

  function csrf() { var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/); return m ? decodeURIComponent(m[1]) : ""; }
  function selected() { return modal.querySelector("input[name=bo-option]:checked"); }
  function refresh() {
    var opt = selected(); if (!opt) return;
    var cost = +opt.getAttribute("data-cost");
    modal.querySelector("[data-bo-cost]").textContent = cost;
    go.lastChild.textContent = cost === 1 ? " ficha" : " fichas";
    var missing = cost - balance;
    go.hidden = missing > 0; need.hidden = missing <= 0;
    modal.querySelector("[data-bo-missing]").textContent = missing + (missing === 1 ? " ficha" : " fichas");
    msg.textContent = ""; msg.className = "bo-msg";
  }
  function open(btn) {
    url = btn.getAttribute("data-url");
    modal.querySelector("[data-bo-name]").textContent = btn.getAttribute("data-title") || "";
    var back = btn.getAttribute("data-back") || location.pathname;
    var buy = buyBase + "?next=" + encodeURIComponent(back);
    need.href = buy; modal.querySelector("[data-bo-buy]").href = buy;
    modal.hidden = false; document.documentElement.style.overflow = "hidden";
    refresh();
    var o = selected(); if (o) o.focus();
  }
  function close() { modal.hidden = true; document.documentElement.style.overflow = ""; }

  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-boost-open]");
    if (b) { e.preventDefault(); open(b); }
  });
  modal.addEventListener("click", function (e) { if (e.target === modal || e.target.closest("[data-bo-close]")) close(); });
  modal.addEventListener("change", refresh);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && !modal.hidden) close(); });

  go.addEventListener("click", function () {
    var opt = selected(); if (!opt || !url) return;
    go.disabled = true;
    fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" },
      body: new URLSearchParams({ option: opt.value })
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (d.ok) {
        msg.textContent = d.message + " ✨"; msg.className = "bo-msg is-ok";
        balance = d.balance;
        setTimeout(function () { location.reload(); }, 900);
      } else {
        go.disabled = false;
        msg.textContent = d.message || "No se pudo impulsar."; msg.className = "bo-msg is-err";
        if (d.buy_url) { need.href = d.buy_url; go.hidden = true; need.hidden = false; }
      }
    }).catch(function () { go.disabled = false; msg.textContent = "Sin conexión. Probá de nuevo."; msg.className = "bo-msg is-err"; });
  });
})();
