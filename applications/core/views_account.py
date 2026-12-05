"""Ayudas del registro: comprobar si un nombre de usuario está libre y sugerir otros (como en X)."""
import random
import re
import unicodedata

from django.contrib.auth.models import User
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.urls import reverse
from django.views.decorators.http import require_GET

USERNAME_RE = re.compile(r"^[a-z0-9_.]{3,24}$")
RESERVED = {"admin", "administrador", "igualo", "soporte", "support", "staff", "root", "api", "ayuda", "moderador", "sistema", "null", "none"}


def _clean(text):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9_.]+", "", text.replace(" ", "_").replace("-", "_"))
    return re.sub(r"[._]{2,}", "_", text).strip("._")[:20]


def _taken(name):
    return name in RESERVED or User.objects.filter(username__iexact=name).exists()


def _suggest(base, seed="", n=3):
    base = _clean(base) or _clean(seed) or "igualero"
    if len(base) < 3:
        base = (base + "_ni")[:20]
    rnd = random.Random()
    pool = [f"{base}_ni", f"{base}.nic", f"{base}{rnd.randint(10, 99)}", f"{base}_{rnd.randint(100, 999)}",
            f"{base}{rnd.choice(['_vende', '_compra', '.shop', '_oficial'])}", f"el_{base}", f"{base}{rnd.randint(2, 9)}"]
    out, seen = [], set()
    for cand in pool:
        cand = cand[:24]
        if cand in seen or not USERNAME_RE.match(cand):
            continue
        seen.add(cand)
        if not _taken(cand):
            out.append(cand)
        if len(out) == n:
            break
    return out


@never_cache
@require_GET
def username_check(request):
    raw = (request.GET.get("u") or "").strip()
    name = raw.lower()
    seed = (request.GET.get("email") or "").split("@")[0]
    if not name:
        return JsonResponse({"ok": False, "status": "empty", "suggestions": _suggest(seed)})
    if len(name) < 3:
        return JsonResponse({"ok": False, "status": "short", "message": "Mínimo 3 caracteres."})
    if len(name) > 24:
        return JsonResponse({"ok": False, "status": "long", "message": "Máximo 24 caracteres."})
    if not USERNAME_RE.match(name):
        return JsonResponse({"ok": False, "status": "invalid", "message": "Solo letras, números, punto y guion bajo (sin espacios ni tildes).",
                             "suggestions": _suggest(raw, seed)})
    if _taken(name):
        return JsonResponse({"ok": False, "status": "taken", "message": f"@{name} ya está ocupado.", "suggestions": _suggest(name, seed)})
    return JsonResponse({"ok": True, "status": "free", "message": f"@{name} está libre."})


# Mismas reglas al crear la cuenta (settings.ACCOUNT_USERNAME_VALIDATORS)
from django.core.validators import RegexValidator  # noqa: E402

username_validators = [
    RegexValidator(r"^[A-Za-z0-9_.]{3,24}$", "Usá de 3 a 24 caracteres: letras, números, punto o guion bajo (sin espacios ni tildes)."),
]



# ---------------------------------------------------------------- Eliminar la cuenta
from django.contrib import messages  # noqa: E402
from django.contrib.auth import logout  # noqa: E402
from django.contrib.auth.decorators import login_required  # noqa: E402
from django.shortcuts import redirect  # noqa: E402
from django.views.decorators.http import require_POST  # noqa: E402

CONFIRM_WORD = "ELIMINAR"


def check_delete_confirmation(user, password, confirm):
    """Devuelve un mensaje de error o None si se puede eliminar."""
    if (confirm or "").strip().upper() != CONFIRM_WORD:
        return f"Escribí {CONFIRM_WORD} para confirmar."
    if user.has_usable_password() and not user.check_password(password or ""):
        return "La contraseña no es correcta."
    return None


# ---- Paso 3: código en pantalla que cambia cada 30 segundos (hay que escribirlo igual)
import hashlib  # noqa: E402
import hmac  # noqa: E402
import secrets  # noqa: E402
import time  # noqa: E402

from django.conf import settings  # noqa: E402
from django.core.cache import cache  # noqa: E402

CODE_LIFE = 30          # segundos que dura cada código en pantalla
CODE_GRACE = 5          # el código anterior sigue valiendo unos segundos (por si cambió justo al escribirlo)
CODE_MAX_TRIES = 5      # intentos fallidos antes de cambiar el código
CODE_ALPHABET = "23456789"  # sin 0 ni 1, que se confunden


def _code_key(user):
    return f"delete-code:{user.pk}"


def _hash(code):
    return hashlib.sha256(f"{settings.SECRET_KEY}:{code}".encode()).hexdigest()


def new_delete_code(user):
    """Genera un código nuevo para mostrar en pantalla. Devuelve (código, segundos de vida)."""
    now = int(time.time())
    prev = cache.get(_code_key(user)) or {}
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
    cache.set(_code_key(user), {
        "hash": _hash(code), "exp": now + CODE_LIFE, "tries": 0,
        "prev_hash": prev.get("hash", ""), "prev_until": now + CODE_GRACE if prev.get("hash") else 0,
    }, CODE_LIFE + 60)
    return code, CODE_LIFE


def check_delete_code(user, code):
    """Devuelve un mensaje de error o None si el código es correcto."""
    data = cache.get(_code_key(user))
    now = int(time.time())
    if not data:
        return "El código venció. Escribí el código nuevo que aparece."
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    h = _hash(code)
    if now <= data["exp"] + CODE_GRACE and hmac.compare_digest(h, data["hash"]):
        return None
    if data.get("prev_hash") and now <= data.get("prev_until", 0) and hmac.compare_digest(h, data["prev_hash"]):
        return None
    if now > data["exp"] + CODE_GRACE:
        return "El código cambió. Escribí el código nuevo que aparece."
    data["tries"] += 1
    if data["tries"] >= CODE_MAX_TRIES:
        cache.delete(_code_key(user))
        return "Demasiados intentos. Esperá el código nuevo."
    cache.set(_code_key(user), data, CODE_LIFE + 60)
    left = CODE_MAX_TRIES - data["tries"]
    return f"El código no coincide. Te quedan {left} intento{'s' if left != 1 else ''}."


@login_required
@require_POST
def account_delete_code(request):
    """Pasos 1-2 superados: valida contraseña y ELIMINAR y devuelve un código para mostrar."""
    error = check_delete_confirmation(request.user, request.POST.get("password"), request.POST.get("confirm"))
    if error:
        return JsonResponse({"ok": False, "message": error}, status=400)
    code, life = new_delete_code(request.user)
    return JsonResponse({"ok": True, "code": code, "expires_in": life})


@login_required
@require_POST
def account_delete(request):
    from .account_deletion import delete_account

    user = request.user
    error = (check_delete_confirmation(user, request.POST.get("password"), request.POST.get("confirm"))
             or check_delete_code(user, request.POST.get("code")))
    ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
    if error:
        if ajax:
            return JsonResponse({"ok": False, "message": error}, status=400)
        messages.error(request, error)
        return redirect(reverse("edit_profile") + "?eliminar=1#cuenta")
    cache.delete(_code_key(user))
    logout(request)
    delete_account(user)
    messages.success(request, "Tu cuenta fue eliminada. Gracias por haber sido parte de IGUALO 💚")
    if ajax:
        return JsonResponse({"ok": True, "redirect": reverse("home")})
    return redirect("home")
