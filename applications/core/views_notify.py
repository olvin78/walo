"""Alertas de búsqueda y centro de notificaciones (web)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import alerts
from .models import Notification, SavedSearch


@login_required
@require_POST
def alert_create(request):
    params = alerts.normalize_params(request.POST)
    if not params:
        return JsonResponse({"ok": False, "message": "Buscá algo o elegí un filtro para crear la alerta."}, status=400)
    if SavedSearch.objects.filter(user=request.user).count() >= alerts.MAX_ALERTS_PER_USER:
        return JsonResponse({"ok": False, "message": f"Podés tener hasta {alerts.MAX_ALERTS_PER_USER} alertas. Borrá alguna en «Mis alertas»."}, status=400)
    alert, created = SavedSearch.objects.get_or_create(user=request.user, params=params, defaults={"label": alerts.describe(params)})
    if not created and not alert.active:
        alert.active = True
        alert.save(update_fields=["active"])
    return JsonResponse({"ok": True, "created": created, "id": alert.pk, "label": alert.label,
                         "message": "🔔 Listo: te avisamos cuando publiquen algo así." if created else "Ya tenías esta alerta activa."})


@login_required
def alerts_view(request):
    """Las alertas de búsqueda viven ahora en Favoritos → «Alertas de búsqueda»."""
    return redirect(reverse("favorites") + "#busquedas")


@login_required
@require_POST
def alert_delete(request, pk):
    get_object_or_404(SavedSearch, pk=pk, user=request.user).delete()
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    messages.success(request, "Alerta eliminada.")
    return redirect(reverse("favorites") + "#busquedas")


@login_required
@require_POST
def alert_toggle(request, pk):
    a = get_object_or_404(SavedSearch, pk=pk, user=request.user)
    a.active = not a.active
    a.save(update_fields=["active"])
    return JsonResponse({"ok": True, "active": a.active})


def _link(n):
    if n.url:
        return n.url
    if n.related_conversation_id:
        return reverse("chat_detail", args=[n.related_conversation_id])
    if n.related_listing_id and n.related_listing:
        return n.related_listing.get_absolute_url()
    return reverse("notifications")


WEB_TYPES = ("offer", "favorite", "alert", "price_drop", "available", "review", "system")  # los mensajes ya tienen su contador


NOTIF_UI = {
    # tipo: (etiqueta del filtro, emoji, texto del botón, color)
    "offer": ("Ofertas", "🤝", "Responder la oferta", "green"),
    "alert": ("Alertas", "🔔", "Ver anuncio", "amber"),
    "price_drop": ("Bajadas de precio", "⬇️", "Ver anuncio", "teal"),
    "available": ("Disponibles", "🔓", "Ver anuncio", "sky"),
    "favorite": ("Les gustó", "❤️", "Ver mi anuncio", "coral"),
    "review": ("Opiniones", "⭐", "Ver opinión", "amber"),
    "system": ("IGUALO", "📣", "Ver", "violet"),
}


def _day_group(dt, today):
    from django.utils import timezone
    d = timezone.localtime(dt).date()
    delta = (today - d).days
    if delta <= 0:
        return "Hoy"
    if delta == 1:
        return "Ayer"
    if delta < 7:
        return "Esta semana"
    return "Antes"


@login_required
def notifications_view(request):
    from django.utils import timezone
    base = Notification.objects.filter(user=request.user, notification_type__in=WEB_TYPES)
    counts = {}
    for t in base.values_list("notification_type", flat=True):
        counts[t] = counts.get(t, 0) + 1
    kind = request.GET.get("tipo", "")
    qs = base.filter(notification_type=kind) if kind in NOTIF_UI else base
    items = list(qs.select_related("related_listing", "related_listing__category")[:90])
    today = timezone.localdate()
    groups, order = {}, []
    for n in items:
        n.link = _link(n)
        label, emoji, cta, color = NOTIF_UI.get(n.notification_type, NOTIF_UI["system"])
        n.ui_label, n.ui_emoji, n.ui_cta, n.ui_color = label, emoji, cta, color
        n.is_new = not n.is_read
        g = _day_group(n.created_at, today)
        if g not in groups:
            groups[g] = []
            order.append(g)
        groups[g].append(n)
    unread_total = base.filter(is_read=False).count()
    # Al abrir la página quedan leídas (en esta vista se siguen marcando como «Nueva»)
    if any(n.is_new for n in items):
        Notification.objects.filter(pk__in=[n.pk for n in items if n.is_new]).update(is_read=True)
    tabs = [("", "Todas", sum(counts.values()), "📬")] + [
        (k, v[0], counts[k], v[1]) for k, v in NOTIF_UI.items() if counts.get(k)]
    return render(request, "core/notifications.html", {
        "groups": [(g, groups[g]) for g in order], "has_items": bool(items), "tabs": tabs, "kind": kind,
        "unread_total": unread_total, "alerts_count": request.user.saved_searches.filter(active=True).count(),
        "watches_count": request.user.price_watches.count(),
    })


@login_required
def notifications_feed(request):
    """Para la campana del menú: últimas notificaciones y cuántas sin leer."""
    qs = Notification.objects.filter(user=request.user, notification_type__in=WEB_TYPES).select_related("related_listing")
    items = [{
        "id": n.pk, "type": n.notification_type, "title": n.title, "body": n.body,
        "link": _link(n), "read": n.is_read, "when": n.created_at.isoformat(),
        "thumb": (n.related_listing.get_thumb if n.related_listing_id and n.related_listing and n.related_listing.image else ""),
    } for n in qs[:8]]
    return JsonResponse({"unread": qs.filter(is_read=False).count(), "items": items})


@login_required
@require_POST
def notifications_read_all(request):
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return JsonResponse({"ok": True})


# ---------------------------------------------------------------- «Avisame si baja de precio»
@login_required
@require_POST
def price_watch_set(request, listing_id):
    from decimal import Decimal, InvalidOperation
    from .models import Listing, PriceWatch
    listing = get_object_or_404(Listing, pk=listing_id, status=Listing.STATUS_ACTIVE)
    if listing.user_id == request.user.id:
        return JsonResponse({"ok": False, "message": "Es tu propio anuncio."}, status=400)
    raw = (request.POST.get("target") or "").replace(",", "").strip()
    target = None
    if raw:
        try:
            target = Decimal(raw).quantize(Decimal("1"))
        except (InvalidOperation, ValueError):
            return JsonResponse({"ok": False, "message": "Escribí un precio válido."}, status=400)
        if target <= 0:
            return JsonResponse({"ok": False, "message": "El precio tiene que ser mayor que cero."}, status=400)
        if listing.price and target >= listing.price:
            return JsonResponse({"ok": False, "message": f"Elegí un precio menor que el actual (C$ {int(listing.price):,})."}, status=400)
    PriceWatch.objects.update_or_create(user=request.user, listing=listing, defaults={"target_price": target})
    msg = (f"🔔 Te avisamos si baja a C$ {int(target):,} o menos." if target else "🔔 Te avisamos apenas baje de precio.")
    return JsonResponse({"ok": True, "target": int(target) if target else None, "message": msg})


@login_required
@require_POST
def price_watch_delete(request, listing_id):
    from .models import PriceWatch
    PriceWatch.objects.filter(user=request.user, listing_id=listing_id).delete()
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "message": "Listo, ya no te avisamos por este anuncio."})
    messages.success(request, "Aviso de precio eliminado.")
    return redirect(reverse("favorites") + "#avisos")



# ---------------------------------------------------------------- «IGUALO se renovó»: una sola vez por persona
@require_POST
def news_seen(request):
    version = (request.POST.get("v") or "")[:40]
    if request.user.is_authenticated and version:
        from .models import Profile
        Profile.objects.filter(user=request.user).update(news_seen=version)
    return JsonResponse({"ok": True})
