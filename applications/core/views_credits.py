"""Vistas de Fichas ✦: comprar paquetes, pagos (Stripe / PayPal / transferencia),
webhooks firmados e impulsos de anuncios."""
import json
import logging
from urllib.parse import quote, urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import credits, paypal, stripe_client
from .models import CreditPurchase, Listing, Profile

logger = logging.getLogger(__name__)


def _safe_next(request, default=None):
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return default or reverse("credits")


def _support_contact(purchase):
    """Enlace para escribir al equipo de IGUALO con el pedido ya escrito."""
    pack = credits.PACKS_BY_CODE.get(purchase.pack, {})
    text = (f"Hola equipo de IGUALO 👋 Tengo una consulta sobre mi pedido {_code(purchase)}: "
            f"{purchase.credits} fichas por US$ {purchase.amount:.2f} (≈ C$ {credits.nio(purchase.amount)}).")
    if settings.SUPPORT_WHATSAPP:
        return "whatsapp", f"https://wa.me/{settings.SUPPORT_WHATSAPP}?text={quote(text)}"
    admin = User.objects.filter(is_superuser=True, is_active=True).order_by("id").first()
    if admin:
        return "chat", reverse("start_direct_chat", args=[admin.username]) + "?" + urlencode({"msg": text})
    return None, ""


def _code(purchase):
    return f"IGU-{purchase.pk}"


@login_required
def credits_view(request):
    enabled = credits.payments_enabled()
    user = request.user
    now = timezone.now()
    first = credits.is_first_purchase(user)
    packs = []
    for p in credits.PACKS:
        total = credits.pack_total(p, first)
        packs.append(dict(p, nio=credits.nio(p["usd"]), total=total, normal=credits.pack_total(p),
                          per=round(float(p["usd"]) / total, 2)))
    active = (Listing.objects.filter(user=user, status=Listing.STATUS_ACTIVE)
              .filter(featured_until__gt=now) | Listing.objects.filter(user=user, status=Listing.STATUS_ACTIVE, urgent_until__gt=now))
    context = {
        "enabled": enabled,
        "balance": credits.balance(user),
        "packs": packs,
        "boosts": credits.BOOSTS,
        "providers": credits.providers(),
        "history": user.credit_transactions.select_related("listing")[:30],
        "pending": user.credit_purchases.filter(provider="manual", status="pending")[:5],
        "active_listings": active.distinct().order_by("featured_until")[:10],
        "next": _safe_next(request) if (request.GET.get("next") or "").strip() else "",
        "welcome_bonus": credits.WELCOME_BONUS,
        "first_purchase": first,
        "is_verified": getattr(getattr(user, "profile", None), "is_verified", False),
        "rate": settings.USD_NIO_RATE,
        "now_dt": now,
    }
    return render(request, "core/credits.html", context)


@login_required
@require_POST
def credits_buy(request):
    if not credits.payments_enabled():
        messages.error(request, "La compra de fichas no está disponible en este momento.")
        return redirect("credits")
    provider = request.POST.get("provider", "")
    nxt = _safe_next(request)
    try:
        purchase = credits.create_purchase(request.user, request.POST.get("pack", ""), provider)
    except credits.CreditError as exc:
        messages.error(request, str(exc))
        return redirect("credits")

    back = request.build_absolute_uri(reverse("credits")) + "?" + urlencode({"next": nxt})
    try:
        if provider == "stripe":
            success = request.build_absolute_uri(reverse("credits_stripe_return")) + "?" + urlencode(
                {"p": purchase.pk, "next": nxt}) + "&session_id={CHECKOUT_SESSION_ID}"
            session = stripe_client.create_payment_checkout_session(purchase=purchase, success_url=success, cancel_url=back)
            purchase.provider_ref = session.get("id", "")
            purchase.save(update_fields=["provider_ref"])
            return redirect(session["url"])
        if provider == "paypal":
            ret = request.build_absolute_uri(reverse("credits_paypal_return")) + "?" + urlencode({"p": purchase.pk, "next": nxt})
            order = paypal.create_order(purchase=purchase, return_url=ret, cancel_url=back)
            purchase.provider_ref = order.get("id", "")
            purchase.save(update_fields=["provider_ref"])
            approve = next((l["href"] for l in order.get("links", []) if l.get("rel") in ("approve", "payer-action")), None)
            if not approve:
                raise paypal.PayPalError("PayPal no devolvió el enlace de pago.")
            return redirect(approve)
        if provider == "manual":
            return redirect("credits_order", purchase_id=purchase.pk)
        if provider == "dev":  # solo existe con DEBUG=True (ver credits.providers)
            credits.fulfill_purchase(purchase.pk, provider_ref="dev")
            messages.success(request, f"✦ Pago simulado: sumamos {purchase.credits} fichas a tu cuenta.")
            return redirect(nxt)
    except (stripe_client.StripeError, paypal.PayPalError) as exc:
        purchase.status = "failed"
        purchase.save(update_fields=["status"])
        messages.error(request, str(exc))
    return redirect("credits")


