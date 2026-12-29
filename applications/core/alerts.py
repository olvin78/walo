"""Alertas de búsqueda («avisame cuando publiquen algo así») y avisos de bajada de precio."""
import logging
from urllib.parse import urlencode

from django.db.models import Q
from django.db.models import Q as models_Q
from django.http import QueryDict
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

ALERT_KEYS = ("q", "category", "subcategory", "min_price", "max_price", "condition", "dept", "location", "photos", "verified", "hide_reserved")
MAX_ALERTS_PER_USER = 20


def normalize_params(querydict):
    """Solo los filtros que importan, en orden fijo (para no duplicar alertas)."""
    clean = []
    for k in ALERT_KEYS:
        v = (querydict.get(k) or "").strip()[:100]
        if v:
            clean.append((k, v))
    return urlencode(clean)


def describe(params):
    """Nombre legible: «iphone · Electrónica · hasta C$ 10,000»."""
    from .models import Category, Department, Subcategory
    g = QueryDict(params)
    parts = []
    if g.get("q"):
        parts.append(f"«{g['q']}»")
    sub = Subcategory.objects.filter(slug=g.get("subcategory")).first() if g.get("subcategory") else None
    cat = Category.objects.filter(slug=g.get("category")).first() if g.get("category") else None
    if sub:
        parts.append(sub.name)
    elif cat:
        parts.append(cat.name)
    lo, hi = g.get("min_price"), g.get("max_price")
    if lo and hi:
        parts.append(f"C$ {int(float(lo)):,} – {int(float(hi)):,}")
    elif lo:
        parts.append(f"desde C$ {int(float(lo)):,}")
    elif hi:
        parts.append(f"hasta C$ {int(float(hi)):,}")
    if g.get("condition"):
        parts.append("nuevo" if g["condition"] == "new" else "usado")
    dept = Department.objects.filter(slug=g.get("dept")).first() if g.get("dept") else None
    if dept:
        parts.append(dept.name)
    if g.get("location"):
        parts.append(g["location"])
    return (" · ".join(parts) or "Todos los anuncios")[:160]


def listing_matches(listing, params):
    """¿El anuncio cumple los filtros guardados? (misma lógica que Explorar)."""
    from .models import Listing
    from .search import search_listings
    g = QueryDict(params)
    qs = Listing.objects.filter(pk=listing.pk, status=Listing.STATUS_ACTIVE)
    if g.get("subcategory"):
        qs = qs.filter(subcategory__slug=g["subcategory"])
    if g.get("category"):
        qs = qs.filter(category__slug=g["category"])
    try:
        if g.get("min_price"):
            qs = qs.filter(price__gte=float(g["min_price"]))
        if g.get("max_price"):
            qs = qs.filter(price__lte=float(g["max_price"]))
    except ValueError:
        pass
    if g.get("condition") in ("new", "used"):
        qs = qs.filter(condition=g["condition"])
    if g.get("dept"):
        qs = qs.filter(Q(department__slug=g["dept"]) | Q(city__department__slug=g["dept"]))
    if g.get("location"):
        loc = g["location"]
        qs = qs.filter(Q(address_text__icontains=loc) | Q(city__name__icontains=loc) | Q(city__department__name__icontains=loc))
    if g.get("photos") == "1":
        qs = qs.exclude(image="").exclude(image__isnull=True)
    if g.get("verified") == "1":
        qs = qs.filter(user__profile__is_verified=True)
    if not qs.exists():
        return False
    if g.get("q"):
        return search_listings(qs, g["q"]).exists()
    return True


def notify_new_listing(listing_id):
    """Avisa a quienes tienen una alerta que coincide con este anuncio nuevo."""
    from .models import Listing, Notification, SavedSearch
    listing = Listing.objects.filter(pk=listing_id).select_related("category").first()
    if not listing or listing.status != Listing.STATUS_ACTIVE:
        return 0
    sent, notified_users = 0, set()
    for alert in SavedSearch.objects.filter(active=True).exclude(user_id=listing.user_id).select_related("user").iterator():
        if alert.user_id in notified_users:
            continue  # un aviso por persona y anuncio aunque tenga varias alertas que coincidan
        try:
            if not listing_matches(listing, alert.params):
                continue
        except Exception:
            logger.exception("Error comprobando la alerta %s", alert.pk)
            continue
        price = "Precio a convenir" if (listing.is_negotiable or not listing.price) else f"C$ {int(listing.price):,}"
        Notification.objects.create(
            user=alert.user, notification_type="alert", related_listing=listing,
            title=f"Nuevo: {listing.title[:60]}",
            body=f"{price} · coincide con tu alerta: {alert.label}",
            url=listing.get_absolute_url(),
        )
        SavedSearch.objects.filter(pk=alert.pk).update(matches=alert.matches + 1, last_match_at=timezone.now())
        notified_users.add(alert.user_id)
        sent += 1
    return sent


