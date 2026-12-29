/* Notificaciones push: activar, apagar y mantener al día este aparato. */
(function () {
  'use strict';
  var cfg = document.getElementById('igualo-push').dataset;
  var can = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  var ios = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  var app = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  var pref = 'igualo_push_' + cfg.user, LATER = 'igualo_push_later';
  function get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

  async function current() {
    if (!can) return null;
    var reg = await navigator.serviceWorker.getRegistration('/');
    return reg ? reg.pushManager.getSubscription() : null;
  }
  async function post(url, data) {
    var r = await fetch(url, { method: 'POST', credentials: 'same-origin', body: JSON.stringify(data),
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cfg.csrf } });
    if (!r.ok || r.redirected) throw new Error('servidor');
  }
  async function turnOn(welcome) {
    await navigator.serviceWorker.register(cfg.worker, { scope: '/' });
    var reg = await navigator.serviceWorker.ready;
    var opts = { userVisibleOnly: true, applicationServerKey: cfg.key }, sub;
    try { sub = await reg.pushManager.subscribe(opts); }
    catch (e) { // había un alta con otra clave
      var old = await reg.pushManager.getSubscription();
      if (!old) throw e;
      await old.unsubscribe();
      sub = await reg.pushManager.subscribe(opts);
    }
    await post(cfg.on, Object.assign(sub.toJSON(), { welcome: !!welcome }));
    set(pref, 'on');
  }
  async function turnOff() {
    var sub = await current();
    set(pref, 'off');
    if (sub) { try { await post(cfg.off, { endpoint: sub.endpoint }); } finally { await sub.unsubscribe(); } }
  }

  // Sin sesión: este aparato deja de recibir los avisos de quien salió
  if (!cfg.user) { current().then(function (s) { if (s) s.unsubscribe(); }).catch(function () {}); return; }

  var boxes = [].slice.call(document.querySelectorAll('[data-push]'));
  var news = document.querySelector('[data-push-news]');
  function paint(state, note) {
    if (news) news.hidden = state !== 'on';
    var text = { on: 'Activadas: te avisamos aunque la página esté cerrada.', off: 'Mensajes, ofertas, bajadas de precio y publicaciones nuevas, aunque la página esté cerrada.',
      ios: 'En iPhone: tocá Compartir → «Agregar a inicio», abrí IGUALO desde ese icono y activalas ahí.',
      denied: 'Están bloqueadas. Permitilas en los ajustes de tu navegador para igualo.com.',
      none: 'Este navegador no las permite. Probá con Chrome, Edge o Firefox.' }[state];
    boxes.forEach(function (b) {
      var ask = b.hasAttribute('data-push-ask'), btn = b.querySelector('[data-push-btn]');
      b.querySelector('[data-push-text]').textContent = note || text;
      btn.hidden = state !== 'on' && state !== 'off';
      btn.disabled = false;
      btn.textContent = state === 'on' ? 'Desactivar' : 'Activar';
      btn.dataset.state = state;
      b.hidden = ask && !note && ((state !== 'off' && state !== 'ios') || Date.now() < Number(get(LATER) || 0));
    });
  }
  async function refresh() {
    if (!can) return paint(ios && !app ? 'ios' : 'none');
    if (Notification.permission === 'denied') return paint('denied');
    var sub = await current();
    paint(sub && Notification.permission === 'granted' ? 'on' : 'off');
  }
  boxes.forEach(function (b) {
    b.querySelector('[data-push-btn]').addEventListener('click', async function () {
      var btn = this, on = btn.dataset.state === 'on';
      btn.disabled = true;
      try {
        if (on) await turnOff();
        else if (await Notification.requestPermission() === 'granted') await turnOn(true);
        await refresh();
      } catch (e) { paint(on ? 'on' : 'off', 'No se pudo cambiar. Revisá tu conexión y probá otra vez.'); }
    });
    var x = b.querySelector('[data-push-close]');
    if (x) x.addEventListener('click', function () { set(LATER, String(Date.now() + 14 * 864e5)); b.hidden = true; });
  });
  if (news) news.querySelector('[data-news-btn]').addEventListener('click', async function () {
    var on = this.dataset.on !== '1';
    this.disabled = true;
    try {
      await post(news.dataset.pushNews, { on: on });
      this.dataset.on = on ? '1' : '0';
      this.textContent = on ? 'Desactivar' : 'Activar';
    } catch (e) { news.querySelector('[data-news-text]').textContent = 'No se pudo cambiar. Revisá tu conexión y probá otra vez.'; }
    this.disabled = false;
  });
  (async function () {
    // Una vez por visita: renueva el alta (los navegadores la cambian) si la persona las tenía activadas
    if (can && Notification.permission === 'granted' && get(pref) === 'on') {
      try {
        var k = 'push_ok_' + cfg.user;
        if (sessionStorage.getItem(k) !== '1' || !(await current())) { await turnOn(false); sessionStorage.setItem(k, '1'); }
      } catch (e) {}
    }
    refresh().catch(function () {});
  })();
})();
