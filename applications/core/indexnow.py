"""IndexNow: avisa gratis a Bing, Yandex y otros buscadores cuando hay una página nueva. (Google no lo usa.)"""
import logging

import requests
from django.conf import settings
from django.utils.crypto import salted_hmac

logger = logging.getLogger(__name__)


def key():
    """Clave pública: solo demuestra que la web es nuestra. Se sirve en /<clave>.txt"""
    return salted_hmac("indexnow", "igualo").hexdigest()[:32]


def submit(urls):
    """Envía hasta 10.000 direcciones y devuelve el código de respuesta (200 o 202 = recibido)."""
    base = settings.PUBLIC_BASE_URL.rstrip("/")
    host = base.split("://")[-1]
    try:
        r = requests.post("https://api.indexnow.org/indexnow", timeout=10, json={
            "host": host, "key": key(), "keyLocation": f"{base}/{key()}.txt", "urlList": list(urls)[:10000]})
        if r.status_code not in (200, 202):
            logger.warning("IndexNow respondió %s", r.status_code)
        return r.status_code
    except requests.RequestException as exc:
        logger.warning("IndexNow sin enviar: %s", type(exc).__name__)
        return None


def submit_later(path):
    """En segundo plano, solo en la web publicada."""
    if settings.INDEXNOW_ENABLED:
        from .push import _pool
        _pool.submit(submit, [settings.PUBLIC_BASE_URL.rstrip("/") + path])
