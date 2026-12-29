from django.conf import settings
from applications.core.models import SystemPaymentSetting, Message, SystemAlert


def system_alert(request):
    """Expose active system alerts to templates."""
    try:
        alerts = [a for a in SystemAlert.objects.filter(active=True) if a.visible_now]
    except Exception:
        alerts = []
    return {
        "system_alerts": alerts,
        "dev_mode": settings.DEBUG,
        "google_site_verification": settings.GOOGLE_SITE_VERIFICATION,
    }


def tracking(request):
    """Expose global feature flags and site metadata to templates."""
    system_payments_enabled = SystemPaymentSetting.get_solo().enabled
    container_id = getattr(settings, "GOOGLE_TAG_MANAGER_ID", "")

    if settings.DEBUG or not container_id:
        container_id = ""

    unread_messages = 0
    is_pro = False
    if request.user.is_authenticated:
        conversation_ids = request.user.conversations.values_list("id", flat=True)
        unread_messages = Message.objects.filter(
            conversation_id__in=conversation_ids,
        ).exclude(sender=request.user).filter(is_read=False).count()
        is_pro = bool(getattr(getattr(request.user, "profile", None), "is_pro", False))

    # Fichas ✦: apagar destacados vencidos (con freno de 1 vez/minuto) y saldo perezoso
    from django.utils.functional import SimpleLazyObject
    from applications.core import credits
    try:
        credits.expire_boosts()
    except Exception:
        pass
    user = request.user
    credits_balance = SimpleLazyObject(lambda: credits.balance(user))

    def _first_free():
        # Tiene fichas suficientes para un «Destacado 3 días» y nunca impulsó nada
        if not getattr(user, "is_authenticated", False):
            return False
        cost = credits.BOOSTS_BY_CODE["feat3"]["cost"]
        return credits.balance(user) >= cost and not user.credit_transactions.filter(kind="spend").exists()
    first_boost_free = SimpleLazyObject(lambda: _first_free())

    return {
        "credits_balance": credits_balance,
        "first_boost_free": first_boost_free,
        "notifications_unread": SimpleLazyObject(lambda: _unread_notifications(user)),
        "google_tag_manager_id": container_id,
        "system_payments_enabled": system_payments_enabled,
        "unread_messages": unread_messages,
        "nav_is_pro": is_pro,
        "site_url": getattr(settings, "PUBLIC_BASE_URL", "https://igualo.com").rstrip("/"),
        "site_name": "IGUALO",
    }



def _unread_notifications(user):
    if not getattr(user, "is_authenticated", False):
        return 0
    from applications.core.models import Notification
    from applications.core.views_notify import WEB_TYPES
    return Notification.objects.filter(user=user, is_read=False, notification_type__in=WEB_TYPES).count()