@login_required
def credits_stripe_return(request):
    purchase = get_object_or_404(CreditPurchase, pk=request.GET.get("p") or 0, user=request.user, provider="stripe")
    nxt = _safe_next(request)
    if purchase.status == "paid":
        return redirect(nxt)
    session_id = request.GET.get("session_id", "")
    try:
        session = stripe_client.retrieve_checkout_session(session_id=session_id)
    except stripe_client.StripeError as exc:
        messages.error(request, str(exc))
        return redirect("credits")
    ok = (
        session.get("payment_status") == "paid"
        and str((session.get("metadata") or {}).get("purchase_id")) == str(purchase.pk)
        and session.get("amount_total") == int(round(purchase.amount * 100))
        and str(session.get("currency", "")).upper() == purchase.currency
    )
    if not ok:
        messages.error(request, "No pudimos confirmar el pago. Si te cobraron, escribinos y lo resolvemos.")
        return redirect("credits")
    credits.fulfill_purchase(purchase.pk, provider_ref=session_id, payment_ref=session.get("payment_intent") or "")
    messages.success(request, f"✦ ¡Listo! Sumamos {purchase.credits} fichas a tu cuenta.")
    return redirect(nxt)


@login_required
def credits_paypal_return(request):
    purchase = get_object_or_404(CreditPurchase, pk=request.GET.get("p") or 0, user=request.user, provider="paypal")
    nxt = _safe_next(request)
    if purchase.status == "paid":
        return redirect(nxt)
    order_id = request.GET.get("token", "")
    if not order_id or order_id != purchase.provider_ref:
        messages.error(request, "El pago de PayPal no coincide con tu pedido.")
        return redirect("credits")
    try:
        order = paypal.capture_order(order_id=order_id)
    except paypal.PayPalError as exc:
        messages.error(request, str(exc))
        return redirect("credits")
    unit = (order.get("purchase_units") or [{}])[0]
    captures = ((unit.get("payments") or {}).get("captures") or [])
    capture = captures[0] if captures else {}
    amount = capture.get("amount") or {}
    ok = (
        order.get("status") == "COMPLETED"
        and capture.get("status") == "COMPLETED"
        and str(capture.get("custom_id") or unit.get("custom_id")) == str(purchase.pk)
        and amount.get("currency_code") == purchase.currency
        and amount.get("value") == f"{purchase.amount:.2f}"
    )
    if not ok:
        messages.error(request, "No pudimos confirmar el pago de PayPal. Si te cobraron, escribinos y lo resolvemos.")
        return redirect("credits")
    credits.fulfill_purchase(purchase.pk, provider_ref=order_id, payment_ref=capture.get("id", ""))
    messages.success(request, f"✦ ¡Listo! Sumamos {purchase.credits} fichas a tu cuenta.")
    return redirect(nxt)


PROOF_MAX_MB = 8


def _proof_error(f):
    """Comprobante válido: imagen (JPG/PNG/WebP) o PDF de hasta 8 MB."""
    if not f:
        return "Elegí la foto o el PDF del comprobante."
    if f.size > PROOF_MAX_MB * 1024 * 1024:
        return f"El archivo pesa más de {PROOF_MAX_MB} MB."
    head = f.read(5)
    f.seek(0)
    if head.startswith(b"%PDF"):
        return None
    try:
        from PIL import Image
        Image.open(f).verify()
        f.seek(0)
        return None
    except Exception:
        return "El archivo no es una imagen ni un PDF válido."