NEWS_EVERY_HOURS = 3        # como mucho un aviso de publicaciones nuevas cada tantas horas por persona
NEWS_FROM, NEWS_TO = 8, 21  # solo de día, hora de Nicaragua


def push_new_listing(listing_id):
    """Publicaron algo: aviso push a quienes tienen las notificaciones activadas y no apagaron este tipo.
    No va a la campana. Lo publicado entre un aviso y otro se cuenta en el siguiente («y 4 más»)."""
    from datetime import timedelta
    from . import push
    from .models import Listing, Notification, Profile
    now = timezone.now()
    if not push.public_key() or not NEWS_FROM <= timezone.localtime(now).hour < NEWS_TO:
        return 0
    recent = Listing.objects.filter(status=Listing.STATUS_ACTIVE, created_at__gte=now - timedelta(days=1))
    listing = recent.filter(pk=listing_id).first()
    if not listing:  # los anuncios viejos que se reactivan no son nuevos
        return 0
    due = Q(push_news_at__isnull=True) | Q(push_news_at__lte=now - timedelta(hours=NEWS_EVERY_HOURS))
    alerted = Notification.objects.filter(notification_type="alert", related_listing=listing).values("user_id")
    people = (Profile.objects.filter(due, push_news=True, user__is_active=True, user__push_subscriptions__isnull=False)
              .exclude(user_id=listing.user_id).exclude(user_id__in=alerted).distinct())
    price = "Precio a convenir" if (listing.is_negotiable or not listing.price) else f"C$ {int(listing.price):,}"
    sent = 0
    for pk, user_id, last in list(people.values_list("pk", "user_id", "push_news_at")):
        if not Profile.objects.filter(due, pk=pk).update(push_news_at=now):
            continue  # otro anuncio publicado a la vez ya le avisó
        more = recent.filter(created_at__gt=last).exclude(user_id=user_id).exclude(pk=listing.pk).count() if last else 0
        push.send_to_user(user_id, {
            "title": push._hide_emails(f"🆕 {listing.title[:60]}"),
            "body": price + (f" · y {more} publicaciones nuevas más" if more > 1 else " · y otra publicación nueva" if more else " · recién publicado"),
            "url": reverse("explore") if more else listing.get_absolute_url(), "tag": "nuevos"})
        sent += 1
    return sent


def notify_price_drop(listing, old_price):
    """Bajó el precio: avisa a quienes lo vigilan («Avisame») y a quienes lo tienen en favoritos.
    Con precio objetivo, solo avisa cuando el precio llega a ese monto o menos."""
    from django.utils import timezone
    from .models import Notification, PriceWatch
    new = int(listing.price or 0)
    old = int(old_price or 0)
    if not old or not new or new >= old or listing.is_negotiable:
        return 0
    pct = round(100 * (old - new) / old)
    notified = set()
    n = 0
    for w in PriceWatch.objects.filter(listing=listing).exclude(user_id=listing.user_id).select_related("user"):
        target = int(w.target_price) if w.target_price else None
        if target and new > target:
            continue
        reached = f" ¡Llegó a tu precio de C$ {target:,}!" if target else ""
        Notification.objects.create(
            user=w.user, notification_type="price_drop", related_listing=listing,
            title=f"Bajó de precio: {listing.title[:60]}",
            body=f"Ahora C$ {new:,} (antes C$ {old:,}, −{pct} %).{reached}",
            url=listing.get_absolute_url(),
        )
        PriceWatch.objects.filter(pk=w.pk).update(notified_at=timezone.now())
        notified.add(w.user_id)
        n += 1
    for u in listing.favorites.exclude(pk=listing.user_id).exclude(pk__in=notified):
        Notification.objects.create(
            user=u, notification_type="price_drop", related_listing=listing,
            title=f"Bajó de precio: {listing.title[:60]}",
            body=f"Ahora C$ {new:,} (antes C$ {old:,}, −{pct} %)",
            url=listing.get_absolute_url(),
        )
        n += 1
    return n


def notify_available_again(listing):
    """Se canceló la reserva: avisa a quienes lo tienen en favoritos."""
    from .models import Notification
    n = 0
    from django.contrib.auth.models import User
    users = User.objects.filter(
        models_Q(favorite_listings=listing) | models_Q(price_watches__listing=listing)).exclude(pk=listing.user_id).distinct()
    for u in users:
        Notification.objects.create(
            user=u, notification_type="available", related_listing=listing,
            title=f"¡Volvió a estar disponible! {listing.title[:60]}",
            body="Se canceló la reserva. Si te interesa, escribile al vendedor antes de que se vuelva a reservar.",
            url=listing.get_absolute_url(),
        )
        n += 1
    return n
