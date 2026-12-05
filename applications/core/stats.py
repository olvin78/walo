"""Contador de vistas: una por persona distinta y día. No cuentan el dueño ni los robots."""
import hashlib
import re

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from .models import Listing, ListingView

BOT_RE = re.compile(r"bot|crawl|spider|slurp|preview|facebookexternalhit|whatsapp|telegram|headless|curl|wget|python-requests", re.I)


def _visitor_key(request):
    if request.user.is_authenticated:
        raw = f"u{request.user.pk}"
    else:
        ip = (request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get("REMOTE_ADDR") or "").split(",")[0].strip()
        raw = f"a{ip}|{request.META.get('HTTP_USER_AGENT', '')[:200]}"
    # Hash con la clave del sitio: no guardamos IPs en claro
    return hashlib.sha256(f"{settings.SECRET_KEY}|{raw}".encode()).hexdigest()[:40]


def count_view(request, listing):
    """Suma una vista si es nueva para hoy. Devuelve True si se contó."""
    if request.user.is_authenticated and request.user.pk == listing.user_id:
        return False
    if BOT_RE.search(request.META.get("HTTP_USER_AGENT", "")):
        return False
    try:
        with transaction.atomic():
            ListingView.objects.create(listing=listing, day=timezone.localdate(), visitor=_visitor_key(request))
    except IntegrityError:
        return False
    Listing.objects.filter(pk=listing.pk).update(views_count=F("views_count") + 1)
    return True


def views_since(listing, since):
    return ListingView.objects.filter(listing=listing, created_at__gte=since).count()