@login_required
def credits_order(request, purchase_id):
    from .models import PaymentAccount
    purchase = get_object_or_404(CreditPurchase, pk=purchase_id, user=request.user, provider="manual")

    if request.method == "POST" and purchase.status == "pending":
        f = request.FILES.get("proof")
        error = _proof_error(f)
        if error:
            messages.error(request, error)
        else:
            purchase.proof = f
            purchase.proof_note = (request.POST.get("note") or "").strip()[:200]
            purchase.proof_at = timezone.now()
            purchase.save(update_fields=["proof", "proof_note", "proof_at"])
            try:
                from django.core.mail import mail_admins
                admin_url = request.build_absolute_uri(reverse("admin:core_creditpurchase_change", args=[purchase.pk]))
                mail_admins(
                    f"Comprobante de pago {_code(purchase)} · US$ {purchase.amount:.2f}",
                    f"{request.user.username} envió el comprobante de su pedido {_code(purchase)} "
                    f"({purchase.credits} fichas, US$ {purchase.amount:.2f}).\n\nNota: {purchase.proof_note or '—'}\n\n"
                    f"Revisalo y confirmalo acá: {admin_url}",
                    fail_silently=True,
                )
            except Exception:
                logger.exception("No se pudo avisar al admin del comprobante")
            messages.success(request, "¡Recibimos tu comprobante! Lo revisamos y sumamos tus fichas en cuanto se confirme.")
        return redirect("credits_order", purchase_id=purchase.pk)

    kind, url = _support_contact(purchase)
    accounts = []
    for acc in PaymentAccount.objects.filter(active=True):
        if acc.currency == "NIO":
            acc.amount_txt = f"C$ {credits.nio(purchase.amount):,}"
        else:
            acc.amount_txt = f"US$ {purchase.amount:.2f}"
        accounts.append(acc)
    return render(request, "core/credits_order.html", {
        "purchase": purchase, "code": _code(purchase), "nio": credits.nio(purchase.amount),
        "accounts": accounts, "contact_kind": kind, "contact_url": url,
        "in_review": bool(purchase.proof_at) and purchase.status == "pending",
    })


@login_required
def payment_proof(request, purchase_id):
    """Ver un comprobante: solo el equipo (staff) o el dueño del pedido."""
    from django.http import FileResponse
    purchase = get_object_or_404(CreditPurchase, pk=purchase_id)
    if not (request.user.is_staff or purchase.user_id == request.user.id) or not purchase.proof:
        raise Http404()
    return FileResponse(purchase.proof.open("rb"))


@login_required
@require_POST
def boost_listing(request, listing_id):
    listing = get_object_or_404(Listing, pk=listing_id, user=request.user)
    try:
        record = credits.apply_boost(request.user, listing, request.POST.get("option", ""))
    except credits.NotEnoughCredits as exc:
        return JsonResponse({
            "ok": False, "message": str(exc), "missing": exc.missing,
            "buy_url": reverse("credits") + "?" + urlencode({"next": listing.get_absolute_url()}),
        }, status=402)
    except credits.CreditError as exc:
        return JsonResponse({"ok": False, "message": str(exc)}, status=400)
    boost = credits.BOOSTS_BY_CODE[record.option]
    until = timezone.localtime(record.ends_at).strftime("%d/%m %H:%M") if record.ends_at else ""
    return JsonResponse({
        "ok": True, "balance": credits.balance(request.user),
        "message": f"{boost['icon']} {boost['title']} activado" + (f" hasta el {until}" if until else ""),
    })


# ---------------------------------------------------------------- webhooks
def _pro_profile(**lookup):
    return Profile.objects.filter(**lookup).first() if any(lookup.values()) else None


