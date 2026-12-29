"""Notificaciones push: alta y baja del aparato, service worker y datos para instalar la web."""
import base64
import json

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, JsonResponse
from django.templatetags.static import static
from django.views.decorators.http import require_GET, require_POST

from . import push
from .models import Profile, PushSubscription


def _key_ok(value, size):
    try:
        return isinstance(value, str) and len(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))) == size
    except ValueError:
        return False


def _body(request):
    try:
        data = json.loads(request.body)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


@login_required
@require_POST
def push_subscribe(request):
    data = _body(request)
    endpoint = data.get("endpoint")
    keys = data.get("keys") if isinstance(data.get("keys"), dict) else {}
    if not push.public_key():
        return JsonResponse({"ok": False}, status=503)
    if not (isinstance(endpoint, str) and push.valid_endpoint(endpoint)
            and _key_ok(keys.get("p256dh"), 65) and _key_ok(keys.get("auth"), 16)):
        return JsonResponse({"ok": False}, status=400)
    # Si otra persona usaba este mismo navegador, el aparato pasa a quien está dentro ahora
    PushSubscription.objects.update_or_create(
        endpoint=endpoint, defaults={"user": request.user, "p256dh": keys["p256dh"], "auth": keys["auth"]})
    old = PushSubscription.objects.filter(user=request.user).order_by("-pk").values_list("pk", flat=True)[push.MAX_DEVICES:]
    PushSubscription.objects.filter(pk__in=list(old)).delete()
    if data.get("welcome") is True:
        push.send_to_user(request.user.pk, {"title": "¡Listo! 🔔", "body": "Así te va a avisar IGUALO.",
                                            "url": "/notificaciones/", "tag": "bienvenida", "always": True})
    return JsonResponse({"ok": True})


@login_required
@require_POST
def push_unsubscribe(request):
    PushSubscription.objects.filter(user=request.user, endpoint=str(_body(request).get("endpoint", ""))).delete()
    return JsonResponse({"ok": True})


@login_required
@require_POST
def push_news(request):
    """Interruptor de «Publicaciones nuevas» en Configuración."""
    on = _body(request).get("on") is True
    Profile.objects.filter(user=request.user).update(push_news=on)
    return JsonResponse({"ok": True, "on": on})


SW = """/* IGUALO: recibe los avisos con la página cerrada. No guarda páginas ni datos. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('push', (e) => {
  let d = {};
  try { d = e.data.json(); } catch (err) {}
  e.waitUntil((async () => {
    const url = new URL(d.url || '/notificaciones/', self.location.origin);
    const safari = /^((?!chrome|android|firefox).)*safari/i.test(self.navigator.userAgent);
    if (!safari && !d.always) { // Safari exige mostrar siempre el aviso
      const open = await self.clients.matchAll({ type: 'window' });
      if (open.some((w) => w.focused && new URL(w.url).pathname === url.pathname)) return; // ya lo está viendo
    }
    await self.registration.showNotification(d.title || 'IGUALO', {
      body: d.body || '', icon: '__ICON__', badge: '__BADGE__', tag: d.tag || 'igualo', renotify: true, data: { url: url.href }
    });
  })());
});
self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const url = new URL(e.notification.data.url, self.location.origin);
  e.waitUntil((async () => {
    const open = await self.clients.matchAll({ type: 'window' });
    const same = open.find((w) => new URL(w.url).pathname === url.pathname);
    return same ? same.focus() : self.clients.openWindow(url.href);
  })());
});
"""


@require_GET
def push_worker(request):
    js = SW.replace("__ICON__", static("img/icon-192.png")).replace("__BADGE__", static("img/badge-96.png"))
    return HttpResponse(js, content_type="text/javascript; charset=utf-8",
                        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})


@require_GET
def web_manifest(request):
    return JsonResponse({
        "id": "/", "name": "IGUALO", "short_name": "IGUALO", "lang": "es",
        "description": "Comprá y vendé en Nicaragua.",
        "start_url": "/explorar/", "scope": "/", "display": "standalone",
        "background_color": "#070b14", "theme_color": "#0a3d2e",
        "icons": [{"src": static("img/icon-192.png"), "sizes": "192x192", "type": "image/png"},
                  {"src": static("img/icon-512.png"), "sizes": "512x512", "type": "image/png"}],
    }, content_type="application/manifest+json")


@require_GET
def indexnow_key(request):
    from . import indexnow
    return HttpResponse(indexnow.key(), content_type="text/plain")
