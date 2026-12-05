from django import template
from django.utils import timezone

register = template.Library()


@register.filter
def ago(value):
    """Tiempo relativo corto: 'hace 5 min', 'hace 3 h', 'hace 2 d'."""
    if not value:
        return ""
    seconds = int((timezone.now() - value).total_seconds())
    if seconds < 60:
        return "ahora"
    if seconds < 3600:
        return f"hace {seconds // 60} min"
    if seconds < 86400:
        return f"hace {seconds // 3600} h"
    days = seconds // 86400
    if days < 30:
        return f"hace {days} d"
    if days < 365:
        return f"hace {days // 30} mes" + ("es" if days // 30 > 1 else "")
    return f"hace {days // 365} año" + ("s" if days // 365 > 1 else "")


@register.filter
def cprice(listing):
    """Precio en córdobas con separador de miles, o 'Negociable'."""
    if listing.is_negotiable or not listing.price:
        return "Negociable"
    return f"C$ {int(listing.price):,}"


@register.filter
def compact(n):
    """1.234 -> '1,2 mil'."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return n
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " M"
    if n >= 1000:
        return f"{n / 1000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " mil"
    return str(n)


CATEGORY_COLORS = {
    "electronica": "#3b82f6", "vehiculos": "#ef4444", "hogar": "#f59e0b",
    "moda": "#ec4899", "inmuebles": "#10b981", "deportes": "#8b5cf6",
    "mascotas": "#f97316", "libros": "#94a3b8", "jardineria": "#22c55e",
    "nina": "#f472b6", "nino": "#38bdf8", "empleo": "#6366f1",
    "formacion": "#06b6d4", "seguros": "#64748b",
}


@register.filter
def catcolor(category):
    """Color de acento de una categoría (o verde de marca por defecto)."""
    slug = getattr(category, "slug", category) or ""
    return CATEGORY_COLORS.get(slug, "#22c55e")


@register.filter
def initials(user):
    name = (user.get_full_name() or user.username or "?").strip()
    parts = [p for p in name.split() if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


@register.filter
def is_recent(value, hours=48):
    if not value:
        return False
    return (timezone.now() - value).total_seconds() < int(hours) * 3600


@register.filter
def offer_price(listing, pct=90):
    """Precio de una oferta de ejemplo (~90%), redondeado, en córdobas."""
    price = int(getattr(listing, "price", 0) or 0)
    if not price:
        return "C$ 1,500"
    value = price * int(pct) / 100
    step = 1000 if value >= 20000 else 100 if value >= 1000 else 10
    return f"C$ {int(round(value / step) * step):,}"


@register.filter
def wa_share(listing, site_url=""):
    """Enlace para compartir un anuncio por WhatsApp (título, precio y URL)."""
    from urllib.parse import quote
    text = f"{listing.title} · {cprice(listing)}\n{(site_url or '').rstrip('/')}{listing.get_absolute_url()}"
    return "https://wa.me/?text=" + quote(text)


# ---------------------------------------------------------------- Mensajes

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


@register.filter
def chat_time(value):
    """Hora estilo WhatsApp: '14:32' hoy, 'Ayer', 'lunes' esta semana, '12/11/26' antes."""
    if not value:
        return ""
    local = timezone.localtime(value)
    today = timezone.localdate()
    days = (today - local.date()).days
    if days <= 0:
        return local.strftime("%H:%M")
    if days == 1:
        return "Ayer"
    if days < 7:
        return DIAS[local.weekday()].capitalize()
    return local.strftime("%d/%m/%y")


@register.filter
def chat_day(value):
    """Separador de día en el chat: 'Hoy', 'Ayer', 'Lunes', '12 de noviembre de 2026'."""
    if not value:
        return ""
    local = timezone.localtime(value)
    days = (timezone.localdate() - local.date()).days
    if days <= 0:
        return "Hoy"
    if days == 1:
        return "Ayer"
    if days < 7:
        return DIAS[local.weekday()].capitalize()
    year = "" if local.year == timezone.localdate().year else f" de {local.year}"
    return f"{local.day} de {MESES[local.month - 1]}{year}"


@register.filter
def local_date(value):
    return timezone.localtime(value).date() if value else None


@register.filter
def display_name(user):
    """Nombre visible: nombre y apellido si existen; si no, el usuario."""
    if not user:
        return "Usuario"
    prof = getattr(user, "profile", None)
    if (not user.is_active and user.username.startswith("eliminado_")) or (prof is not None and getattr(prof, "deleted_at", None)):
        return "Usuario eliminado"
    return (user.get_full_name() or user.username).strip()


@register.filter
def offer_parts(text):
    """
    Separa un mensaje de oferta ('📢 HE HECHO UNA OFERTA: C$ 19,800\\n\\nNota: ...')
    en importe y nota. Devuelve None si no es una oferta.
    """
    import re
    if not text or "HE HECHO UNA OFERTA" not in text:
        return None
    m = re.search(r"OFERTA:\s*(?:C\$\s*)?([\d.,]+)", text)
    note = ""
    n = re.search(r"Nota:\s*(.*)", text, re.S)
    if n:
        note = n.group(1).strip()
    return {"amount": m.group(1) if m else "", "note": note}


@register.filter
def get_item(d, key):
    return d.get(key) if isinstance(d, dict) else None


@register.filter
def intcomma_safe(value):
    """12000 -> '12,000' (sin depender de django.contrib.humanize)."""
    try:
        return f"{int(float(value)):,}"
    except (TypeError, ValueError):
        return value



@register.filter
def still_active(value):
    """True si la fecha (fin de un impulso) todavía no pasó."""
    from django.utils import timezone
    return bool(value) and value > timezone.now()


@register.filter
def fichas(value):
    """'1 ficha' / '12 fichas' (acepta el saldo perezoso del context processor)."""
    try:
        n = int(str(value))
    except (TypeError, ValueError):
        return value
    return f"{n} ficha" if n == 1 else f"{n} fichas"