@csrf_exempt
@require_POST
def stripe_webhook(request):
    try:
        event = stripe_client.verify_webhook(
            request.body, request.META.get("HTTP_STRIPE_SIGNATURE", ""), settings.STRIPE_WEBHOOK_SECRET)
    except (stripe_client.StripeError, ValueError) as exc:
        logger.warning("Stripe webhook rechazado: %s", exc)
        return HttpResponse(status=400)
    kind = event.get("type", "")
    obj = (event.get("data") or {}).get("object") or {}
    try:
        if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded") and obj.get("mode") == "payment":
            pid = (obj.get("metadata") or {}).get("purchase_id")
            purchase = CreditPurchase.objects.filter(pk=pid or 0, provider="stripe").first()
            if purchase and obj.get("payment_status") == "paid" and obj.get("amount_total") == int(round(purchase.amount * 100)):
                credits.fulfill_purchase(purchase.pk, provider_ref=obj.get("id", ""), payment_ref=obj.get("payment_intent") or "")
        elif kind == "charge.refunded":
            purchase = CreditPurchase.objects.filter(provider="stripe", payment_ref=obj.get("payment_intent") or "-").first()
            if purchase and obj.get("refunded"):
                credits.refund_purchase(purchase)
        elif kind == "invoice.paid":
            sub = obj.get("subscription") or (((obj.get("parent") or {}).get("subscription_details") or {}).get("subscription"))
            profile = _pro_profile(stripe_subscription_id=sub)
            if profile:
                line = ((obj.get("lines") or {}).get("data") or [{}])[0]
                end = (line.get("period") or {}).get("end")
                profile.is_pro = True
                if end:
                    import datetime
                    profile.pro_current_period_end = datetime.datetime.fromtimestamp(end, tz=datetime.timezone.utc)
                profile.save(update_fields=["is_pro", "pro_current_period_end"])
                credits.grant(profile.user, credits.PRO_MONTHLY, "pro", "Fichas incluidas en tu plan PRO",
                              reference=f"pro-stripe-{obj.get('id')}")
        elif kind == "customer.subscription.deleted":
            profile = _pro_profile(stripe_subscription_id=obj.get("id"))
            if profile:
                profile.is_pro = False
                profile.pro_cancel_at_period_end = False
                profile.save(update_fields=["is_pro", "pro_cancel_at_period_end"])
    except Exception:
        logger.exception("Error procesando webhook de Stripe %s", kind)
        return HttpResponse(status=500)  # Stripe reintenta
    return HttpResponse(status=200)


@csrf_exempt
@require_POST
def paypal_webhook(request):
    try:
        event = json.loads(request.body.decode() or "{}")
    except ValueError:
        return HttpResponse(status=400)
    try:
        if not paypal.verify_webhook(headers=request.headers, event=event):
            logger.warning("PayPal webhook con firma inválida")
            return HttpResponse(status=400)
    except paypal.PayPalError:
        return HttpResponse(status=503)
    kind = event.get("event_type", "")
    res = event.get("resource") or {}
    try:
        if kind == "PAYMENT.CAPTURE.COMPLETED":
            purchase = CreditPurchase.objects.filter(pk=res.get("custom_id") or 0, provider="paypal").first()
            amount = res.get("amount") or {}
            if purchase and amount.get("value") == f"{purchase.amount:.2f}" and amount.get("currency_code") == purchase.currency:
                credits.fulfill_purchase(purchase.pk, payment_ref=res.get("id", ""))
        elif kind == "PAYMENT.CAPTURE.REFUNDED":
            capture_id = next((l["href"].rstrip("/").split("/")[-1] for l in res.get("links", []) if l.get("rel") == "up"), "")
            purchase = CreditPurchase.objects.filter(provider="paypal", payment_ref=capture_id or "-").first()
            if purchase:
                credits.refund_purchase(purchase)
        elif kind == "PAYMENT.SALE.COMPLETED" and res.get("billing_agreement_id"):
            profile = _pro_profile(paypal_subscription_id=res.get("billing_agreement_id"))
            if profile:
                profile.is_pro = True
                profile.save(update_fields=["is_pro"])
                credits.grant(profile.user, credits.PRO_MONTHLY, "pro", "Fichas incluidas en tu plan PRO",
                              reference=f"pro-paypal-{res.get('id')}")
        elif kind in ("BILLING.SUBSCRIPTION.SUSPENDED", "BILLING.SUBSCRIPTION.EXPIRED", "BILLING.SUBSCRIPTION.CANCELLED"):
            profile = _pro_profile(paypal_subscription_id=res.get("id"))
            if profile:
                if kind == "BILLING.SUBSCRIPTION.CANCELLED":
                    profile.pro_cancel_at_period_end = True  # sigue PRO hasta el fin del período pagado
                    profile.save(update_fields=["pro_cancel_at_period_end"])
                else:
                    profile.is_pro = False
                    profile.save(update_fields=["is_pro"])
    except Exception:
        logger.exception("Error procesando webhook de PayPal %s", kind)
        return HttpResponse(status=500)
    return HttpResponse(status=200)
