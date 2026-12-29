"""Notificaciones push en el navegador (Web Push): avisan aunque la página esté cerrada.

Es gratis y sin cuentas: solo hace falta VAPID_PRIVATE_KEY en el .env. Sin ella, todo queda apagado.
Para crear una clave:  python manage.py push_key
"""
import base64
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from urllib.parse import urlsplit

from django.conf import settings
from django.db import connection, transaction

logger = logging.getLogger(__name__)
MAX_DEVICES = 10  # aparatos por persona
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="push")

# Solo los servicios de los navegadores: así nadie puede hacer que el servidor llame a otra dirección
HOSTS = ("fcm.googleapis.com", "jmt17.google.com", "updates.push.services.mozilla.com")
HOST_SUFFIXES = (".push.services.mozilla.com", ".push.apple.com", ".notify.windows.com")


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def new_private_key():
    from cryptography.hazmat.primitives.asymmetric import ec
    return _b64(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big"))


@lru_cache(maxsize=2)
def _public(private):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    raw = base64.urlsafe_b64decode(private + "=" * (-len(private) % 4))
    key = ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())
    return _b64(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))


def public_key():
    """La clave pública que usa el navegador, o "" si las notificaciones no están configuradas."""
    private = settings.VAPID_PRIVATE_KEY
    if not private:
        return ""
    try:
        return _public(private)
    except Exception:
        logger.error("VAPID_PRIVATE_KEY no es válida")
        return ""


def valid_endpoint(url):
    try:
        u = urlsplit(url)
        host, port = (u.hostname or "").lower(), u.port
    except ValueError:
        return False
    return (len(url) <= 1000 and u.scheme == "https" and port in (None, 443) and not u.username
            and (host in HOSTS or host.endswith(HOST_SUFFIXES)))


def _hide_emails(text):
    """Hay usuarios cuyo nombre es su correo: nunca sale en la pantalla bloqueada."""
    return re.sub(r"\S+@\S+", "Alguien", text or "")


def payload(n):
    from .views_notify import _link
    title, body = _hide_emails(n.title), _hide_emails(n.body)
    if n.notification_type == "message":
        body = "Te escribió un mensaje"  # sin el texto: se ve con el celular bloqueado
    chat = n.related_conversation_id
    return {"title": title[:120], "body": body[:200], "url": _link(n), "tag": f"chat-{chat}" if chat else f"aviso-{n.pk}"}


def _send(sub_id, info, data):
    from pywebpush import WebPushException, webpush
    from .models import PushSubscription
    try:
        webpush(subscription_info=info, data=json.dumps(data), vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": "https://igualo.com"}, ttl=86400, timeout=10, headers={"Urgency": "high"})
        return True
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        if status in (404, 410):  # la persona quitó el permiso o borró el navegador
            PushSubscription.objects.filter(pk=sub_id).delete()
        else:
            logger.warning("Push rechazado (%s)", status)
    except Exception as exc:
        logger.warning("Push sin enviar: %s", type(exc).__name__)
    return False


def _send_in_thread(*args):
    try:
        _send(*args)
    finally:
        connection.close()


def send_to_user(user_id, data):
    """En segundo plano y al terminar de guardar: el aviso nunca frena la página."""
    if not public_key():
        return
    from .models import PushSubscription
    subs = [(s.pk, s.info()) for s in PushSubscription.objects.filter(user_id=user_id)]
    for pk, info in subs:
        transaction.on_commit(lambda pk=pk, info=info: _pool.submit(_send_in_thread, pk, info, data))
