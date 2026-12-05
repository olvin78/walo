/* IGUALO · Mensajes: buscador y filtros de la lista de conversaciones. */
(function () {
  "use strict";
  var list = document.querySelector("[data-mx-list]");
  if (!list) return;
  var input = document.querySelector("[data-mx-search]");
  var buttons = Array.prototype.slice.call(document.querySelectorAll("[data-mx-filter]"));
  var rows = Array.prototype.slice.call(list.querySelectorAll(".mx-row-wrap"));
  var empty = list.querySelector(".mx-no-results");
  var filter = "all";

  function norm(t) { return (t || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); }

  function apply() {
    var q = norm(input ? input.value.trim() : "");
    var shown = 0;
    rows.forEach(function (r) {
      var ok = (!q || norm(r.getAttribute("data-search")).indexOf(q) !== -1) &&
        (filter === "all" ||
         (filter === "unread" && r.getAttribute("data-unread") === "1") ||
         (filter === r.getAttribute("data-kind")));
      r.hidden = !ok;
      if (ok) shown++;
    });
    if (empty) empty.hidden = !rows.length || shown > 0;
  }

  if (input) input.addEventListener("input", apply);
  buttons.forEach(function (b) {
    b.addEventListener("click", function () {
      filter = b.getAttribute("data-mx-filter");
      buttons.forEach(function (x) {
        x.classList.toggle("is-active", x === b);
        x.setAttribute("aria-selected", x === b ? "true" : "false");
      });
      apply();
    });
  });
  // ?f=sell / ?f=unread … abre la lista ya filtrada (p. ej. desde "Mis anuncios")
  var initial = new URLSearchParams(location.search).get("f");
  buttons.forEach(function (b) { if (initial && b.getAttribute("data-mx-filter") === initial) b.click(); });

  // Conservar la posición de la columna izquierda al cambiar de chat
  var side = document.querySelector(".mx-side");
  var KEY = "igualo_mx_scroll";
  try {
    var saved = JSON.parse(sessionStorage.getItem(KEY) || "null");
    if (saved) { list.scrollTop = saved.list || 0; if (side) side.scrollTop = saved.side || 0; }
  } catch (e) {}
  list.addEventListener("click", function (e) {
    if (!e.target.closest(".mx-row")) return;
    try { sessionStorage.setItem(KEY, JSON.stringify({ list: list.scrollTop, side: side ? side.scrollTop : 0 })); } catch (err) {}
  });

  // En el chat (escritorio), asegurar que la conversación activa se vea
  var active = list.querySelector(".mx-row.is-active");
  if (active && active.scrollIntoView) active.scrollIntoView({ block: "nearest" });
})();

/* IGUALO · Eliminar chat "solo para mí" con confirmación (bandeja y barra lateral). */
(function () {
  "use strict";
  function csrf() {
    var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    var el = document.querySelector("[name=csrfmiddlewaretoken]");
    return m ? decodeURIComponent(m[1]) : (el ? el.value : "");
  }
  function esc(s) { return String(s || "").replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }

  function deleteChat(id, name, onCancel) {
    var who = name || "esta persona";
    var ov = document.createElement("div");
    ov.className = "msg-actions-overlay is-active mx-confirm-ov";
    ov.innerHTML =
      '<div class="msg-actions-sheet mx-confirm" role="dialog" aria-modal="true">' +
      '<span class="mx-confirm-ic"><i data-lucide="trash-2"></i></span>' +
      '<p class="msg-actions-title">¿Eliminar el chat con ' + esc(who) + '?</p>' +
      '<p class="msg-actions-note">Se elimina solo para vos. ' + esc(who) + ' seguirá viendo la conversación. Si te vuelve a escribir, el chat reaparecerá con los mensajes nuevos.</p>' +
      '<button type="button" class="msg-action-btn msg-action-btn--danger mx-confirm-btn" data-ok><i data-lucide="trash-2"></i> Eliminar chat</button>' +
      '<button type="button" class="msg-action-cancel" data-cancel>Cancelar</button></div>';
    document.body.appendChild(ov);
    if (window.lucide) window.lucide.createIcons();
    var close = function (cancelled) { ov.remove(); if (cancelled && onCancel) onCancel(); };
    ov.addEventListener("click", function (e) {
      if (e.target === ov || e.target.closest("[data-cancel]")) return close(true);
      var ok = e.target.closest("[data-ok]");
      if (!ok) return;
      ok.disabled = true;
      fetch("/mensajes/eliminar/" + id + "/", {
        method: "POST", credentials: "same-origin",
        headers: { "X-CSRFToken": csrf(), "X-Requested-With": "XMLHttpRequest" }
      }).then(function (r) { return r.json(); }).then(function (d) {
        if (d.status !== "success") throw d;
        close(false);
        // Si es el chat abierto, volver a la bandeja
        if (String(window.CONVERSATION_ID) === String(id)) { window.location.href = "/mensajes/"; return; }
        var row = document.getElementById("conv-" + id);
        if (row) { row.classList.add("is-leaving"); setTimeout(function () { row.remove(); }, 260); }
      }).catch(function () { ok.disabled = false; alert("No se pudo eliminar el chat. Intentá de nuevo."); });
    });
    document.addEventListener("keydown", function k(e) { if (e.key === "Escape") { close(true); document.removeEventListener("keydown", k); } });
  }

  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-del-chat]");
    if (!b) return;
    e.preventDefault(); e.stopPropagation();
    deleteChat(b.dataset.delChat, b.dataset.name);
  });
  window.IgualoChats = { deleteChat: deleteChat };
})();
