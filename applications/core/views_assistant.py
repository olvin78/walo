"""Endpoint del filtro con IA (ver assistant.py)."""
import json
import logging

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from . import assistant

logger = logging.getLogger(__name__)

MAX_MESSAGE = 300
MAX_HISTORY = 10
DAY = 60 * 60 * 24


def _take_quota(request, kind="ia") -> bool:
    """Descuenta un uso. Hay tope por persona y tope global al día: la IA cuesta dinero y Wikipedia es de todos ("web")."""
    day = timezone.localdate().isoformat()
    if request.user.is_authenticated:
        who, limit = f"u{request.user.pk}", settings.ASSISTANT_DAILY_USER
    else:
        ip = (request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get("REMOTE_ADDR") or "").split(",")[0].strip()
        who, limit = f"ip{ip[:45]}", settings.ASSISTANT_DAILY_ANON
    total = settings.ASSISTANT_DAILY_TOTAL
    if kind == "web":
        limit, total = 300, 5000
    keys = ((f"{kind}:{day}:{who}", limit), (f"{kind}:{day}:total", total))
    used = [cache.get(k, 0) for k, _ in keys]
    if any(n >= top for n, (_, top) in zip(used, keys)):
        return False
    for n, (k, _) in zip(used, keys):
        cache.set(k, n + 1, DAY)
    return True


def _clean_history(raw) -> list[dict]:
    """Turnos anteriores para la IA. Un texto suelto cuenta como dicho por la persona."""
    if not isinstance(raw, list):
        return []
    turns = []
    for h in raw[-MAX_HISTORY:]:
        h = {"text": h} if isinstance(h, str) else h
        if isinstance(h, dict) and isinstance(h.get("text"), str) and h["text"].strip():
            role = "assistant" if h.get("role") == "assistant" else "user"
            if turns or role == "user":  # la conversación empieza por la persona
                turns.append({"role": role, "content": h["text"][:MAX_MESSAGE * 2]})
    return turns


@never_cache
@require_http_methods(["GET", "POST"])
def assistant_view(request):
    if request.method == "GET":
        # Las páginas públicas están cacheadas: el token CSRF se pide al abrir el popup
        return JsonResponse({"csrf": get_token(request), "ai": assistant.ai_enabled()})

    try:
        body = json.loads(request.body)
    except ValueError:
        body = None
    message = body.get("message") if isinstance(body, dict) else None
    if not isinstance(message, str) or not message.strip():
        return JsonResponse({"error": "Escribí qué estás buscando."}, status=400)
    message = message.strip()
    if len(message) > MAX_MESSAGE:
        return JsonResponse({"error": f"El mensaje es muy largo (máximo {MAX_MESSAGE} caracteres)."}, status=400)

    history = _clean_history(body.get("history"))
    if assistant.ai_enabled() and _take_quota(request):
        try:
            return JsonResponse({"mode": "ai", **assistant.reply_ai(message, history)})
        except assistant.AssistantUnavailable as e:
            logger.warning("Filtro con IA no disponible, se interpreta por reglas: %s", e)
    said = [h["content"] for h in history if h["role"] == "user"]
    if not _take_quota(request, "web"):
        return JsonResponse({"error": "Ya hiciste muchas consultas hoy. Usá los filtros o volvé mañana."}, status=429)
    return JsonResponse({"mode": "basic", **assistant.answer_basic(message, said)})
