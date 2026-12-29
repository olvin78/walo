/* Chat ✦ que filtra los anuncios. En Explorar (tarjeta del panel de filtros) los anuncios cambian
   al instante; en la portada (popup) lleva a Explorar con la conversación.
   La conversación vive solo en memoria: al recargar, se borra. */
(function () {
  'use strict';
  const box = document.querySelector('[data-ia]');
  if (!box) return;
  const popup = typeof box.showModal === 'function';
  const $ = (s) => box.querySelector(s);
  const input = $('[data-ia-input]'), log = $('[data-ia-log]'), send = $('[data-ia-send]');
  const HANDOFF = 'igualo_ia';
  let csrf = '', turns = [], context = '', since = 0;

  if (!popup) {
    // Viene de la portada: se recoge una sola vez, así una recarga empieza de cero
    try { turns = JSON.parse(sessionStorage.getItem(HANDOFF)) || []; sessionStorage.removeItem(HANDOFF); } catch (e) { turns = []; }
    // Página ya filtrada pero sin conversación: "más baratos" se refiere a lo que se ve
    if (!turns.length) context = (new URLSearchParams(location.search).get('any') || '').replace(/,/g, ' ');
  }

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  function bubble(t) {
    const b = el('div', 'ia-msg ' + (t.me ? 'is-me' : 'is-bot'), t.text);
    if (t.alt) {
      const a = el('a', '', t.altLabel);
      a.href = t.alt;
      a.addEventListener('click', (e) => { e.preventDefault(); go(t.alt); });
      b.append(a);
    } else if (t.source) {
      const a = el('a', '', 'Fuente: ' + t.sourceLabel);
      a.href = t.source; a.target = '_blank'; a.rel = 'noopener noreferrer';
      b.append(a);
    } else if (t.count && !popup) {
      const s = el('button', 'ia-see', t.count === 1 ? 'Ver el anuncio' : 'Ver los ' + t.count + ' anuncios');
      s.type = 'button';
      s.addEventListener('click', () => window.igualoExplore && window.igualoExplore.showResults());
      b.append(s);
    }
    log.append(b);
    // Arriba queda la última pregunta y debajo su respuesta; lo anterior, subiendo
    const asked = [...log.querySelectorAll('.is-me')].pop();
    log.scrollTop = asked ? asked.offsetTop - 6 : 0;
    return b;
  }
  // Cápsula en reposo; se abre al escribir o si ya hay conversación
  function shape() { log.parentNode.classList.toggle('is-open', turns.length > 0 || input.value.trim() !== ''); }

  function say(t) { turns.push(t); return bubble(t); }
  turns.forEach(bubble);
  shape();

  async function connect() {
    const r = await fetch(box.dataset.url, { credentials: 'same-origin' });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    csrf = (await r.json()).csrf;
  }

  function go(url) {
    if (!popup && window.igualoExplore) return window.igualoExplore.go(url);
    try { sessionStorage.setItem(HANDOFF, JSON.stringify(turns.slice(-20))); } catch (e) { /* sin almacenamiento */ }
    location.href = url;
  }

  async function ask(text) {
    text = text.trim();
    if (send.disabled) { input.focus(); return; }
    if (!text) { // nada escrito: todos los anuncios, y lo próximo empieza de cero
      since = turns.length; context = '';
      if (!popup && window.igualoExplore) window.igualoExplore.showAll(); else location.href = '/explorar/';
      return;
    }
    const history = turns.slice(since).map((t) => ({ role: t.me ? 'user' : 'assistant', text: t.text }));
    if (context) history.unshift({ role: 'user', text: context });
    say({ me: true, text });
    input.value = ''; shape();
    send.disabled = true;
    const wait = bubble({ text: '' });
    const dots = el('span', 'ia-dots');
    dots.append(el('i'), el('i'), el('i'));
    wait.append(dots);
    let reply, url = '';
    try {
      if (!csrf) await connect();
      const r = await fetch(box.dataset.url, {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
        body: JSON.stringify({ message: text, history: history.slice(-10) }),
      });
      if (r.status === 403) csrf = '';
      const d = await r.json();
      if (!r.ok) throw Object.assign(new Error('HTTP ' + r.status), { friendly: d.error });
      reply = { text: d.message, count: d.count, alt: d.url_alt, altLabel: d.label_alt, source: d.source, sourceLabel: d.source_label };
      url = d.url;
    } catch (e) {
      reply = { text: e.friendly || 'No pude responder ahora. Intentá de nuevo en un momento.' };
    }
    wait.remove();
    say(reply);
    send.disabled = false;
    input.focus({ preventScroll: true });
    if (url) go(url);
  }

  send.addEventListener('click', () => ask(input.value));
  input.parentNode.addEventListener('click', (e) => { if (e.target === input.parentNode) input.focus(); });
  input.addEventListener('input', shape);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(input.value); }
  });
  // El formulario de filtros se envía solo con cada "change": este texto no es un filtro
  input.addEventListener('change', (e) => e.stopPropagation());

  if (!popup) return;
  document.querySelectorAll('[data-ia-open]').forEach((b) => b.addEventListener('click', (e) => {
    e.preventDefault();
    const typed = b.closest('form') && b.closest('form').querySelector('input[type=search]');
    if (typed && typed.value.trim() && !input.value) input.value = typed.value.trim();
    shape();
    box.showModal();
    input.focus();
  }));
  $('[data-ia-close]').addEventListener('click', () => box.close());
  const outside = (e) => {
    const r = box.getBoundingClientRect();
    return e.target === box && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom);
  };
  let downOutside = false; // no cerrar al soltar fuera una selección de texto
  box.addEventListener('mousedown', (e) => { downOutside = outside(e); });
  box.addEventListener('click', (e) => { if (downOutside && outside(e)) box.close(); });
})();
