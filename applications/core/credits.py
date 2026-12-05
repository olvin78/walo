"""
Fichas ✦ de IGUALO: catálogo, saldo, compras e impulsos de anuncios.

Reglas de seguridad:
- El saldo es la SUMA del libro de movimientos (CreditTransaction); nada se edita.
- Las fichas de una compra solo se suman con la confirmación del proveedor
  (vuelta verificada contra su API, webhook firmado o confirmación del admin),
  una sola vez (referencia única por compra).
- Los precios salen de este catálogo del servidor, nunca del navegador.
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from .models import CreditPurchase, CreditTransaction, Listing, ListingBoost, Profile, SystemPaymentSetting

# ------------------------------------------------------------------ catálogo
PACKS = [
    {"code": "p5", "credits": 5, "bonus": 0, "usd": Decimal("0.99"), "name": "Para probar"},
    {"code": "p15", "credits": 15, "bonus": 3, "usd": Decimal("1.99"), "name": "El más elegido", "best": True},
    {"code": "p40", "credits": 40, "bonus": 10, "usd": Decimal("4.99"), "name": "Vendedor"},
]
PACKS_BY_CODE = {p["code"]: p for p in PACKS}

# Todas las opciones incluyen el DESTACADO (borde dorado + más apariciones) durante `hours`;
# algunas suman un extra: subir arriba de «Recientes», sello «Urge» o la portada.
BOOSTS = [
    {"code": "feat1", "cost": 1, "hours": 24, "icon": "★", "title": "Destacado 24 horas",
     "desc": "Borde dorado y aparece más veces en búsquedas y categorías."},
    {"code": "feat3", "cost": 3, "hours": 72, "icon": "★", "title": "Destacado 3 días",
     "desc": "Borde dorado y más apariciones durante 3 días.", "best": True},
    {"code": "feat7", "cost": 6, "hours": 168, "icon": "★", "title": "Destacado 7 días",
     "desc": "Una semana entera con borde dorado y máxima visibilidad."},
    {"code": "bump", "cost": 2, "hours": 24, "bump": True, "icon": "⬆️", "title": "Subir + destacado 24 h",
     "desc": "Vuelve a salir primero en «Recientes» y lleva el borde dorado 24 horas."},
    {"code": "urgent3", "cost": 4, "hours": 72, "urgent": True, "icon": "🔥", "title": "«Urge» + destacado 3 días",
     "desc": "Sello rojo «Urge» y borde dorado durante 3 días: para vender ya."},
    {"code": "home1", "cost": 4, "hours": 24, "home": True, "icon": "🚀", "title": "Portada + destacado 24 h",
     "desc": "Aparece en el carrusel de la página de inicio, con borde dorado."},
]
BOOSTS_BY_CODE = {b["code"]: b for b in BOOSTS}

SIGNUP_BONUS = 3        # al crear la cuenta
WELCOME_BONUS = 3       # al verificar la identidad
FIRST_PURCHASE_MULTIPLIER = 2  # primera compra: el doble de fichas (sin tocar el precio)
PRO_MONTHLY = 15        # cada mes pagado del plan PRO


class CreditError(Exception):
    pass


class NotEnoughCredits(CreditError):
    def __init__(self, missing):
        self.missing = missing
        super().__init__(f"Te faltan {missing} ficha{'s' if missing != 1 else ''}.")


def payments_enabled() -> bool:
    return SystemPaymentSetting.get_solo().enabled


def providers() -> dict:
    """Medios de pago realmente disponibles (con claves configuradas)."""
    return {
        "stripe": bool(settings.STRIPE_SECRET_KEY),
        "paypal": bool(settings.PAYPAL_CLIENT_ID and settings.PAYPAL_SECRET),
        "manual": True,
        "dev": bool(settings.DEBUG),
    }


def nio(usd) -> int:
    return int(round(float(usd) * settings.USD_NIO_RATE))


# ------------------------------------------------------------------ saldo
def balance(user) -> int:
    if not getattr(user, "is_authenticated", False):
        return 0
    return CreditTransaction.objects.filter(user=user).aggregate(s=Sum("amount"))["s"] or 0


def grant(user, amount, kind, description="", reference=None, listing=None):
    """Suma/resta fichas. Con `reference` es idempotente: devuelve None si ya existía."""
    if reference and CreditTransaction.objects.filter(reference=reference).exists():
        return None
    try:
        with transaction.atomic():
            return CreditTransaction.objects.create(
                user=user, amount=amount, kind=kind, description=description[:200],
                reference=reference or None, listing=listing,
            )
    except IntegrityError:  # otra petición simultánea registró la misma referencia
        return None


# ------------------------------------------------------------------ compras
def is_first_purchase(user, exclude_pk=None) -> bool:
    qs = CreditPurchase.objects.filter(user=user, status__in=("paid", "refunded"))
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return not qs.exists()


def pack_total(pack, first=False) -> int:
    base = pack["credits"] * (FIRST_PURCHASE_MULTIPLIER if first else 1)
    return base + pack["bonus"]


def create_purchase(user, pack_code, provider) -> CreditPurchase:
    pack = PACKS_BY_CODE.get(pack_code)
    if not pack:
        raise CreditError("Paquete no válido.")
    if not providers().get(provider):
        raise CreditError("Ese medio de pago no está disponible.")
    return CreditPurchase.objects.create(
        user=user, pack=pack["code"], credits=pack_total(pack, is_first_purchase(user)),
        amount=pack["usd"], currency="USD", provider=provider,
    )


def fulfill_purchase(purchase_id, *, provider_ref="", payment_ref="") -> bool:
    """Marca la compra como pagada y suma sus fichas (una sola vez). True si se acreditó ahora."""
    with transaction.atomic():
        purchase = CreditPurchase.objects.select_for_update().get(pk=purchase_id)
        if purchase.status == "paid":
            return False
        if purchase.status == "refunded":
            raise CreditError("La compra fue devuelta.")
        # Se recalcula al pagar: la promo de primera compra vale para UNA sola compra pagada
        pack = PACKS_BY_CODE.get(purchase.pack)
        if pack:
            purchase.credits = pack_total(pack, is_first_purchase(purchase.user, exclude_pk=purchase.pk))
        purchase.status = "paid"
        purchase.paid_at = timezone.now()
        if provider_ref:
            purchase.provider_ref = provider_ref
        if payment_ref:
            purchase.payment_ref = payment_ref
        purchase.save()
        grant(purchase.user, purchase.credits, "purchase",
              f"Compra de {purchase.credits} fichas ({purchase.amount} {purchase.currency})",
              reference=f"purchase-{purchase.pk}")
    return True


def refund_purchase(purchase) -> bool:
    """Devolución del proveedor: descuenta las fichas (el saldo puede quedar negativo)."""
    with transaction.atomic():
        purchase = CreditPurchase.objects.select_for_update().get(pk=purchase.pk)
        if purchase.status != "paid":
            return False
        purchase.status = "refunded"
        purchase.save(update_fields=["status"])
        grant(purchase.user, -purchase.credits, "refund", f"Devolución de la compra #{purchase.pk}",
              reference=f"refund-{purchase.pk}")
    return True


# ------------------------------------------------------------------ impulsos
def apply_boost(user, listing: Listing, code: str, *, admin=None, free=False) -> ListingBoost:
    """Impulsa `listing`. Normalmente lo hace su dueño (`user`) pagando con sus fichas.
    Desde el admin (`admin`=usuario staff) se puede pagar con las fichas del dueño o,
    con `free=True`, como cortesía de IGUALO (no descuenta fichas, queda registrado)."""
    boost = BOOSTS_BY_CODE.get(code)
    if not boost:
        raise CreditError("Impulso no válido.")
    if admin is None and not payments_enabled():
        raise CreditError("Los impulsos no están disponibles en este momento.")
    if listing.user_id != user.id:
        raise CreditError("Solo podés impulsar tus propios anuncios.")
    if free and not (admin and admin.is_staff):
        raise CreditError("Solo el equipo puede regalar impulsos.")
    if listing.status != Listing.STATUS_ACTIVE:
        raise CreditError("Solo se pueden impulsar anuncios activos.")

    now = timezone.now()
    with transaction.atomic():
        # Bloqueo por usuario: dos impulsos simultáneos no pueden gastar el mismo saldo
        Profile.objects.select_for_update().get_or_create(user=user)
        cost = 0 if free else boost["cost"]
        current = balance(user)
        if current < cost:
            raise NotEnoughCredits(cost - current)
        listing = Listing.objects.select_for_update().get(pk=listing.pk)
        hours = datetime.timedelta(hours=boost["hours"])
        ends = None
        fields = []

        def extend(value):
            return max(value or now, now) + hours

        # Siempre: destacado (borde dorado) durante las horas de la opción
        listing.featured_until = ends = extend(listing.featured_until)
        listing.is_featured_paid = True
        fields += ["featured_until", "is_featured_paid"]
        if boost.get("bump"):
            listing.bumped_at = now
            fields.append("bumped_at")
        if boost.get("home"):
            listing.home_until = extend(listing.home_until)
            fields.append("home_until")
        if boost.get("urgent"):
            listing.urgent_until = extend(listing.urgent_until)
            fields.append("urgent_until")
        Listing.objects.filter(pk=listing.pk).update(**{f: getattr(listing, f) for f in fields})

        record = ListingBoost.objects.create(
            listing=listing, user=user, option=code, credits=cost, starts_at=now, ends_at=ends,
        )
        if free:
            note = f"Cortesía de IGUALO: {boost['title']} · {listing.title}"
        else:
            note = f"{boost['title']} · {listing.title}" + (" (aplicado por el equipo)" if admin else "")
        # Siempre queda en el libro (las cortesías con 0 fichas, para auditoría)
        grant(user, -cost, "spend" if cost else "bonus", note, reference=f"boost-{record.pk}", listing=listing)
    return record


def expire_boosts(force=False) -> int:
    """Apaga los destacados vencidos. Barato y con freno: como mucho una vez por minuto."""
    if not force and not cache.add("igualo:expire_boosts", 1, 60):
        return 0
    return Listing.objects.filter(is_featured_paid=True, featured_until__lte=timezone.now()).update(is_featured_paid=False)


def active_boosts(listing, now=None):
    now = now or timezone.now()
    out = []
    if listing.featured_until and listing.featured_until > now:
        out.append(("featured", listing.featured_until))
    if listing.home_until and listing.home_until > now:
        out.append(("home", listing.home_until))
    if listing.urgent_until and listing.urgent_until > now:
        out.append(("urgent", listing.urgent_until))
    return out
