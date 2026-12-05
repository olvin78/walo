from django import template

register = template.Library()


def _ready(provider):
    from django.conf import settings

    conf = settings.SOCIALACCOUNT_PROVIDERS.get(provider, {})
    if conf.get("APP") or conf.get("APPS"):
        return True
    try:
        from allauth.socialaccount.models import SocialApp

        return SocialApp.objects.filter(provider=provider).exists()
    except Exception:
        return False


@register.simple_tag
def social_logins():
    """Qué botones sociales están listos (claves en el .env o una app social en el admin)."""
    return {p: _ready(p) for p in ("google", "apple", "facebook")}
