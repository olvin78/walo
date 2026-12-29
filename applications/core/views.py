import json
import math
import os
import re
import shutil
import time
import unicodedata
import uuid
import requests
from django.core.files import File
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.models import User
from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, Http404
from django.urls import reverse
from django.db.models import Q, Count
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.text import Truncator
import datetime
from django.db import models
from django.views.decorators.csrf import csrf_exempt
from .models import Listing, Category, Subcategory, Department, City, department_listings_q, Review, Profile, Conversation, Message, Story, ProfileReview, BugReport, MarketingConsent, ListingImage, SearchHistory, SystemPaymentSetting, MessageReaction, ListingReport, ProfileReport
from .decorators import cache_public_page
from .templatetags.home_tags import cprice
from .search import search_any, search_listings
from . import paypal
from . import stripe_client

HERO_POOL_SIZE = 24


@cache_public_page(timeout=settings.CACHE_HOME_TTL, vary_on_query=True)
def home(request):
    """
    Home marketplace: hero con buscador, categorías con conteo, destacados,
    feed reciente, vitrinas por categoría y zonas con más anuncios.
    La búsqueda vive en /explorar/; enlaces antiguos /?q= se redirigen allí.
    """
    from django.db.models import Count
    from urllib.parse import urlencode

    legacy = {k: request.GET[k] for k in ("q", "category") if request.GET.get(k)}
    if legacy:
        return redirect(f"{reverse('explore')}?{urlencode(legacy)}")

    active_q = Q(listings__status=Listing.STATUS_ACTIVE)
    active = Listing.objects.filter(status=Listing.STATUS_ACTIVE).select_related(
        "user", "user__profile", "category", "city", "department"
    )

    # Se muestran todas las categorías (sin cantidades en la UI); n solo sirve
    # para elegir las vitrinas.
    categories = list(
        Category.objects.annotate(n=Count("listings", filter=active_q)).order_by("order", "name")
    )

    # Portada visual de cada categoría: su imagen (admin) o, si no tiene, la
    # foto del anuncio más reciente/destacado de esa categoría.
    with_image = active.exclude(image="").exclude(image__isnull=True).annotate(
        photo_n=Count("images", distinct=True) + 1
    )
    covers = {}
    for l in with_image.order_by(*_feat("-created_at"))[:400]:
        covers.setdefault(l.category_id, l)
    for c in categories:
        if c.image:
            c.cover = c.get_thumb
        elif c.id in covers:
            c.cover = covers[c.id].get_thumb
        else:
            c.cover = None

    # Destacados: pagados / Pro si el sistema de pagos está activo; si no hay
    # suficientes, se completa con los más guardados en favoritos.
    featured = []
    if SystemPaymentSetting.get_solo().enabled:
        # Primero los que pagaron «Portada» (rotan al azar), luego destacados y PRO
        now = timezone.now()
        home = list(with_image.filter(home_until__gt=now).order_by("?")[:10])
        featured = home + list(with_image.filter(
            Q(is_featured_paid=True) | Q(user__profile__is_pro=True)
        ).exclude(pk__in=[l.pk for l in home]).order_by("?")[: 10 - len(home)])
    if len(featured) < 8:
        seen = [l.pk for l in featured]
        featured += list(
            with_image.exclude(pk__in=seen)
            .annotate(fav_n=Count("favorites", distinct=True))
            .order_by(*_feat("-fav_n", "-created_at"))[: 10 - len(featured)]
        )

    # Hero: anuncios al azar que van rotando en las 3 tarjetas (home-v2.js).
    # Entran primero los que pagaron «Portada»; máximo 3 por categoría para que haya variedad.
    paid_home = [l for l in featured if l.home_until and l.home_until > timezone.now()]
    hero_pool, per_cat = [], {}
    for l in paid_home + list(with_image.exclude(pk__in=[l.pk for l in paid_home]).order_by("?")[:80]):
        if per_cat.get(l.category_id, 0) < 3:
            per_cat[l.category_id] = per_cat.get(l.category_id, 0) + 1
            hero_pool.append(l)
        if len(hero_pool) == HERO_POOL_SIZE:
            break
    hero_cards, hero_cats = [], set()
    for l in hero_pool:
        if l.category_id not in hero_cats and len(hero_cards) < 3:
            hero_cards.append(l)
            hero_cats.add(l.category_id)

    # Anuncio de ejemplo para la demo del chat: un producto (no inmueble/empleo)
    chat_item = (
        with_image.filter(category__slug__in=["electronica", "vehiculos", "hogar", "deportes"], condition__isnull=False)
        .order_by(*_feat("-created_at")).first()
        or (hero_cards[0] if hero_cards else None)
    )

    latest = list(with_image.order_by("-bumped_at", "-created_at")[:24])
    feed_tabs = []
    for l in latest:
        if l.category not in feed_tabs:
            feed_tabs.append(l.category)

    # Vitrinas: las 2 categorías con más inventario (mín. 5 con foto)
    spotlights = []
    for cat in sorted(categories, key=lambda c: -c.n):
        items = list(with_image.filter(category=cat).order_by(*_feat("-created_at"))[:5])
        if len(items) >= 5:
            spotlights.append({"category": cat, "items": items})
        if len(spotlights) == 1:  # una sola vitrina: la categoría con más anuncios
            break

    departments = list(
        Department.objects.annotate(n=Count("listings", filter=active_q))
        .filter(n__gt=0).order_by("-n", "name")[:8]
    )

    fav_ids = set()
    if request.user.is_authenticated:
        fav_ids = set(request.user.favorite_listings.values_list("id", flat=True))

    context = {
        "categories": categories,
        "featured": featured,
        "hero_cards": hero_cards,
        "hero_rotation": {
            "cards": [{"id": l.id, "url": l.get_absolute_url(), "img": l.get_medium, "title": l.title,
                       "price": cprice(l), "cat": l.category_id} for l in hero_pool],
            "news": [f"{Truncator(l.title).chars(24)} · {l.city.name if l.city_id else 'Nicaragua'}" for l in latest[:8]],
        },
        "chat_item": chat_item,
        "latest": latest,
        "feed_tabs": feed_tabs[:8],
        "spotlights": spotlights,
        "departments": departments,
        "all_departments": Department.objects.order_by("order", "name"),
        "fav_ids": fav_ids,
        "stats": {
            "listings": active.count(),
            "sellers": active.values("user").distinct().count(),
            "cities": active.exclude(city__isnull=True).values("city").distinct().count(),
            "categories": len(categories),
        },
        "eco": _eco_stats(),
    }
    return render(request, "core/home.html", context)


def _eco_stats(per_category=False):
    """Datos reales para el mensaje de reutilización (sin cifras inventadas)."""
    from django.db.models import Count
    active = Listing.objects.filter(status=Listing.STATUS_ACTIVE)
    total = active.count()
    used_active = active.filter(condition="used").count()
    data = {
        "used_active": used_active,
        "total_active": total,
        "used_pct": round(100 * used_active / total) if total else 0,
        "second_life": Listing.objects.filter(status=Listing.STATUS_SOLD, condition="used").count(),
        "sellers": Listing.objects.filter(condition="used").values("user").distinct().count(),
    }
    if per_category:
        rows = (active.values("category__name", "category__icon", "category__slug")
                .annotate(n=Count("id"), used=Count("id", filter=Q(condition="used")))
                .filter(n__gte=3).order_by())
        cats = [{"name": r["category__name"], "icon": r["category__icon"], "slug": r["category__slug"],
                 "pct": round(100 * r["used"] / r["n"]), "used": r["used"], "n": r["n"]} for r in rows if r["used"]]
        data["categories"] = sorted(cats, key=lambda c: (-c["pct"], -c["used"]))[:8]
    return data


@cache_public_page(timeout=settings.CACHE_HOME_TTL)
def sustainability_view(request):
    return render(request, "core/sustainability.html", {"eco": _eco_stats(per_category=True)})

def _feat(*rest):
    """Orden con prioridad para destacados/Pro, solo si el sistema de pagos está activo (admin)."""
    if SystemPaymentSetting.get_solo().enabled:
        return ("-is_featured_paid",) + rest
    return rest


FEATURED_SLOTS = (0, 1, 10, 19)  # posiciones de los destacados en cada página de 24


def _with_featured_slots(items, pool_ids, page_number, seed):
    """Intercala destacados en `items` (lista de la página). Cada página toma los
    siguientes de una rotación barajada con `seed`, sin repetirlos entre páginas."""
    if not pool_ids:
        return items
    import random
    order = sorted(pool_ids)
    random.Random(str(seed or random.random())).shuffle(order)
    per = len(FEATURED_SLOTS)
    chosen = order[(page_number - 1) * per: page_number * per]
    if not chosen:
        return items
    by_id = {l.id: l for l in Listing.objects.filter(id__in=chosen).select_related(
        'user', 'user__profile', 'category', 'city').annotate(photo_n=Count('images', distinct=True) + 1)}
    out = list(items)
    for slot, lid in zip(FEATURED_SLOTS, chosen):
        if lid in by_id:
            out.insert(min(slot, len(out)), by_id[lid])
    return out


EXPLORE_PAGE_SIZE = 24
EXPLORE_SORTS = {
    "-created_at": "Más recientes",
    "price_asc": "Menor precio",
    "price_desc": "Mayor precio",
    "popular": "Más guardados",
}
EXPLORE_DAYS = {"1": "Últimas 24 horas", "7": "Últimos 7 días", "30": "Últimos 30 días"}
# Pasos del deslizador de precio (crecen con el precio: sirve igual para un celular que para un carro).
EXPLORE_PRICE_STEPS = [
    0, 100, 250, 500, 750, 1000, 1500, 2000, 3000, 4000, 5000, 7500, 10000, 15000, 20000,
    30000, 40000, 50000, 75000, 100000, 150000, 200000, 300000, 500000, 750000, 1000000,
]


def _explore_price(value):
    """Precio de un filtro: número entero positivo o None (ignora basura)."""
    try:
        v = int(float(str(value).replace(",", "").strip()))
        return v if v >= 0 else None
    except (TypeError, ValueError):
        return None


@cache_public_page(timeout=settings.CACHE_CATEGORY_TTL, vary_on_query=True)
def explore(request):
    """
    Explorar: buscador + filtros (categoría, subcategoría, precio, condición,
    departamento, fecha, con fotos, verificados), orden y paginación con
    "cargar más" (?partial=1 devuelve solo las tarjetas).
    """
    from django.core.paginator import Paginator
    from django.db.models import Count

    g = request.GET
    query = (g.get('q') or '').strip()[:100]
    sort = g.get('sort') or '-created_at'
    if sort not in EXPLORE_SORTS:
        sort = '-created_at'

    listings = Listing.objects.filter(status=Listing.STATUS_ACTIVE).select_related(
        'user', 'user__profile', 'category', 'city', 'city__department'
    )
    if query:
        listings = search_listings(listings, query)
    # Términos que propone el asistente ✦: basta con que coincida uno
    any_terms = [t.strip()[:40] for t in (g.get('any') or '').split(',') if t.strip()][:8]
    if any_terms:
        listings = search_any(listings, any_terms)

    # --- Categoría / subcategoría ---
    current_category = current_subcategory = None
    sub_slug = g.get('subcategory', '')
    if sub_slug and sub_slug != 'all':
        current_subcategory = Subcategory.objects.select_related('category').filter(slug=sub_slug).first()
        if current_subcategory:
            current_category = current_subcategory.category
    cat_slug = g.get('category', '')
    if cat_slug:
        current_category = Category.objects.filter(slug=cat_slug).first() or current_category
    if current_category:
        listings = listings.filter(category=current_category)
    if current_subcategory and current_subcategory.category_id == getattr(current_category, 'id', None):
        listings = listings.filter(subcategory=current_subcategory)
    else:
        current_subcategory = None

    # --- Condición, ubicación, fecha, fotos, verificados ---
    condition = g.get('condition') if g.get('condition') in ('new', 'used') else ''
    if condition:
        listings = listings.filter(condition=condition)

    department = Department.objects.filter(slug=g.get('dept')).first() if g.get('dept') else None
    if department:
        listings = listings.filter(Q(department=department) | Q(city__department=department))
    location_filter = (g.get('location') or '').strip()[:80]
    if location_filter:
        listings = listings.filter(
            Q(address_text__icontains=location_filter) | Q(city__name__icontains=location_filter)
            | Q(city__department__name__icontains=location_filter) | Q(department__name__icontains=location_filter)
        )

    days = g.get('days') if g.get('days') in EXPLORE_DAYS else ''
    if days:
        listings = listings.filter(created_at__gte=timezone.now() - datetime.timedelta(days=int(days)))
    with_photos = g.get('photos') == '1'
    if with_photos:
        listings = listings.exclude(image='').exclude(image__isnull=True)
    verified = g.get('verified') == '1'
    if verified:
        listings = listings.filter(user__profile__is_verified=True)
    hide_reserved = g.get('hide_reserved') == '1'
    if hide_reserved:
        listings = listings.filter(is_reserved=False)

    # --- Precio (al final: el histograma usa todos los demás filtros) ---
    price_base = listings
    min_price, max_price = _explore_price(g.get('min_price')), _explore_price(g.get('max_price'))
    if min_price is not None and max_price is not None and min_price > max_price:
        min_price, max_price = max_price, min_price
    if min_price is not None:
        listings = listings.filter(price__gte=min_price)
    if max_price is not None:
        listings = listings.filter(price__lte=max_price)

    # --- Orden ---
    if sort == 'price_asc':
        listings = listings.order_by('price', '-created_at')
    elif sort == 'price_desc':
        listings = listings.order_by('-price', '-created_at')
    elif sort == 'popular':
        listings = listings.annotate(fav_n=Count('favorites', distinct=True)).order_by('-fav_n', '-created_at')
    elif any_terms:
        listings = listings.order_by('-any_score', '-bumped_at', '-created_at', '-id')
    elif not query:
        listings = listings.order_by('-bumped_at', '-created_at', '-id')
    # con búsqueda y orden por defecto se respeta la relevancia de search_listings()

    listings = listings.annotate(photo_n=Count('images', distinct=True) + 1)

    # Destacados: se sacan del listado normal y se intercalan en posiciones fijas
    # de cada página, rotando entre todos los que coinciden con la búsqueda.
    featured_pool = []
    if SystemPaymentSetting.get_solo().enabled and sort in ('-created_at', 'popular'):
        featured_pool = list(listings.filter(is_featured_paid=True).values_list('id', flat=True))
        if featured_pool:
            listings = listings.exclude(id__in=featured_pool)
    page = Paginator(listings, EXPLORE_PAGE_SIZE).get_page(g.get('page'))
    total = page.paginator.count + len(featured_pool)
    import random
    fs_seed = g.get('fs') or str(random.randint(1, 99999))
    page_items = _with_featured_slots(list(page.object_list), featured_pool, page.number, fs_seed)
    shown = page.end_index() + min(len(featured_pool), page.number * len(FEATURED_SLOTS))

    fav_ids = set()
    if request.user.is_authenticated:
        fav_ids = set(request.user.favorite_listings.values_list('id', flat=True))

    # Parámetros actuales sin la página (para "cargar más" y enlaces)
    params = g.copy()
    for k in ('page', 'partial', 'ref'):
        params.pop(k, None)
    base_qs = params.urlencode()
    if featured_pool and 'fs' not in params:
        base_qs = (base_qs + '&' if base_qs else '') + f"fs={fs_seed}"


    if g.get('partial') == '1':
        html = render(request, 'core/partials/explore_cards.html', {
            'listings': page_items, 'fav_ids': fav_ids,
        }).content.decode()
        return JsonResponse({
            'html': html, 'has_next': page.has_next(),
            'next_page': page.next_page_number() if page.has_next() else None,
            'shown': shown, 'total': total,
        })

    # Filtros activos (para las "pastillas" que se pueden quitar)
    def without(*keys):
        p = params.copy()
        for k in keys:
            p.pop(k, None)
        qs = p.urlencode()
        return reverse('explore') + ('?' + qs if qs else '')

    active = []
    if query:
        active.append((f'“{query}”', without('q')))
    if any_terms:
        active.append(('✦ ' + ', '.join(any_terms), without('any')))
    if current_category:
        active.append((f'{current_category.icon} {current_category.name}', without('category', 'subcategory')))
    if current_subcategory:
        active.append((current_subcategory.name, without('subcategory')))
    if min_price is not None or max_price is not None:
        if min_price is not None and max_price is not None:
            label = f'C$ {min_price:,} – {max_price:,}'
        elif min_price is not None:
            label = f'Desde C$ {min_price:,}'
        else:
            label = f'Hasta C$ {max_price:,}'
        active.append((label, without('min_price', 'max_price')))
    if condition:
        active.append(('Nuevo' if condition == 'new' else 'Usado', without('condition')))
    if department:
        active.append((f'📍 {department.name}', without('dept')))
    if location_filter:
        active.append((f'📍 {location_filter}', without('location')))
    if days:
        active.append((EXPLORE_DAYS[days], without('days')))
    if with_photos:
        active.append(('Con fotos', without('photos')))
    if verified:
        active.append(('Vendedores verificados', without('verified')))
    if hide_reserved:
        active.append(('Sin reservados', without('hide_reserved')))
    filters_count = len(active) - (1 if query else 0) - (1 if any_terms else 0) - (1 if current_category else 0) - (1 if current_subcategory else 0)

    is_filtered = bool(active)
    categories = list(Category.objects.order_by('order', 'name'))
    subcategories = []
    if current_category:
        subcategories = list(
            current_category.subcategories.order_by('order', 'name')
        )

    # Populares (solo en la vista general, sin filtros)
    popular = []
    if not is_filtered and page.number == 1 and sort == '-created_at':
        popular = list(
            Listing.objects.filter(status=Listing.STATUS_ACTIVE).exclude(image='').exclude(image__isnull=True)
            .select_related('user', 'user__profile', 'category', 'city')
            .annotate(fav_n=Count('favorites', distinct=True), photo_n=Count('images', distinct=True) + 1)
            .order_by(*_feat('-fav_n', '-created_at'))[:10]
        )

    # Filas horizontales (móvil): recién publicados, gangas y una por categoría
    rails = []
    if popular:
        active_qs = (Listing.objects.filter(status=Listing.STATUS_ACTIVE)
                     .select_related('user', 'user__profile', 'category', 'city')
                     .annotate(photo_n=Count('images', distinct=True) + 1))
        with_img = active_qs.exclude(image='').exclude(image__isnull=True)
        rails.append({'title': 'Recién publicados', 'eyebrow': '🆕', 'url': reverse('explore') + '?sort=-created_at#resultados',
                      'items': list(with_img.order_by('-created_at')[:12])})
        cheap = list(with_img.filter(price__gt=0, price__lte=1000, is_negotiable=False).order_by('-created_at')[:12])
        if len(cheap) >= 3:
            rails.append({'title': 'Gangas: menos de C$ 1,000', 'eyebrow': '💸', 'url': reverse('explore') + '?max_price=1000',
                          'items': cheap})
        by_cat = {}
        for l in active_qs.order_by('-created_at'):
            bucket = by_cat.setdefault(l.category_id, [])
            if len(bucket) < 10:
                bucket.append(l)
        for c in categories:
            items = by_cat.get(c.id, [])
            if len(items) >= 3:
                rails.append({'title': c.name, 'eyebrow': c.icon, 'url': reverse('explore') + f'?category={c.slug}',
                              'items': items, 'color': c})

    recommended = []
    if not total:
        recommended = list(get_search_recommendations(query, current_category, request.user) or [])[:8]

    if query and page.number == 1:
        save_search_query(request.user, query, category=current_category, results_count=total)

    trending = list(
        SearchHistory.objects.filter(results_count__gt=0, created_at__gte=timezone.now() - datetime.timedelta(days=30))
        .values('normalized_query').annotate(n=Count('id')).order_by('-n')[:8]
        .values_list('normalized_query', flat=True)
    )
    if len(trending) < 6:
        for t in ('iphone', 'moto', 'laptop', 'casa', 'playstation', 'toyota', 'refrigeradora', 'bicicleta'):
            if t not in trending:
                trending.append(t)
    trending = trending[:8]

    context = {
        'listings': page_items,
        'page': page,
        'total': total,
        'shown': shown,
        'has_results': total > 0,
        'base_qs': base_qs,
        'query': query,
        'any_terms': ','.join(any_terms),
        'sort': sort,
        'sorts': EXPLORE_SORTS,
        'categories': categories,
        'current_category': current_category,
        'current_subcategory': current_subcategory,
        'subcategories': subcategories,
        'min_price': min_price,
        'max_price': max_price,
        'price_steps': ','.join(str(v) for v in EXPLORE_PRICE_STEPS),
        'price_hist': _explore_price_hist(price_base),
        'condition': condition,
        'departments': Department.objects.order_by('order', 'name'),
        'department': department,
        'loc': location_filter,
        'days': days,
        'days_options': EXPLORE_DAYS,
        'with_photos': with_photos,
        'verified': verified,
        'hide_reserved': hide_reserved,
        'active_filters': active,
        'filters_count': filters_count,
        'is_filtered': is_filtered,
        'popular': popular,
        'recommended': recommended,
        'rails': rails,
        'trending': trending,
        'fav_ids': fav_ids,
    }
    return render(request, 'core/explore.html', context)


def _explore_price_hist(qs):
    """Cuántos anuncios caen entre cada par de pasos del deslizador (altura relativa 0-100)."""
    import bisect
    steps = EXPLORE_PRICE_STEPS
    counts = [0] * len(steps)  # el último cubo = "más del último paso"
    for price in qs.order_by().values_list('price', flat=True):
        if price is None:
            continue
        i = bisect.bisect_right(steps, float(price)) - 1
        counts[max(0, min(i, len(steps) - 1))] += 1
    top = max(counts) or 1
    return [round(100 * c / top) for c in counts]


def explore_suggest(request):
    """Sugerencias del buscador: categorías, subcategorías y anuncios que coinciden."""
    q = (request.GET.get('q') or '').strip()[:60]
    if len(q) < 2:
        return JsonResponse({'categories': [], 'listings': []})
    from .search import _normalize
    nq = _normalize(q)
    cats = []
    for c in Category.objects.order_by('order', 'name'):
        if nq in _normalize(c.name):
            cats.append({'label': c.name, 'icon': c.icon, 'url': reverse('explore') + '?category=' + c.slug})
    for sc in Subcategory.objects.select_related('category').order_by('order', 'name'):
        if nq in _normalize(sc.name) and len(cats) < 6:
            cats.append({'label': sc.name, 'icon': sc.icon or sc.category.icon, 'sub': sc.category.name,
                         'url': reverse('explore') + f'?category={sc.category.slug}&subcategory={sc.slug}'})
    items = []
    active = Listing.objects.filter(status=Listing.STATUS_ACTIVE).select_related('category', 'city')
    qs = list(search_listings(active, q)[:6])
    if len(qs) < 6:
        # Mientras se escribe la palabra aún está incompleta ("cel", "sams"): buscar por prefijo
        words = [w for w in q.split() if w]
        prefix = active.exclude(id__in=[l.id for l in qs])
        for w in words:
            prefix = prefix.filter(Q(title__istartswith=w) | Q(title__icontains=' ' + w))
        qs += list(prefix.order_by('-created_at')[:6 - len(qs)])
    for l in qs:
        items.append({
            'title': l.title, 'url': l.get_absolute_url(),
            'price': 'Negociable' if (l.is_negotiable or not l.price) else f'C$ {int(l.price):,}',
            'thumb': l.get_thumb or '', 'icon': l.category.icon,
            'place': l.city.name if l.city_id else '',
        })
    return JsonResponse({'categories': cats[:6], 'listings': items})


def normalize_query(query):
    if not query:
        return ""
    # Convertir a minúsculas y quitar espacios extra
    query = query.lower().strip()
    # Quitar tildes
    query = "".join(
        c for c in unicodedata.normalize('NFD', query)
        if unicodedata.category(c) != 'Mn'
    )
    # Limitar longitud
    return query[:100]


def save_search_query(user, query, category=None, results_count=0):
    if not user.is_authenticated or not query.strip():
        return
        
    normalized = normalize_query(query)
    if not normalized:
        return

    # Evitar duplicados recientes (ej: 10 min)
    time_threshold = timezone.now() - datetime.timedelta(minutes=10)
    recent_search = SearchHistory.objects.filter(
        user=user, 
        normalized_query=normalized,
        updated_at__gte=time_threshold
    ).first()
    
    if recent_search:
        recent_search.results_count = results_count
        if category:
            recent_search.category = category
        recent_search.save()
    else:
        SearchHistory.objects.create(
            user=user,
            query=query[:255],
            normalized_query=normalized,
            category=category,
            results_count=results_count
        )


def get_personalized_recommendations(user, limit=8):
    if not user.is_authenticated:
        return Listing.objects.filter(is_active=True).order_by('-created_at')[:limit]
        
    # 1. Ver qué categorías busca más
    top_categories = SearchHistory.objects.filter(user=user, category__isnull=False).values('category').annotate(count=models.Count('id')).order_by('-count')[:2]
    category_ids = [item['category'] for item in top_categories]
    
    # 2. Ver términos recientes (más allá de categorías)
    recent_searches = SearchHistory.objects.filter(user=user).order_by('-updated_at')[:5]
    queries = [s.normalized_query for s in recent_searches if len(s.normalized_query) > 2]
    
    recommendations = Listing.objects.filter(is_active=True).exclude(user=user)
    
    queries_q = Q()
    for q in queries:
        queries_q |= Q(title__icontains=q) | Q(description__icontains=q)
    
    # Prioridad: Categorías o Términos
    personalized = recommendations.filter(
        Q(category_id__in=category_ids) | queries_q
    ).distinct().order_by('-created_at')[:limit]
    
    # Fallback si no hay suficientes
    if personalized.count() < limit:
        existing_ids = personalized.values_list('id', flat=True)
        extras = Listing.objects.filter(is_active=True).exclude(user=user).exclude(id__in=existing_ids).order_by('-created_at')[:limit - personalized.count()]
        return list(personalized) + list(extras)
        
    return personalized


def get_search_recommendations(query, current_category=None, user=None):
    """
    Función helper para obtener recomendaciones cuando la búsqueda falla.
    """
    recommended = Listing.objects.filter(is_active=True)
    
    # Mapeo de palabras clave comunes
    mappings = {
        'comida': 'otros', 'alimento': 'otros', 'fruta': 'otros', 'manzana': 'otros', 'comidas': 'otros',
        'coche': 'vehiculos', 'carro': 'v-car', 'moto': 'vehiculos', 'truck': 'vehiculos', 'camioneta': 'v-car',
        'celular': 'celulares', 'telefono': 'celulares', 'iphone': 'celulares', 'movil': 'celulares', 'teléfono': 'celulares', 'móvil': 'celulares',
        'ropa': 'm-moda', 'camisa': 'ropa', 'pantalon': 'ropa', 'zapato': 'ropa', 'vestido': 'ropa', 'moda': 'moda',
        'tablet': 'tecnologia', 'pc': 'tecnologia', 'computadora': 'tecnologia', 'laptop': 'tecnologia', 'tech': 'tecnologia',
        'juego': 'videojuegos', 'consola': 'videojuegos', 'ps5': 'videojuegos', 'nintendo': 'videojuegos', 'xbox': 'videojuegos', 'gamer': 'videojuegos',
        'casa': 'inmuebles', 'apartamento': 'inmuebles', 'alquiler': 'inmuebles', 'terreno': 'inmuebles', 'oficina': 'inmuebles',
        'pelota': 'deportes', 'balon': 'deportes', 'gym': 'deportes', 'deporte': 'deportes', 'futbol': 'deportes',
        'mueble': 'hogar', 'decoracion': 'hogar', 'sofa': 'hogar', 'cama': 'hogar',
    }
    
    query_str = query.lower() if query else ""
    tokens = query_str.split()
    matched_cat_slugs = []
    for token in tokens:
        if token in mappings:
            matched_cat_slugs.append(mappings[token])
            
    # Caso 1: Por categoría mapeada (búsqueda actual)
    if matched_cat_slugs:
        cat_results = recommended.filter(category__slug__in=matched_cat_slugs).order_by('-created_at')[:8]
        if cat_results.exists():
            return cat_results

    # Caso 2: Por coincidencia parcial sencilla (búsqueda actual)
    if query_str:
        search_q = Q()
        for token in tokens:
            if len(token) > 2:
                search_q |= Q(title__icontains=token) | Q(category__name__icontains=token)
        
        sim_results = recommended.filter(search_q).order_by('-created_at')[:8]
        if sim_results.exists():
            return sim_results

    # Caso 3: Recomendaciones personalizadas basadas en HISTORIAL
    if user and user.is_authenticated:
        perso = get_personalized_recommendations(user, limit=8)
        if perso:
            return perso

    # Caso 4: Fallback a productos recientes (nada relacionado encontrado)
    return recommended.order_by('-created_at')[:8]


@cache_public_page(timeout=settings.CACHE_CITY_TTL)
def city_landing(request, city_slug):
    department = get_object_or_404(Department, slug=city_slug)
    listings = Listing.objects.filter(status=Listing.STATUS_ACTIVE).filter(department_listings_q(department)).order_by("-created_at")
    has_results = listings.exists()
    # 3D: categorías con inventario ACTIVE real dentro de este departamento
    # (mismo filtro geográfico que "listings", nunca todas las categorías).
    department_categories = Category.objects.filter(
        id__in=listings.values_list("category_id", flat=True)
    ).order_by("order", "name")
    context = {
        "city_slug": city_slug,
        "city_name": department.name,
        "category": None,
        "listings": listings,
        "has_results": has_results,
        "department_categories": department_categories,
    }
    return render(request, "core/city_landing.html", context)


@cache_public_page(timeout=settings.CACHE_CITY_TTL)
def city_category_landing(request, city_slug, category_slug):
    department = get_object_or_404(Department, slug=city_slug)
    category = get_object_or_404(Category, slug=category_slug)
    listings = Listing.objects.filter(status=Listing.STATUS_ACTIVE).filter(
        department_listings_q(department), category=category,
    ).order_by("-created_at")
    has_results = listings.exists()
    context = {
        "city_slug": city_slug,
        "city_name": department.name,
        "category": category,
        "listings": listings,
        "has_results": has_results,
    }
    return render(request, "core/city_landing.html", context)

# --- Formulario de anuncios: validación por campo y conservación de imágenes ---

_PENDING_TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
_PENDING_ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic", ".heif"}
_PENDING_MAX_AGE = 60 * 60 * 24  # 24 horas
_FIELD_LABELS = {
    "title": "título",
    "description": "descripción",
    "price": "precio",
    "category": "categoría",
}


def _pending_root():
    return os.path.join(settings.MEDIA_ROOT, "listings", "pending")


def _safe_pending_token(token):
    return token if token and _PENDING_TOKEN_RE.match(str(token)) else None


def _pending_files(token):
    """Devuelve [(url, nombre)] de las imágenes conservadas para un token."""
    token = _safe_pending_token(token)
    if not token:
        return []
    target = os.path.join(_pending_root(), token)
    if not os.path.isdir(target):
        return []
    names = sorted(n for n in os.listdir(target) if os.path.isfile(os.path.join(target, n)))
    return [(settings.MEDIA_URL + "listings/pending/%s/%s" % (token, n), n) for n in names]


def _cleanup_pending_files():
    """Borra reservas de imágenes con más de 24 horas sin usarse."""
    root = _pending_root()
    if not os.path.isdir(root):
        return
    limit = time.time() - _PENDING_MAX_AGE
    for name in os.listdir(root):
        path = os.path.join(root, name)
        try:
            if os.path.isdir(path) and os.path.getmtime(path) < limit:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


def _stash_pending_images(token, kept_names, new_files):
    """
    Conserva las imágenes del formulario tras un error de validación para que
    la galería multimedia no se vacíe en el siguiente intento.
    Devuelve (token, nombres, urls).
    """
    _cleanup_pending_files()
    token = _safe_pending_token(token) or uuid.uuid4().hex
    target = os.path.join(_pending_root(), token)
    os.makedirs(target, exist_ok=True)

    kept = []
    for name in kept_names or []:
        base = os.path.basename(str(name))
        if base and base not in kept and os.path.isfile(os.path.join(target, base)):
            kept.append(base)

    for existing in os.listdir(target):
        if existing not in kept:
            try:
                os.remove(os.path.join(target, existing))
            except OSError:
                pass

    for uploaded in new_files or []:
        ext = os.path.splitext(os.path.basename(uploaded.name or ""))[1].lower()
        if ext not in _PENDING_ALLOWED_EXT:
            ext = ".jpg"
        original = os.path.splitext(os.path.basename(uploaded.name or ""))[0]
        original = re.sub(r"[^A-Za-z0-9_-]+", "_", original).strip("_")[:40] or "imagen"
        index = len(kept)
        while True:
            name = "%02d_%s%s" % (index, original, ext)
            if name not in kept and not os.path.exists(os.path.join(target, name)):
                break
            index += 1
        with open(os.path.join(target, name), "wb") as handle:
            for chunk in uploaded.chunks():
                handle.write(chunk)
        kept.append(name)

    urls = [settings.MEDIA_URL + "listings/pending/%s/%s" % (token, n) for n in kept]
    return token, kept, urls


def _pending_state_from_post(post):
    """Lee el token de imágenes en reserva y las que el usuario conservó."""
    token = _safe_pending_token(post.get("pending_token"))
    pending = _pending_files(token)
    keep_raw = post.get("pending_keep")
    if keep_raw is None:
        names = [name for _, name in pending]
    else:
        indexes = [int(x) for x in str(keep_raw).split(",") if x.strip().isdigit()]
        names = [pending[i][1] for i in indexes if 0 <= i < len(pending)]
    return token, pending, names


def _pending_file_objects(token, names):
    """Abre las imágenes conservadas como archivos listos para los ImageField."""
    token = _safe_pending_token(token)
    files = []
    if not token:
        return files
    for name in names or []:
        path = os.path.join(_pending_root(), token, os.path.basename(str(name)))
        if os.path.isfile(path):
            files.append(File(open(path, "rb"), name=os.path.basename(path)))
    return files


def _ordered_new_files(token, pending, kept_names, new_images):
    """
    Archivos nuevos del formulario indexados por su clave visual:
    'p:<i>' (conservados de un intento anterior) y 'n:<j>' (recién subidos).
    Devuelve (dict clave->File, orden por defecto).
    """
    files, default = {}, []
    keep = set(kept_names or [])
    for i, (_, name) in enumerate(pending or []):
        if name in keep:
            opened = _pending_file_objects(token, [name])
            if opened:
                files[f"p:{i}"] = opened[0]
                default.append(f"p:{i}")
    for j, f in enumerate(new_images or []):
        files[f"n:{j}"] = f
        default.append(f"n:{j}")
    return files, default


def _image_order(post, valid, default):
    """Orden elegido arrastrando las fotos ('image_order'); lo que falte va al final."""
    chosen = [t.strip() for t in (post.get("image_order") or "").split(",") if t.strip() in valid]
    out, seen = [], set()
    for t in chosen + list(default):
        if t in valid and t not in seen:
            out.append(t)
            seen.add(t)
    return out


def _drop_pending_files(token):
    token = _safe_pending_token(token)
    if token:
        shutil.rmtree(os.path.join(_pending_root(), token), ignore_errors=True)


def _close_files(files):
    for handle in files:
        try:
            handle.close()
        except Exception:
            pass


def _listing_form_errors(post):
    """Valida los campos obligatorios y devuelve {campo: mensaje}."""
    title = (post.get("title") or "").strip()
    description = (post.get("description") or "").strip()
    price = (post.get("price") or "").strip()
    category_id = (post.get("category") or "").strip()
    is_negotiable = post.get("is_negotiable") == "on"

    errors = {}
    if len(title) < 3:
        errors["title"] = "Escribe un título de al menos 3 caracteres."
    if not description:
        errors["description"] = "Agrega una descripción de tu producto o servicio."
    if not category_id or not category_id.isdigit() or not Category.objects.filter(pk=int(category_id)).exists():
        errors["category"] = "Selecciona una categoría."
    if not is_negotiable:
        if not price:
            errors["price"] = "Indica un precio o activa «Precio Negociable»."
        else:
            try:
                if float(price) <= 0:
                    errors["price"] = "El precio debe ser mayor que cero."
            except ValueError:
                errors["price"] = "El precio debe ser un número válido."
    return errors


def _price_hints():
    """Rango habitual de precios por categoría (percentiles 25-75 de anuncios activos)."""
    from collections import defaultdict
    by_cat = defaultdict(list)
    for cat_id, price in Listing.objects.filter(
        status=Listing.STATUS_ACTIVE, is_negotiable=False, price__gt=0
    ).values_list("category_id", "price"):
        by_cat[cat_id].append(float(price))
    hints = {}
    for cat_id, prices in by_cat.items():
        if len(prices) < 3:
            continue
        prices.sort()
        q = lambda f: prices[min(len(prices) - 1, int(round(f * (len(prices) - 1))))]
        hints[str(cat_id)] = {"low": round(q(.25)), "mid": round(q(.5)), "high": round(q(.75)), "n": len(prices)}
    return hints


def _compose_location(barrio, city):
    """'Barrio, Municipio, Departamento' (sin repetir partes). Máx. 100 caracteres."""
    if not city:
        return barrio
    parts = [barrio] if barrio and barrio.lower() not in (city.name.lower(), f"{city.name}, {city.department.name}".lower()) else []
    parts += [city.name] + ([city.department.name] if city.department.name != city.name else [])
    return ", ".join(p for p in parts if p)[:100]


def _barrio_from(listing):
    """Quita '…, Municipio, Departamento' de la dirección para editar solo el barrio."""
    text = (listing.address_text or "").strip()
    if listing.city_id:
        for suffix in (f"{listing.city.name}, {listing.city.department.name}", listing.city.name):
            if text == suffix:
                return ""
            if text.endswith(", " + suffix):
                return text[: -len(suffix) - 2].strip()
    return text


def _listing_condition_and_city(post):
    """Estado (nuevo/usado) y municipio elegidos en el formulario."""
    condition = post.get('condition') if post.get('condition') in (Listing.CONDITION_NEW, Listing.CONDITION_USED) else None
    city = None
    city_id = post.get('city')
    if city_id and str(city_id).isdigit():
        city = City.objects.select_related('department').filter(id=city_id, is_active=True).first()
    return condition, city


def _render_listing_form(request, extra=None):
    """Renderiza el formulario de anuncios con el contexto común."""
    context = {
        "categories": Category.objects.all(),
        "subcategories": Subcategory.objects.select_related("category").all(),
        "profile_is_pro": getattr(getattr(request.user, "profile", None), "is_pro", False),
        "system_payments_enabled": SystemPaymentSetting.get_solo().enabled,
        "cities_data": [
            {"id": c.id, "name": c.name, "dept": c.department.name}
            for c in City.objects.filter(is_active=True).select_related("department").order_by("department__order", "department__name", "name")
        ],
        "price_hints": _price_hints(),
    }
    if extra:
        context.update(extra)
    # Estado y municipio actuales (reintento con errores > anuncio que se edita > vacío)
    fd, listing = context.get("form_data") or {}, context.get("listing")
    if "condition" in fd:
        context["cur_condition"] = fd.get("condition") or ""
        context["cur_city_id"] = fd.get("city_id") or ""
        context["cur_city_label"] = fd.get("city_label") or ""
        context["cur_barrio"] = fd.get("barrio", "")
    elif listing is not None:
        context["cur_condition"] = listing.condition or ""
        context["cur_city_id"] = listing.city_id or ""
        context["cur_city_label"] = f"{listing.city.name}, {listing.city.department.name}" if listing.city_id else ""
        context["cur_barrio"] = _barrio_from(listing)
    else:
        # Anuncio nuevo: si la ubicación del perfil es un municipio conocido, proponerlo
        prof_loc = (getattr(getattr(request.user, "profile", None), "location", "") or "").split(",")[0].strip()
        match = City.objects.select_related("department").filter(name__iexact=prof_loc, is_active=True).first() if prof_loc else None
        if match:
            context["cur_city_id"] = match.id
            context["cur_city_label"] = f"{match.name}, {match.department.name}"
    return render(request, "core/create_listing.html", context)


def _listing_form_error_response(request, form_data, errors, pending_token, kept_names, new_files,
                                 listing=None, is_edit=False):
    """Re-renderiza el formulario marcando los campos con error sin perder datos."""
    pending_token, kept_names, pending_urls = _stash_pending_images(pending_token, kept_names, new_files)
    if set(errors) == {"form"}:
        messages.error(request, next(iter(errors.values())))
    else:
        labels = ", ".join(_FIELD_LABELS.get(field, field) for field in errors)
        messages.error(request, "Revisa los campos marcados: %s." % labels)
    extra = {
        "form_data": form_data,
        "form_errors": errors,
        "pending_token": pending_token,
        "pending_images": pending_urls,
        "pending_keep_default": ",".join(str(i) for i in range(len(pending_urls))),
    }
    if is_edit and listing is not None:
        extra["listing"] = listing
        extra["is_edit"] = True
    return _render_listing_form(request, extra)


@login_required
def create_listing(request):
    """
    Vista pro para la creación de anuncios con interfaz premium.
    """
    if request.method == 'POST':
        title = (request.POST.get('title') or '').strip()
        description = (request.POST.get('description') or '').strip()
        price = (request.POST.get('price') or '').strip()
        is_negotiable = request.POST.get('is_negotiable') == 'on'
        category_id = request.POST.get('category')
        subcategory_id = request.POST.get('subcategory')
        location = request.POST.get('location', 'Nicaragua')
        publish_mode = request.POST.get('publish_mode', 'free')
        payment_methods_list = request.POST.getlist('payment_methods')
        payment_methods = ", ".join(payment_methods_list) if payment_methods_list else "Efectivo"

        pending_token, pending_urls, kept_names = _pending_state_from_post(request.POST)
        new_images = request.FILES.getlist('images')

        condition, city = _listing_condition_and_city(request.POST)
        barrio = (request.POST.get('location') or '').strip()
        location = _compose_location(barrio, city) or location
        form_data = {
            'title': title,
            'price': price,
            'is_negotiable': is_negotiable,
            'category_id': category_id,
            'subcategory_id': subcategory_id,
            'location': location,
            'description': description,
            'payment_methods': payment_methods_list,
            'publish_mode': publish_mode,
            'condition': condition or '',
            'city_id': str(city.id) if city else '',
            'city_label': f"{city.name}, {city.department.name}" if city else '',
            'barrio': barrio,
        }

        errors = _listing_form_errors(request.POST)
        if errors:
            return _listing_form_error_response(
                request, form_data, errors, pending_token, kept_names, new_images,
            )

        category = get_object_or_404(Category, id=category_id)
        subcategory = None
        if subcategory_id and str(subcategory_id).isdigit():
            subcategory = get_object_or_404(Subcategory, id=subcategory_id, category=category)

        # Evitar publicaciones duplicadas: si el mismo usuario ya publicó un
        # anuncio idéntico (mismo título, precio y categoría) en los últimos 2
        # minutos, se considera un doble envío y se redirige al anuncio existente.
        duplicate = Listing.objects.filter(
            user=request.user,
            title=title,
            price=price if price else None,
            category=category,
            created_at__gte=timezone.now() - datetime.timedelta(minutes=2),
        ).order_by('-created_at').first()
        if duplicate:
            _drop_pending_files(pending_token)
            messages.info(request, "Ese anuncio ya fue publicado. No se creó un duplicado.")
            return redirect(duplicate.get_absolute_url())

        # Imágenes conservadas de un intento anterior + recién subidas, en el orden elegido
        new_files, default_order = _ordered_new_files(pending_token, pending_urls, kept_names, new_images)
        images = [new_files[t] for t in _image_order(request.POST, set(new_files), default_order)]
        try:
            main_image = images[0] if images else None
            system_payments_enabled = SystemPaymentSetting.get_solo().enabled
            listing = Listing.objects.create(
                user=request.user,
                title=title,
                description=description,
                price=price if price not in (None, '') else 0,
                is_negotiable=is_negotiable,
                category=category,
                subcategory=subcategory,
                location=location,
                condition=condition,
                city=city,
                department=city.department if city else None,
                image=main_image,
                payment_methods=payment_methods,
                # Destacar ya NO es gratis: se hace después con fichas (credits.apply_boost)
            )

            # Guardar resto de imágenes en el modelo relacionado (con su posición)
            for pos, img in enumerate(images[1:], start=1):
                ListingImage.objects.create(listing=listing, image=img, position=pos)

            _drop_pending_files(pending_token)
            messages.success(request, "¡Tu anuncio ha sido publicado con éxito!")
            return redirect(listing.get_absolute_url())
        except Exception as e:
            form_data_errors = {'form': f"Hubo un error al publicar: {str(e)}"}
            return _listing_form_error_response(
                request, form_data, form_data_errors, pending_token, kept_names, new_images,
            )
        finally:
            _close_files(images)

    return _render_listing_form(request)

from .sitemaps import SUBCATEGORY_MIN_LISTINGS  # noqa: E402


@cache_public_page(timeout=settings.CACHE_CATEGORY_TTL, vary_on_query=True)
def category_detail(request, slug, sub_slug=""):
    """
    Página de categoría con las mismas tarjetas que la home: destacados,
    filtro por subcategoría, orden y paginación.
    """
    from django.core.paginator import Paginator
    from django.db.models import Count

    category = get_object_or_404(Category, slug=slug)
    base = category.listings.filter(status=Listing.STATUS_ACTIVE).select_related(
        "user", "user__profile", "category", "city"
    ).annotate(photo_n=Count("images", distinct=True) + 1)
    has_results = base.exists()

    # Subcategorías de la categoría (se muestran todas para facilitar explorar/publicar)
    subcategories = list(
        category.subcategories.order_by("order", "name")
    )
    old_sub = request.GET.get("sub")
    if old_sub and not sub_slug:  # enlaces antiguos «?sub=…»: ahora cada subcategoría tiene su página
        params = request.GET.copy()
        del params["sub"]
        target = next((sc.get_absolute_url() for sc in subcategories if sc.slug == old_sub), category.get_absolute_url())
        return redirect(target + (f"?{params.urlencode()}" if params else ""), permanent=True)
    current_sub = None
    if sub_slug:
        current_sub = next((sc for sc in subcategories if sc.slug == sub_slug), None)
        if current_sub is None:
            raise Http404("No existe esa subcategoría.")

    listings = base.filter(subcategory=current_sub) if current_sub else base
    sort = request.GET.get("sort", "recent")
    order = {"price_asc": ("price", "-created_at"), "price_desc": ("-price", "-created_at")}.get(
        sort, _feat("-bumped_at", "-created_at")
    )
    if sort not in ("price_asc", "price_desc"):
        sort = "recent"
    listings = listings.order_by(*order)

    page = Paginator(listings, 24).get_page(request.GET.get("page"))

    # Destacados (tarjetas grandes) solo en la vista general, primera página
    featured = []
    if not current_sub and page.number == 1 and sort == "recent" and SystemPaymentSetting.get_solo().enabled:
        featured = list(
            base.exclude(image="").exclude(image__isnull=True)
            .filter(Q(is_featured_paid=True) | Q(user__profile__is_pro=True))
            .order_by("-created_at")[:8]
        )

    cover = None
    if category.image:
        cover = category.get_thumb
    else:
        first = base.exclude(image="").exclude(image__isnull=True).order_by(*_feat("-created_at")).first()
        cover = first.get_medium if first else None

    fav_ids = set()
    if request.user.is_authenticated:
        fav_ids = set(request.user.favorite_listings.values_list("id", flat=True))

    context = {
        "category": category,
        "listings": page.object_list,
        "page": page,
        "has_results": has_results,
        "indexable": page.paginator.count >= (SUBCATEGORY_MIN_LISTINGS if current_sub else 1) and not request.GET,
        "subcategories": subcategories,
        "current_sub": current_sub,
        "sort": sort,
        "featured": featured,
        "cover": cover,
        "fav_ids": fav_ids,
        "other_categories": Category.objects.exclude(pk=category.pk).order_by("order", "name"),
        "cities": [("managua", "Managua"), ("leon", "León"), ("granada", "Granada"),
                   ("masaya", "Masaya"), ("esteli", "Estelí"), ("matagalpa", "Matagalpa")],
    }
    return render(request, "core/category_detail.html", context)

@cache_public_page(timeout=settings.CACHE_LISTING_TTL)
def listing_detail_slug(request, listing_id, slug):
    listing = get_object_or_404(Listing, id=listing_id)

    # Pausados/Expirados: solo el dueño (o staff). Vendidos: visibles (200 + noindex).
    if listing.status in (Listing.STATUS_PAUSED, Listing.STATUS_EXPIRED):
        if listing.user != request.user and not request.user.is_staff:
            raise Http404("No se encontró el anuncio o no está disponible actualmente.")

    if slug != listing.slug:
        return redirect(listing.get_absolute_url(), permanent=True)

    is_favorite = False
    if request.user.is_authenticated:
        is_favorite = listing.favorites.filter(id=request.user.id).exists()

    reviews = listing.reviews.all().order_by('-created_at')

    # Promedio de reseñas para el JSON-LD (schema.org AggregateRating)
    reviews_avg = listing.reviews.aggregate(models.Avg("rating"))["rating__avg"]
    review_avg = round(reviews_avg, 1) if reviews_avg is not None else None

    # Fecha de validez del precio para el JSON-LD (90 días desde hoy)
    price_valid_until = (timezone.now() + datetime.timedelta(days=90)).strftime("%Y-%m-%d")

    seller_reviews = ProfileReview.objects.filter(profile_user=listing.user)
    seller_avg = seller_reviews.aggregate(models.Avg("rating"))["rating__avg"]
    seller = listing.user
    seller_qs = Listing.objects.filter(user=seller)
    is_owner = request.user.is_authenticated and request.user == seller
    images = [img for img in listing.images.all() if img.image and (not listing.image or img.image.name != listing.image.name)]
    active_cards = (Listing.objects.filter(status=Listing.STATUS_ACTIVE).exclude(pk=listing.pk)
                    .select_related("user", "user__profile", "category", "city")
                    .annotate(photo_n=models.Count("images", distinct=True) + 1))
    similar = list(active_cards.filter(subcategory=listing.subcategory).order_by("-created_at")[:12]) if listing.subcategory_id else []
    if len(similar) < 8:
        similar += list(active_cards.filter(category=listing.category).exclude(pk__in=[l.pk for l in similar])
                        .order_by("-created_at")[: 12 - len(similar)])
    fav_ids = set(request.user.favorite_listings.values_list("id", flat=True)) if request.user.is_authenticated else set()
    price = int(listing.price) if listing.price and not listing.is_negotiable else 0
    offers = []
    if price >= 100:
        def nice(v):
            step = 10 if v < 2000 else 50 if v < 10000 else 100 if v < 50000 else 500
            return int(round(v / step) * step)
        offers = sorted({nice(price * f) for f in (0.95, 0.9, 0.85)}, reverse=True)
    from . import credits as _credits
    my_watch = None
    if request.user.is_authenticated and not is_owner:
        from .models import PriceWatch
        my_watch = PriceWatch.objects.filter(user=request.user, listing=listing).first()
    watch_options = []
    if price >= 100:
        def _round(v):
            step = 10 if v < 2000 else 50 if v < 10000 else 100 if v < 50000 else 500
            return int(round(v / step) * step)
        watch_options = [(f"−{p} %", _round(price * (100 - p) / 100)) for p in (5, 10, 20)]
    context = {
        "my_watch": my_watch,
        "watch_options": watch_options,
        "boost_options": _credits.BOOSTS,
        "boost_now": timezone.now(),
        "is_owner": is_owner,
        "gallery_extra": images,
        "photo_total": len(images) + (1 if listing.image else 0),
        "similar": similar,
        "seller_more": list(active_cards.filter(user=seller).order_by("-created_at")[:8]),
        "seller_active": seller_qs.filter(status=Listing.STATUS_ACTIVE).count(),
        "seller_sold": seller_qs.filter(status=Listing.STATUS_SOLD).count(),
        "fav_count": listing.favorites.count(),
        "chat_count": listing.conversations.filter(messages__isnull=False).distinct().count(),
        "fav_ids": fav_ids,
        "offer_options": offers,
        "seller_rating": round(seller_avg, 1) if seller_avg else None,
        "seller_reviews_count": seller_reviews.count(),
        "listing_reasons": ListingReport.REPORT_REASONS,
        "listing": listing,
        "is_favorite": is_favorite,
        "reviews": reviews,
        "review_avg": review_avg,
        "price_valid_until": price_valid_until,
    }
    return render(request, "core/listing_detail.html", context)


def listing_detail(request, listing_id):
    listing = get_object_or_404(Listing, id=listing_id)

    if listing.status in (Listing.STATUS_PAUSED, Listing.STATUS_EXPIRED):
        if listing.user != request.user and not request.user.is_staff:
            raise Http404("No se encontró el anuncio o no está disponible actualmente.")

    return redirect(listing.get_absolute_url(), permanent=True)

@login_required
def favorites_view(request):
    """Favoritos: disponibles, no disponibles (vendidos/pausados) y sugerencias."""
    from django.db.models import Count
    favs = request.user.favorite_listings.select_related(
        'user', 'user__profile', 'category', 'city'
    ).annotate(photo_n=Count('images', distinct=True) + 1)
    available = list(favs.filter(status=Listing.STATUS_ACTIVE).order_by('-created_at'))
    unavailable = list(favs.exclude(status=Listing.STATUS_ACTIVE).order_by('-updated_at'))

    categories = []
    for l in available:
        if l.category not in categories:
            categories.append(l.category)

    fav_ids = {l.id for l in available} | {l.id for l in unavailable}
    pool = Listing.objects.filter(status=Listing.STATUS_ACTIVE).exclude(image='').exclude(image__isnull=True) \
        .exclude(id__in=fav_ids).exclude(user=request.user) \
        .select_related('user', 'user__profile', 'category', 'city') \
        .annotate(photo_n=Count('images', distinct=True) + 1)
    suggestions = list(pool.filter(category__in=categories).order_by(*_feat('-created_at'))[:10]) if categories else []
    if len(suggestions) < 10:
        suggestions += list(pool.exclude(id__in=[s.id for s in suggestions]).order_by(*_feat('-created_at'))[:10 - len(suggestions)])

    from .models import PriceWatch
    watches = list(PriceWatch.objects.filter(user=request.user)
                   .select_related('listing', 'listing__category', 'listing__city', 'listing__user', 'listing__user__profile'))
    from .models import SavedSearch
    from . import alerts as _alerts
    saved_searches = list(SavedSearch.objects.filter(user=request.user))
    for a in saved_searches:
        a.explore_url = reverse('explore') + '?' + a.params
    return render(request, "core/favorites.html", {
        'watches': watches,
        'saved_searches': saved_searches,
        'max_alerts': _alerts.MAX_ALERTS_PER_USER,
        'listings': available,
        'unavailable': unavailable,
        'fav_categories': categories,
        'suggestions': suggestions,
        'fav_ids': fav_ids,
    })

@login_required
def toggle_favorite(request, listing_id):
    if request.method != 'POST':
        return JsonResponse({'error': 'Método no permitido'}, status=405)
    listing = get_object_or_404(Listing, id=listing_id)
    if listing.favorites.filter(id=request.user.id).exists():
        listing.favorites.remove(request.user)
        is_favorite = False
    else:
        listing.favorites.add(request.user)
        is_favorite = True
    return JsonResponse({'is_favorite': is_favorite})

def _conversation_list(user, keep_id=None):
    """
    Conversaciones del usuario para la bandeja y la barra lateral del chat:
    otro participante, último mensaje visible, no leídos y si es venta/compra.
    Las conversaciones sin ningún mensaje (p. ej. abiertas desde una historia
    sin llegar a escribir) no se muestran, salvo la que está abierta (keep_id).
    """
    from django.db.models import Count, Subquery, OuterRef

    unread_subquery = Message.objects.filter(
        conversation=OuterRef('pk'),
    ).exclude(sender=user).filter(is_read=False).order_by().values('conversation').annotate(c=Count('id')).values('c')

    conversations = list(user.conversations.all().order_by('-updated_at').prefetch_related(
        'participants__profile', 'listing'
    ).annotate(
        unread_count=Subquery(unread_subquery, output_field=models.IntegerField())
    ))
    for conv in conversations:
        conv.other_user = next((p for p in conv.participants.all() if p.id != user.id), None)
        conv.last_valid_message = conv.messages.exclude(is_deleted=True).exclude(deleted_for=user).last()
        conv.i_sell = bool(conv.listing and conv.listing.user_id == user.id)
    has_any = set(
        Message.objects.filter(conversation__in=[c.id for c in conversations]).exclude(deleted_for=user)
        .values_list("conversation_id", flat=True).distinct()
    )
    return [c for c in conversations if c.other_user and (c.id in has_any or c.id == keep_id)]


@login_required
def inbox_view(request):
    conversations = _conversation_list(request.user)
    
    return render(request, "core/inbox.html", {
        'conversations': conversations,
        'stories_data': _stories_payload(request.user),
        'story_music': _story_music_library(),
    })


def _story_music_library():
    """Biblioteca de música de historias (comando story_music). Lista vacía si no existe."""
    import json as _json
    path = os.path.join(settings.MEDIA_ROOT, "story_music", "library.json")
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return []
    cache = _story_music_library.__dict__
    if cache.get("mtime") != mtime:
        with open(path, encoding="utf-8") as f:
            cache["data"] = _json.load(f)
        cache["mtime"] = mtime
    return cache["data"]


def _stories_payload(viewer):
    """Historias de las últimas 24 h agrupadas por usuario (las del usuario primero)."""
    import json as _json
    from .templatetags.home_tags import display_name, ago

    since = timezone.now() - datetime.timedelta(hours=24)
    active = Story.objects.filter(created_at__gte=since).select_related("user", "user__profile").order_by("created_at")
    library = {t["url"]: t for t in _story_music_library()}
    groups = {}
    for s in active:
        g = groups.get(s.user_id)
        if not g:
            profile = getattr(s.user, "profile", None)
            g = groups[s.user_id] = {
                "user_id": s.user_id,
                "username": s.user.username,
                "name": display_name(s.user),
                "avatar": profile.avatar.url if profile and profile.has_avatar_file else "",
                "is_me": s.user_id == viewer.id,
                "profile_url": reverse("user_profile", args=[s.user.username]),
                "chat_url": reverse("start_direct_chat", args=[s.user.username]) + "?from=historia",
                "stories": [],
            }
        music = None
        try:
            meta = _json.loads(s.metadata or "{}")
        except ValueError:
            meta = {}
        track = library.get(s.audio_url)
        if track:  # solo se reproduce música de nuestra biblioteca
            music = {k: track.get(k, "") for k in ("title", "artist", "cover", "url", "license", "page")}
            music["start"] = float(s.audio_start or 0)
        g["stories"].append({
            "id": s.id,
            "img": s.image.url,
            "ago": ago(s.created_at),
            "expires_in_h": max(0, int((s.created_at + datetime.timedelta(hours=24) - timezone.now()).total_seconds() // 3600)),
            "music": music,
            "caption": (meta.get("caption") or "")[:200] if isinstance(meta, dict) else "",
        })
    out = list(groups.values())
    out.sort(key=lambda g: (not g["is_me"], -max(st["id"] for st in g["stories"])))
    return out

@login_required
def upload_story(request):
    """Publica una historia (imagen ya compuesta en el navegador + música opcional)."""
    image = request.FILES.get('image')
    if request.method != 'POST' or not image:
        return JsonResponse({'status': 'error', 'message': 'Invalid request'}, status=400)
    if image.size > 8 * 1024 * 1024 or not (image.content_type or '').startswith('image/'):
        return JsonResponse({'status': 'error', 'message': 'Imagen no válida'}, status=400)

    # Solo música de nuestra biblioteca (nunca URLs externas arbitrarias)
    audio_url = request.POST.get('audio_url', '').strip()
    track = next((t for t in _story_music_library() if t['url'] == audio_url), None)
    if not track:
        audio_url = ''
    try:
        audio_start = max(0.0, min(float(request.POST.get('audio_start', '0')), 600.0))
    except ValueError:
        audio_start = 0.0
    metadata = (request.POST.get('metadata', '') or '')[:4000]

    Story.objects.create(
        user=request.user,
        image=image,
        audio_url=audio_url,
        audio_start=audio_start if audio_url else 0,
        audio_name=(f"{track['title']} · {track['artist']}" if track else '')[:120],
        metadata=metadata,
    )
    return JsonResponse({'status': 'success'})


@login_required
def delete_story(request, story_id):
    story = get_object_or_404(Story, id=story_id, user=request.user)
    if request.method == "POST":
        story.delete()
        return JsonResponse({"status": "success"})
    return JsonResponse({"status": "error", "message": "Invalid request"}, status=400)

@login_required
def chat_view(request, conversation_id):
    conversation = get_object_or_404(Conversation, id=conversation_id)
    # Modo vista previa para staff desde el panel de administración:
    # permite ver el chat real sin marcar mensajes como leídos ni dejar rastro.
    admin_preview = request.GET.get('preview') == '1' and request.user.is_staff
    if not admin_preview and request.user not in conversation.participants.all():
        return redirect('home')
    
    if request.method == 'POST':
        text = request.POST.get('text', '').strip()
        images = request.FILES.getlist('image')
        audio = request.FILES.get('audio')
        # Robustez en la detección del modo efímero
        is_view_once_raw = request.POST.get('is_view_once', 'false').lower()
        is_view_once = is_view_once_raw in ['true', 'on', '1', 'yes']
        reply_to = None
        if request.POST.get('reply_to'):
            reply_to = conversation.messages.filter(id=request.POST.get('reply_to'), is_deleted=False).first()

        if text or images or audio:
            if images:
                for i, img in enumerate(images):
                    Message.objects.create(
                        conversation=conversation, 
                        sender=request.user, 
                        text=text if i == 0 else "", 
                        image=img,
                        is_view_once=is_view_once,
                        reply_to=reply_to if i == 0 else None,
                    )
            elif audio:
                Message.objects.create(
                    conversation=conversation, 
                    sender=request.user, 
                    audio=audio,
                    is_view_once=is_view_once,
                    reply_to=reply_to,
                )
            else:
                Message.objects.create(
                    conversation=conversation, 
                    sender=request.user, 
                    text=text,
                    reply_to=reply_to,
                )
            
            conversation.save()
            return redirect(reverse('chat_detail', args=[conversation_id]))
    
    # Lógica de agrupación de mensajes para el rediseño "Bonito"
    raw_messages = (
        conversation.messages.exclude(deleted_for=request.user).order_by('created_at')
        .select_related('reply_to', 'reply_to__sender').prefetch_related('reactions')
    )
    
    # Pre-filtrado: Eliminar mensajes efímeros ya vistos para no dejar rastro
    filtered_messages = []
    for msg in raw_messages:
        hide = False
        if msg.is_view_once:
            if msg.sender == request.user and msg.viewed_by_sender:
                hide = True
            elif msg.sender != request.user and msg.viewed_by_receiver:
                hide = True
        if not hide:
            msg.reaction_list = [] if msg.is_deleted else _reaction_summary(msg, request.user, list(msg.reactions.all()))
            msg.editable = msg.can_edit(request.user)
            msg.deletable_for_all = msg.can_delete_for_all(request.user)
            filtered_messages.append(msg)
            
    grouped_messages = []
    if filtered_messages:
        current_group = {
            'sender': filtered_messages[0].sender,
            'messages': [filtered_messages[0]],
            'is_media_group': bool(filtered_messages[0].image),
            'id': filtered_messages[0].id
        }
        
        for msg in filtered_messages[1:]:
            time_diff = (msg.created_at - current_group['messages'][-1].created_at).total_seconds()
            can_group = (
                msg.sender == current_group['sender'] and 
                msg.image and 
                current_group['is_media_group'] and 
                not msg.text and 
                not msg.audio and
                time_diff < 180
            )
            
            if can_group:
                current_group['messages'].append(msg)
            else:
                grouped_messages.append(current_group)
                current_group = {
                    'sender': msg.sender,
                    'messages': [msg],
                    'is_media_group': bool(msg.image),
                    'id': msg.id
                }
        grouped_messages.append(current_group)

    other_user = conversation.participants.exclude(id=request.user.id).first()

    # Marcar como leídos los mensajes entrantes al abrir el chat (estilo WhatsApp).
    # En vista previa de administrador NO se marca nada como leído.
    if not admin_preview:
        Message.objects.filter(
            conversation=conversation,
            sender=other_user,
            is_read=False,
        ).update(is_read=True)

    user_conversations = request.user.conversations.exclude(id=conversation_id).filter(messages__isnull=False).distinct().order_by('-updated_at')
    existing_chat_user_ids = {
        c.get_other_user(request.user).id
        for c in user_conversations
        if c.get_other_user(request.user)
    }
    my_followers = (
        request.user.profile.followers
        .exclude(id__in=existing_chat_user_ids)
        .exclude(id=request.user.id)
    ) if hasattr(request.user, 'profile') else User.objects.none()

    # Al abrir el chat, sus avisos (mensajes y ofertas) quedan leídos
    from .models import Notification as _N
    _N.objects.filter(user=request.user, related_conversation=conversation, is_read=False).update(is_read=True)
    return render(request, "core/chat.html", {
        'sidebar_conversations': [] if admin_preview else _conversation_list(request.user, keep_id=conversation.id),
        'stories_data': [] if admin_preview else _stories_payload(request.user),
        'story_music': [] if admin_preview else _story_music_library(),
        'conversation': conversation,
        'from_story': request.GET.get('from') == 'historia',
        'prefill': (request.GET.get('msg') or '').strip()[:300],
        'edit_minutes': Message.EDIT_WINDOW_MINUTES,
        'delete_hours': Message.DELETE_FOR_ALL_HOURS,
        'grouped_messages': grouped_messages,
        'other_user': other_user,
        'user_conversations': user_conversations,
        'my_followers': my_followers,
        'admin_preview': admin_preview,
        # En vista previa, el admin ve el chat desde la perspectiva del primer participante
        'viewer_id': conversation.participants.first().id if admin_preview else None,
    })

@login_required
def forward_message(request):
    """
    Reenvía uno o varios mensajes a una o más conversaciones de destino.
    """
    if request.method != 'POST':
        return JsonResponse({"error": "Método no permitido"}, status=405)

    msg_ids_raw = request.POST.get('message_ids', '')
    target_convs_raw = request.POST.get('target_conversation_ids', '')
    target_users_raw = request.POST.get('target_user_ids', '')

    try:
        message_ids = [int(x) for x in msg_ids_raw.split(',') if x.strip()]
        target_conv_ids = [int(x) for x in target_convs_raw.split(',') if x.strip()]
        target_user_ids = [int(x) for x in target_users_raw.split(',') if x.strip()]
    except ValueError:
        return JsonResponse({"error": "IDs inválidos"}, status=400)

    if not message_ids or (not target_conv_ids and not target_user_ids):
        return JsonResponse({"error": "Faltan parámetros requeridos"}, status=400)

    original_messages = Message.objects.filter(id__in=message_ids)
    if not original_messages:
        return JsonResponse({"error": "Mensajes no encontrados"}, status=404)

    for msg in original_messages:
        if request.user not in msg.conversation.participants.all():
            return JsonResponse({"error": "No autorizado"}, status=403)

    target_conversations = list(Conversation.objects.filter(id__in=target_conv_ids, participants=request.user))

    # Seguidores (u otros usuarios) sin conversación previa: se crea una nueva.
    for uid in target_user_ids:
        if uid == request.user.id:
            continue
        target_user = User.objects.filter(id=uid).first()
        if not target_user:
            continue
        conv = (
            Conversation.objects.filter(participants=request.user)
            .filter(participants=target_user)
            .first()
        )
        if not conv:
            conv = Conversation.objects.create()
            conv.participants.add(request.user, target_user)
        if conv not in target_conversations:
            target_conversations.append(conv)

    if not target_conversations:
        return JsonResponse({"error": "Conversaciones de destino no encontradas"}, status=404)

    forwarded_count = 0
    for conv in target_conversations:
        for orig in original_messages:
            Message.objects.create(
                conversation=conv,
                sender=request.user,
                text=orig.text,
                image=orig.image,
                audio=orig.audio,
                file=orig.file,
                is_view_once=False
            )
            forwarded_count += 1
        conv.save()

    return JsonResponse({"status": "success", "forwarded_count": forwarded_count})

@login_required
def chat_poll(request, conversation_id):
    """
    Polling estilo WhatsApp: devuelve los mensajes nuevos de la conversación
    (los del otro usuario creados después de 'last_id') y los marca como leídos.
    """
    from django.db.models import Q
    conversation = get_object_or_404(Conversation, id=conversation_id)
    if request.user not in conversation.participants.all():
        return JsonResponse({'error': 'No autorizado'}, status=403)

    last_id = request.GET.get('last_id')
    other_user = conversation.participants.exclude(id=request.user.id).first()

    visible = conversation.messages.exclude(deleted_for=request.user)
    qs = visible.order_by('id').select_related('reply_to', 'reply_to__sender').prefetch_related('reactions')
    if last_id:
        try:
            qs = qs.filter(id__gt=int(last_id))
        except (TypeError, ValueError):
            pass

    from .templatetags.home_tags import display_name
    messages = []
    for m in qs:
        reply = None
        if m.reply_to_id and m.reply_to:
            r = m.reply_to
            reply = {
                'id': r.id,
                'name': 'Vos' if r.sender_id == request.user.id else display_name(r.sender),
                'text': 'Mensaje eliminado' if r.is_deleted else (r.text or ('📷 Foto' if r.image else ('🎤 Nota de voz' if r.audio else ''))),
            }
        messages.append({
            'id': m.id,
            'sender': m.sender.username,
            'sender_id': m.sender_id,
            'text': m.text or "",
            'image': m.image.url if m.image else None,
            'audio': m.audio.url if m.audio else None,
            'is_view_once': m.is_view_once,
            'is_read': m.is_read,
            'time': timezone.localtime(m.created_at).strftime("%H:%M"),
            'created': int(m.created_at.timestamp()),
            'editable': m.can_edit(request.user),
            'deletable_for_all': m.can_delete_for_all(request.user),
            'edited': bool(m.edited_at),
            'reply': reply,
            'reactions': _reaction_summary(m, request.user, list(m.reactions.all())),
        })

    # Estado de los últimos mensajes: ediciones, borrados y reacciones del otro
    recent = list(visible.order_by('-id').prefetch_related('reactions')[:100])
    sync = [_message_state(m, request.user) for m in recent]
    hidden_ids = list(conversation.messages.filter(deleted_for=request.user).order_by('-id').values_list('id', flat=True)[:100])

    # Marcar como leídos los mensajes entrantes
    if other_user:
        Message.objects.filter(
            conversation=conversation,
            sender=other_user,
            is_read=False,
        ).update(is_read=True)

    # Estado de mis propios mensajes (para actualizar los ticks de leído)
    my_read_ids = list(Message.objects.filter(
        conversation=conversation,
        sender=request.user,
        is_read=True,
    ).values_list('id', flat=True))

    return JsonResponse({
        'messages': messages,
        'my_read_ids': my_read_ids,
        'sync': sync,
        'hidden_ids': hidden_ids,
    })


@login_required
def mark_image_viewed(request, message_id):
    """
    Marca un mensaje de 'ver una sola vez' como ya visto por el usuario actual.
    """
    if request.method != 'POST':
        return JsonResponse({"error": "Método no permitido"}, status=405)
    message = get_object_or_404(Message, id=message_id, is_view_once=True)
    if not message.conversation.participants.filter(id=request.user.id).exists():
        return JsonResponse({"error": "No autorizado"}, status=403)
    
    # Comparar IDs para evitar errores de objeto
    if request.user.id == message.sender_id:
        message.viewed_by_sender = True
    else:
        message.viewed_by_receiver = True
        
    message.save()

    # Autodestrucción total si ambos lo han visto
    if message.viewed_by_sender and message.viewed_by_receiver:
        # Borrado físico de archivos del disco
        if message.image:
            message.image.delete(save=False)
        if message.audio:
            message.audio.delete(save=False)
            
        message.delete()
        return JsonResponse({"status": "deleted"})
        
    return JsonResponse({"status": "success", "viewed_by_sender": message.viewed_by_sender, "viewed_by_receiver": message.viewed_by_receiver})


@login_required
def delete_message(request):
    """
    Elimina uno o varios mensajes a la vez (un bloque completo de fotos, por
    ejemplo), estilo WhatsApp, con dos modos (parámetro POST 'scope'):
    - 'me': solo desaparecen de la vista de quien lo pide (cualquier
      participante, mensajes propios o ajenos). No afecta a nadie más.
    - 'everyone' (por defecto): solo el remitente puede hacerlo. Se conserva el
      registro para no romper la conversación, pero se limpia el contenido y se
      marca como eliminado para mostrar "Mensaje eliminado" a todos.
    """
    if request.method != 'POST':
        return JsonResponse({"error": "Método no permitido"}, status=405)

    ids_raw = request.POST.get('message_ids', '')
    try:
        message_ids = [int(x) for x in ids_raw.split(',') if x.strip()]
    except ValueError:
        return JsonResponse({"error": "IDs inválidos"}, status=400)
    if not message_ids:
        return JsonResponse({"error": "Falta message_ids"}, status=400)

    messages = list(Message.objects.filter(id__in=message_ids))
    if not messages:
        return JsonResponse({"error": "No encontrado"}, status=404)

    for message in messages:
        if request.user not in message.conversation.participants.all():
            return JsonResponse({"error": "No autorizado"}, status=403)

    scope = request.POST.get('scope', 'everyone')

    if scope == 'me':
        for message in messages:
            message.deleted_for.add(request.user)
        return JsonResponse({"status": "deleted_for_me", "message_ids": message_ids})

    # Para todos: requiere ser el remitente y estar dentro del plazo (48 h)
    for message in messages:
        if message.sender_id != request.user.id:
            return JsonResponse({"error": "No autorizado"}, status=403)
        if not message.can_delete_for_all(request.user):
            return JsonResponse({"error": f"Solo podés eliminar para todos durante las primeras {Message.DELETE_FOR_ALL_HOURS} horas. Podés eliminarlo solo para vos."}, status=403)

    from .models import RetainedMessage
    for message in messages:
        # Copia interna (no visible para nadie de la comunidad) durante el plazo de
        # conservación legal; los archivos NO se borran del disco hasta ese momento.
        RetainedMessage.keep(message, "deleted")
        if True:
            # Para los participantes desaparece: queda la huella "Mensaje eliminado"
            message.is_deleted = True
            message.text = ''
            message.image = None
            message.audio = None
            message.file = None
            message.reply_to = None
            message.save(update_fields=['is_deleted', 'text', 'image', 'audio', 'file', 'reply_to'])
            message.reactions.all().delete()

    return JsonResponse({"status": "deleted", "message_ids": message_ids})


@login_required
def edit_message(request):
    """Edita un mensaje de texto propio durante los primeros 15 minutos."""
    if request.method != 'POST':
        return JsonResponse({"error": "Método no permitido"}, status=405)
    message = get_object_or_404(Message, id=request.POST.get('message_id') or 0)
    text = (request.POST.get('text') or '').strip()
    if not message.conversation.participants.filter(id=request.user.id).exists():
        return JsonResponse({"error": "No autorizado"}, status=403)
    if not text:
        return JsonResponse({"error": "El mensaje no puede quedar vacío."}, status=400)
    if not message.can_edit(request.user):
        return JsonResponse({"error": f"Solo podés editar tus mensajes de texto durante {Message.EDIT_WINDOW_MINUTES} minutos."}, status=403)
    if message.text != text[:4000]:
        from .models import RetainedMessage
        RetainedMessage.keep(message, "edited")
    message.text = text[:4000]
    message.edited_at = timezone.now()
    message.save(update_fields=['text', 'edited_at'])
    return JsonResponse({"status": "edited", "id": message.id, "text": message.text})


REACTION_EMOJIS = {"❤️", "😂", "😮", "😢", "🙏", "👍", "🔥", "🤝"}


@login_required
def react_message(request):
    """Pone, cambia o quita (emoji vacío o el mismo) la reacción del usuario."""
    if request.method != 'POST':
        return JsonResponse({"error": "Método no permitido"}, status=405)
    message = get_object_or_404(Message, id=request.POST.get('message_id') or 0)
    if not message.conversation.participants.filter(id=request.user.id).exists():
        return JsonResponse({"error": "No autorizado"}, status=403)
    emoji = request.POST.get('emoji', '')
    if message.is_deleted or (emoji and emoji not in REACTION_EMOJIS):
        return JsonResponse({"error": "Reacción no válida"}, status=400)
    current = MessageReaction.objects.filter(message=message, user=request.user).first()
    if not emoji or (current and current.emoji == emoji):
        if current:
            current.delete()
    elif current:
        current.emoji = emoji
        current.save(update_fields=['emoji'])
    else:
        MessageReaction.objects.create(message=message, user=request.user, emoji=emoji)
    return JsonResponse({"status": "ok", "id": message.id, "reactions": _reaction_summary(message, request.user)})


def _reaction_summary(message, user, reactions=None):
    """[[emoji, cantidad, ¿mía?], ...] ordenado por cantidad."""
    rows = reactions if reactions is not None else list(message.reactions.all())
    counts = {}
    for r in rows:
        c = counts.setdefault(r.emoji, [r.emoji, 0, False])
        c[1] += 1
        c[2] = c[2] or r.user_id == user.id
    return sorted(counts.values(), key=lambda x: -x[1])


def _message_state(m, user):
    """Estado sincronizable de un mensaje para el refresco del chat."""
    return {
        'id': m.id,
        'deleted': m.is_deleted,
        'edited': bool(m.edited_at),
        'text': '' if m.is_deleted else (m.text or ''),
        'is_read': m.is_read,
        'reactions': _reaction_summary(m, user, list(m.reactions.all())),
    }


@login_required
def start_conversation(request, listing_id):
    listing = get_object_or_404(Listing, id=listing_id)
    
    # Si el usuario es el dueño, le avisamos con un mensaje
    if listing.user == request.user:
        messages.info(request, "Este es tu propio anuncio. No puedes enviarte mensajes a ti mismo.")
        return redirect(listing.get_absolute_url())
    
    # Intentar obtener una conversación existente entre estos dos usuarios para este anuncio
    conversation = Conversation.objects.filter(listing=listing).filter(participants=request.user).filter(participants=listing.user).first()
    
    if not conversation:
        # Crear nueva conversación si no existe
        conversation = Conversation.objects.create(listing=listing)
        conversation.participants.add(request.user, listing.user)
    
    # Redirigir al detalle del chat (chat_view), con mensaje sugerido si viene del anuncio
    from urllib.parse import urlencode
    msg = (request.GET.get('msg') or '').strip()[:300]
    url = reverse('chat_detail', kwargs={'conversation_id': conversation.id})
    return redirect(url + ('?' + urlencode({'msg': msg}) if msg else ''))

@login_required
def start_direct_user_chat(request, username):
    target_user = get_object_or_404(User, username=username)
    if target_user == request.user:
        messages.info(request, "No puedes enviarte mensajes a ti mismo.")
        return redirect('user_profile', username=username)
    
    conversation = Conversation.objects.filter(participants=request.user).filter(participants=target_user).first()
    if not conversation:
        conversation = Conversation.objects.create()
        conversation.participants.add(request.user, target_user)
    else:
        conversation.save()
    
    url = reverse('chat_detail', args=[conversation.id])
    from urllib.parse import urlencode
    params = {}
    if request.GET.get('from') == 'historia':
        params['from'] = 'historia'
    msg = (request.GET.get('msg') or '').strip()[:300]
    if msg:
        params['msg'] = msg
    return redirect(url + ('?' + urlencode(params) if params else ''))

@login_required
def delete_conversation(request, conversation_id):
    """
    Elimina el chat SOLO para quien lo pide (como WhatsApp): todos sus mensajes
    quedan ocultos para él y la conversación desaparece de su lista. La otra
    persona conserva todo; si vuelve a escribir, el chat reaparece con lo nuevo.
    """
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido'}, status=405)
    conversation = get_object_or_404(Conversation, id=conversation_id)
    if not conversation.participants.filter(id=request.user.id).exists():
        return JsonResponse({'status': 'error', 'message': 'No autorizado'}, status=403)
    Through = Message.deleted_for.through
    already = set(Through.objects.filter(user_id=request.user.id, message__conversation=conversation).values_list('message_id', flat=True))
    Through.objects.bulk_create([
        Through(message_id=mid, user_id=request.user.id)
        for mid in conversation.messages.values_list('id', flat=True) if mid not in already
    ])
    return JsonResponse({'status': 'success'})

def user_profile(request, username):
    """Perfil público: datos, estadísticas reales, anuncios y opiniones."""
    from django.db.models import Count
    profile_user = get_object_or_404(User, username=username, is_active=True)
    profile, _ = Profile.objects.get_or_create(user=profile_user)
    listings = list(
        Listing.objects.select_related('user', 'user__profile', 'category', 'city')
        .filter(user=profile_user, status=Listing.STATUS_ACTIVE)
        .annotate(photo_n=Count('images', distinct=True) + 1)
        .order_by(*_feat('-created_at'))
    )
    has_public_signal = bool(
        listings
        or profile.is_verified
        or (profile.bio and profile.bio.strip())
        or (profile.avatar and profile.avatar.name)
    )
    categories = []
    for l in listings:
        if l.category not in categories:
            categories.append(l.category)

    reviews_qs = ProfileReview.objects.filter(profile_user=profile_user).select_related('reviewer', 'reviewer__profile')
    reviews = list(reviews_qs.order_by('-created_at')[:30])
    reviews_count = reviews_qs.count()
    avg_rating = reviews_qs.aggregate(models.Avg('rating'))['rating__avg'] or 0
    dist = {i: 0 for i in range(1, 6)}
    for r in reviews_qs.values_list('rating', flat=True):
        if r in dist:
            dist[r] += 1
    rating_bars = [(i, dist[i], round(dist[i] * 100 / reviews_count) if reviews_count else 0) for i in range(5, 0, -1)]

    is_owner = request.user.is_authenticated and request.user.id == profile_user.id
    my_review = None
    is_following = False
    fav_ids = set()
    if request.user.is_authenticated and not is_owner:
        my_review = reviews_qs.filter(reviewer=request.user).first()
        is_following = profile.followers.filter(id=request.user.id).exists()
    if request.user.is_authenticated:
        fav_ids = set(request.user.favorite_listings.values_list('id', flat=True))

    context = {
        'profile_user': profile_user,
        'profile': profile,
        'listings': listings,
        'listing_categories': categories,
        'sold_count': Listing.objects.filter(user=profile_user, status=Listing.STATUS_SOLD).count(),
        'followers_count': profile.followers.count(),
        'reviews': reviews,
        'reviews_count': reviews_count,
        'avg_rating': round(avg_rating, 1),
        'rating_bars': rating_bars,
        'can_review': bool(request.user.is_authenticated and request.user != profile_user
                           and __import__('applications.core.models', fromlist=['review_conversation']).review_conversation(request.user, profile_user)),
        'user_rating': my_review.rating if my_review else 0,
        'my_review': my_review,
        'is_owner': is_owner,
        'is_following': is_following,
        'fav_ids': fav_ids,
        'profile_reasons': ProfileReport.REPORT_REASONS,
        'seo_noindex': not has_public_signal,
    }
    return render(request, "core/user_profile.html", context)

@login_required
def edit_profile(request):
    profile, created = Profile.objects.get_or_create(user=request.user)
    profile.maybe_expire_pro()
    system_payments_enabled = SystemPaymentSetting.get_solo().enabled

    # Vuelta desde PayPal tras aprobar (o cancelar) la suscripción al plan PRO.
    paypal_subscription_id = request.GET.get('subscription_id')
    if request.method == 'GET' and paypal_subscription_id:
        try:
            subscription = paypal.get_subscription(subscription_id=paypal_subscription_id)
        except paypal.PayPalError as exc:
            messages.error(request, str(exc))
            return redirect('edit_profile')

        if subscription.get('status') != 'ACTIVE':
            messages.error(request, "La suscripción de PayPal no está activa.")
            return redirect('edit_profile')

        if subscription.get('custom_id') != str(request.user.id):
            messages.error(request, "La suscripción de PayPal no corresponde a este usuario.")
            return redirect('edit_profile')

        if subscription.get('plan_id') != settings.PAYPAL_PLAN_ID:
            messages.error(request, "El plan de la suscripción no coincide con el de Igualo PRO.")
            return redirect('edit_profile')

        next_billing_time = subscription.get('billing_info', {}).get('next_billing_time')
        profile.is_pro = True
        profile.paypal_subscription_id = paypal_subscription_id
        profile.pro_activated_at = timezone.now()
        profile.pro_current_period_end = parse_datetime(next_billing_time) if next_billing_time else None
        profile.pro_cancel_at_period_end = False
        profile.save(update_fields=[
            'is_pro', 'paypal_subscription_id', 'pro_activated_at',
            'pro_current_period_end', 'pro_cancel_at_period_end',
        ])
        messages.success(request, "¡Bienvenido a PRO! Has desbloqueado todas las funciones premium de Igualo.")
        return redirect('edit_profile')

    # Vuelta desde Stripe Checkout tras aprobar (o cancelar) el pago del plan PRO.
    stripe_session_id = request.GET.get('session_id')
    if request.method == 'GET' and stripe_session_id:
        try:
            session = stripe_client.retrieve_checkout_session(session_id=stripe_session_id)
        except stripe_client.StripeError as exc:
            messages.error(request, str(exc))
            return redirect('edit_profile')

        if session.get('payment_status') != 'paid':
            messages.error(request, "El pago con Stripe no se completó.")
            return redirect('edit_profile')

        if session.get('client_reference_id') != str(request.user.id):
            messages.error(request, "La sesión de Stripe no corresponde a este usuario.")
            return redirect('edit_profile')

        expected_cents = int(round(float(settings.PAYPAL_PRO_PRICE) * 100))
        if (
            session.get('amount_total') != expected_cents
            or str(session.get('currency', '')).upper() != settings.PAYPAL_PRO_CURRENCY
        ):
            messages.error(request, "El monto pagado no coincide con el del plan PRO.")
            return redirect('edit_profile')

        subscription_id = session.get('subscription')
        try:
            subscription = stripe_client.retrieve_subscription(subscription_id=subscription_id)
            period_end = stripe_client.get_current_period_end(subscription)
        except stripe_client.StripeError as exc:
            messages.error(request, str(exc))
            return redirect('edit_profile')

        profile.is_pro = True
        profile.stripe_customer_id = session.get('customer')
        profile.stripe_subscription_id = subscription_id
        profile.pro_activated_at = timezone.now()
        profile.pro_current_period_end = datetime.datetime.fromtimestamp(period_end, tz=datetime.timezone.utc)
        profile.pro_cancel_at_period_end = False
        profile.save(update_fields=[
            'is_pro', 'stripe_customer_id', 'stripe_subscription_id',
            'pro_activated_at', 'pro_current_period_end', 'pro_cancel_at_period_end',
        ])
        messages.success(request, "¡Bienvenido a PRO! Has desbloqueado todas las funciones premium de Igualo.")
        return redirect('edit_profile')

    if request.method == 'POST':
        if request.POST.get('stripe_pay') == '1' and system_payments_enabled and not settings.STRIPE_SECRET_KEY:
            messages.error(request, "El pago con tarjeta todavía no está disponible. Probá más tarde 🙏")
            return redirect(reverse('edit_profile') + '#plan')
        if request.POST.get('paypal_pay') == '1' and system_payments_enabled and not (settings.PAYPAL_CLIENT_ID and settings.PAYPAL_SECRET):
            messages.error(request, "El pago con PayPal todavía no está disponible. Probá más tarde 🙏")
            return redirect(reverse('edit_profile') + '#plan')
        if request.POST.get('stripe_pay') == '1' and system_payments_enabled:
            base_url = request.build_absolute_uri(reverse('edit_profile'))
            success_url = base_url + '?session_id={CHECKOUT_SESSION_ID}'
            try:
                session = stripe_client.create_subscription_checkout_session(
                    user_id=request.user.id, success_url=success_url, cancel_url=base_url
                )
            except stripe_client.StripeError as exc:
                messages.error(request, str(exc))
                return redirect('edit_profile')
            if not session.get('url'):
                messages.error(request, "No se pudo iniciar el pago con Stripe.")
                return redirect('edit_profile')
            return redirect(session['url'])

        if request.POST.get('paypal_pay') == '1' and system_payments_enabled:
            return_url = request.build_absolute_uri(reverse('edit_profile'))
            try:
                subscription = paypal.create_subscription(user_id=request.user.id, return_url=return_url, cancel_url=return_url)
            except paypal.PayPalError as exc:
                messages.error(request, str(exc))
                return redirect('edit_profile')
            approve_url = next((link['href'] for link in subscription.get('links', []) if link.get('rel') == 'approve'), None)
            if not approve_url:
                messages.error(request, "No se pudo iniciar la suscripción con PayPal.")
                return redirect('edit_profile')
            return redirect(approve_url)

        if request.POST.get('toggle_plan') == '1' and system_payments_enabled:
            if not profile.is_pro:
                # Pasar a PRO requiere un pago verificado con PayPal o Stripe (ver arriba).
                messages.error(request, "Para activar el plan PRO completa el pago con PayPal o tarjeta.")
                return redirect('edit_profile')

            if profile.stripe_subscription_id:
                try:
                    if profile.refund_eligible():
                        stripe_client.cancel_immediately(subscription_id=profile.stripe_subscription_id)
                        stripe_client.refund_latest_invoice(subscription_id=profile.stripe_subscription_id)
                        profile.is_pro = False
                        profile.stripe_subscription_id = None
                        profile.pro_cancel_at_period_end = False
                        messages.success(request, "Se canceló tu suscripción y se reembolsó el cargo actual.")
                    else:
                        stripe_client.cancel_at_period_end(subscription_id=profile.stripe_subscription_id)
                        profile.pro_cancel_at_period_end = True
                        messages.success(request, "No se renovará tu suscripción. Seguirás disfrutando de PRO hasta el final del período ya pagado.")
                except stripe_client.StripeError as exc:
                    messages.error(request, str(exc))
                    return redirect('edit_profile')
                profile.save(update_fields=['is_pro', 'stripe_subscription_id', 'pro_cancel_at_period_end'])
            elif profile.paypal_subscription_id:
                try:
                    if profile.refund_eligible() and profile.pro_activated_at:
                        start_time = profile.pro_activated_at.strftime('%Y-%m-%dT%H:%M:%SZ')
                        end_time = timezone.now().strftime('%Y-%m-%dT%H:%M:%SZ')
                        paypal.cancel_subscription(subscription_id=profile.paypal_subscription_id)
                        paypal.refund_latest_subscription_payment(
                            subscription_id=profile.paypal_subscription_id, start_time=start_time, end_time=end_time
                        )
                        profile.is_pro = False
                        profile.paypal_subscription_id = None
                        profile.pro_cancel_at_period_end = False
                        messages.success(request, "Se canceló tu suscripción y se reembolsó el cargo actual.")
                    else:
                        paypal.cancel_subscription(subscription_id=profile.paypal_subscription_id)
                        profile.pro_cancel_at_period_end = True
                        messages.success(request, "No se renovará tu suscripción. Seguirás disfrutando de PRO hasta el final del período ya pagado.")
                except paypal.PayPalError as exc:
                    messages.error(request, str(exc))
                    return redirect('edit_profile')
                profile.save(update_fields=['is_pro', 'paypal_subscription_id', 'pro_cancel_at_period_end'])
            else:
                profile.is_pro = False
                profile.save(update_fields=['is_pro'])
                messages.success(request, "Has vuelto al plan básico y gratuito.")
            return redirect('edit_profile')

        avatar = request.FILES.get('avatar')
        cover_image = request.FILES.get('cover_image')
        for label, f in (("La foto de perfil", avatar), ("La portada", cover_image)):
            error = _profile_image_error(f, label)
            if error:
                messages.error(request, error)
                return redirect(reverse('edit_profile') + '#perfil')

        if request.POST.get('remove_avatar') == 'true':
            profile.avatar = None
        elif avatar:
            profile.avatar = avatar

        if request.POST.get('remove_cover') == 'true':
            profile.cover_image = None
        elif cover_image:
            profile.cover_image = cover_image

        # Nombre visible (lo que se muestra en perfil, chats y anuncios)
        if 'first_name' in request.POST:
            user = request.user
            user.first_name = (request.POST.get('first_name') or '').strip()[:150]
            user.last_name = (request.POST.get('last_name') or '').strip()[:150]
            user.save(update_fields=['first_name', 'last_name'])

        if 'location' in request.POST:
            profile.location = (request.POST.get('location') or '').strip()[:100]
        if 'phone' in request.POST:
            profile.phone = re.sub(r'[^\d+ ]', '', request.POST.get('phone') or '').strip()[:20]
        if 'bio' in request.POST:
            profile.bio = (request.POST.get('bio') or '').strip()[:500]

        latitude = request.POST.get('latitude')
        longitude = request.POST.get('longitude')
        if latitude and longitude:
            try:
                lat = float(latitude.replace(',', '.'))
                lng = float(longitude.replace(',', '.'))
                if -90 <= lat <= 90 and -180 <= lng <= 180:
                    profile.latitude, profile.longitude = round(lat, 6), round(lng, 6)
            except ValueError:
                pass

        profile.save()
        messages.success(request, "Cambios guardados ✅")
        return redirect(reverse('edit_profile') + '#' + (request.POST.get('section') or 'perfil'))

    checks = [
        ("Foto de perfil", profile.has_avatar_file),
        ("Nombre y apellido", bool(request.user.first_name.strip())),
        ("Descripción", bool((profile.bio or '').strip())),
        ("Ubicación", bool(profile.latitude) or (profile.location or 'Nicaragua') != 'Nicaragua'),
        ("Portada", profile.has_cover_file),
        ("Identidad verificada", profile.is_verified),
    ]
    return render(request, "core/edit_profile.html", {
        'profile': profile,
        'system_payments_enabled': system_payments_enabled,
        'pay_providers': __import__('applications.core.credits', fromlist=['providers']).providers(),
        'delete_info': {
            'listings': Listing.objects.filter(user=request.user).count(),
            'has_password': request.user.has_usable_password(),
            'is_pro': bool(getattr(getattr(request.user, 'profile', None), 'is_pro', False)),
            'open': request.GET.get('eliminar') == '1',
        },
        'checks': checks,
        'completeness': round(100 * sum(1 for _, ok in checks if ok) / len(checks)),
        'missing': [name for name, ok in checks if not ok],
    })


PROFILE_IMAGE_MAX_MB = 8


def _profile_image_error(f, label):
    """Valida una imagen subida (tamaño y que realmente sea una imagen)."""
    if not f:
        return None
    if f.size > PROFILE_IMAGE_MAX_MB * 1024 * 1024:
        return f"{label} pesa más de {PROFILE_IMAGE_MAX_MB} MB. Probá con una más liviana."
    try:
        from PIL import Image
        Image.open(f).verify()
        f.seek(0)
    except Exception:
        return f"{label} no es una imagen válida (usá JPG, PNG o WebP)."
    return None

REPORT_DAILY_LIMIT = 20


@login_required
def report_content(request):
    """
    Reportar un anuncio (kind=listing, target=<id>) o un perfil
    (kind=profile, target=<username>). Un reporte pendiente por persona y
    objetivo; límite diario contra abusos. No se puede reportar lo propio.
    """
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido'}, status=405)
    kind = request.POST.get('kind')
    target = (request.POST.get('target') or '').strip()
    reason = request.POST.get('reason', '')
    description = (request.POST.get('description') or '').strip()[:1000]

    since = timezone.now() - datetime.timedelta(hours=24)
    recent = (ListingReport.objects.filter(user=request.user, created_at__gte=since).count()
              + ProfileReport.objects.filter(reporter=request.user, created_at__gte=since).count())
    if recent >= REPORT_DAILY_LIMIT:
        return JsonResponse({'status': 'error', 'message': 'Hiciste muchos reportes hoy. Intentá de nuevo mañana.'}, status=429)

    if kind == 'listing':
        valid = dict(ListingReport.REPORT_REASONS)
        listing = Listing.objects.filter(id=target if target.isdigit() else 0).first()
        if not listing:
            return JsonResponse({'status': 'error', 'message': 'Anuncio no encontrado.'}, status=404)
        if listing.user_id == request.user.id:
            return JsonResponse({'status': 'error', 'message': 'No podés reportar tu propio anuncio.'}, status=400)
    elif kind == 'profile':
        valid = dict(ProfileReport.REPORT_REASONS)
        target_user = User.objects.filter(username=target).first()
        if not target_user:
            return JsonResponse({'status': 'error', 'message': 'Perfil no encontrado.'}, status=404)
        if target_user.id == request.user.id:
            return JsonResponse({'status': 'error', 'message': 'No podés reportarte a vos mismo.'}, status=400)
    else:
        return JsonResponse({'status': 'error', 'message': 'Tipo de reporte no válido.'}, status=400)

    if reason not in valid:
        return JsonResponse({'status': 'error', 'message': 'Elegí un motivo.'}, status=400)
    if reason == 'other' and len(description) < 10:
        return JsonResponse({'status': 'error', 'message': 'Contanos brevemente qué pasó (mínimo 10 caracteres).'}, status=400)

    if kind == 'listing':
        existing = ListingReport.objects.filter(listing=listing, user=request.user, status='pending').first()
        if existing:
            existing.reason, existing.description = reason, description or existing.description
            existing.save(update_fields=['reason', 'description'])
        else:
            ListingReport.objects.create(listing=listing, user=request.user, reason=reason, description=description)
    else:
        existing = ProfileReport.objects.filter(reported_user=target_user, reporter=request.user, status='pending').first()
        if existing:
            existing.reason, existing.description = reason, description or existing.description
            existing.save(update_fields=['reason', 'description'])
        else:
            ProfileReport.objects.create(reported_user=target_user, reporter=request.user, reason=reason, description=description)
    return JsonResponse({'status': 'ok', 'updated': bool(existing)})


@login_required
def toggle_follow(request, username):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido'}, status=405)
    target_user = get_object_or_404(User, username=username)
    profile = target_user.profile
    if request.user == target_user:
        return JsonResponse({'status': 'error', 'message': 'No puedes seguirte a ti mismo'}, status=400)
    if profile.followers.filter(id=request.user.id).exists():
        profile.followers.remove(request.user)
        following = False
    else:
        profile.followers.add(request.user)
        following = True
    return JsonResponse({'status': 'success', 'following': following, 'followers_count': profile.followers.count()})

@login_required
def add_review(request, listing_id):
    if request.method == 'POST':
        listing = get_object_or_404(Listing, id=listing_id)
        Review.objects.create(listing=listing, user=request.user, text=request.POST.get('text'), rating=request.POST.get('rating', 5))
        return redirect(listing.get_absolute_url())
    return redirect('home')

@login_required
def make_offer(request, listing_id):
    listing = get_object_or_404(Listing, id=listing_id)
    if listing.user_id == request.user.id:
        messages.info(request, "Este es tu propio anuncio: no podés hacerte una oferta a vos mismo.")
        return redirect(listing.get_absolute_url())
    if request.method == 'POST':
        amount = request.POST.get('amount')
        message_text = request.POST.get('message', '')
        full_message = f"📢 HE HECHO UNA OFERTA: C$ {amount}\n\nNota: {message_text}"
        
        conversation = Conversation.objects.filter(listing=listing, participants=request.user).filter(participants=listing.user).first()
        if not conversation:
            conversation = Conversation.objects.create(listing=listing)
            conversation.participants.add(request.user, listing.user)
        
        Message.objects.create(conversation=conversation, sender=request.user, text=full_message)
        conversation.save() # Actualiza updated_at
        return redirect('inbox')
    return redirect(listing.get_absolute_url())

def signup(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('home')
    else:
        form = UserCreationForm()
    return render(request, 'registration/signup.html', {'form': form})

@login_required
def rate_profile(request, username):
    if request.method == 'POST':
        profile_user = get_object_or_404(User, username=username)
        try:
            rating = int(request.POST.get('rating', 0))
        except (TypeError, ValueError):
            rating = 0
        comment = (request.POST.get('comment', '') or '').strip()[:600]
        
        if profile_user == request.user:
            return JsonResponse({'status': 'error', 'message': 'No puedes calificarte a ti mismo'}, status=400)
        if not 1 <= rating <= 5:
            return JsonResponse({'status': 'error', 'message': 'Elegí de 1 a 5 estrellas.'}, status=400)
        from .models import review_conversation
        conv = review_conversation(request.user, profile_user)
        if not conv:
            return JsonResponse({'status': 'error', 'message': 'Podés opinar después de chatear con esta persona (que los dos se hayan escrito).'}, status=403)

        review, created = ProfileReview.objects.update_or_create(
            profile_user=profile_user,
            reviewer=request.user,
            defaults={'rating': rating, 'comment': comment, 'conversation': conv}
        )
        if created:
            from .models import Notification
            Notification.objects.create(
                user=profile_user, notification_type='review', title='Nueva opinión',
                body=f'{request.user.get_full_name() or request.user.username} te calificó con {rating}★',
                url=reverse('user_profile', args=[profile_user.username]) + '#opiniones')
        
        # Calcular nuevo promedio
        reviews = ProfileReview.objects.filter(profile_user=profile_user)
        avg = reviews.aggregate(models.Avg('rating'))['rating__avg'] or 5
        
        return JsonResponse({
            'status': 'success',
            'average_rating': round(avg, 1),
            'reviews_count': reviews.count()
        })
    return JsonResponse({'status': 'error'}, status=400)

@login_required
def verify_profile(request):
    """Recibe la selfie de verificación (data URL JPEG/PNG) y la deja pendiente de revisión."""
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Método no permitido'}, status=405)
    import base64, binascii
    from django.core.files.base import ContentFile
    match = re.match(r'^data:image/(jpeg|png|webp);base64,(.+)$', request.POST.get('image') or '', re.S)
    if not match:
        return JsonResponse({'status': 'error', 'message': 'No recibimos una foto válida.'}, status=400)
    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except (binascii.Error, ValueError):
        return JsonResponse({'status': 'error', 'message': 'La foto llegó dañada. Probá de nuevo.'}, status=400)
    if len(raw) > 6 * 1024 * 1024:
        return JsonResponse({'status': 'error', 'message': 'La foto es demasiado grande.'}, status=400)
    try:
        from PIL import Image
        import io
        Image.open(io.BytesIO(raw)).verify()
    except Exception:
        return JsonResponse({'status': 'error', 'message': 'No recibimos una foto válida.'}, status=400)
    ext = 'jpg' if match.group(1) == 'jpeg' else match.group(1)
    profile, _ = Profile.objects.get_or_create(user=request.user)
    profile.verification_photo = ContentFile(raw, name=f"verify_{request.user.id}.{ext}")
    profile.save()
    return JsonResponse({'status': 'success', 'message': 'Recibimos tu foto. La revisamos en menos de 24 h.'})

from django.contrib import messages

def report_bug(request):
    if request.method == "POST":
        description = request.POST.get("description")
        screenshot = request.FILES.get("screenshot")
        captcha_answer = request.POST.get("captcha_answer", "").strip()
        correct_answer = request.session.pop("math_captcha_answer", "")

        if not captcha_answer or captcha_answer != correct_answer:
            messages.error(request, "La respuesta del captcha es incorrecta. Intentá de nuevo.")
            return redirect(request.META.get('HTTP_REFERER', 'home'))

        if description:
            # Tipo elegido en el formulario, guardado como prefijo para el admin
            kind = {"sugerencia": "Sugerencia", "fallo": "Fallo", "otro": "Otro"}.get(request.POST.get("kind", ""))
            if kind:
                description = f"[{kind}] {description}"
            BugReport.objects.create(
                user=request.user if request.user.is_authenticated else None,
                description=description,
                screenshot=screenshot
            )
            messages.success(request, "¡Gracias! Hemos recibido tu reporte. El equipo técnico lo revisará lo antes posible para seguir mejorando Igualo.")
            return redirect(request.META.get('HTTP_REFERER', 'home'))
            
    return redirect('home')

def terms_view(request):
    return render(request, 'core/legal/terms.html')

def privacy_view(request):
    return render(request, 'core/legal/privacy.html')

def cookies_view(request):
    return render(request, 'core/legal/cookies.html')

def legal_notice_view(request):
    return render(request, 'core/legal/legal_notice.html')

def data_deletion_view(request):
    return render(request, 'core/legal/data_deletion.html')

def support_view(request):
    return render(request, 'core/support/support.html')

def help_center_view(request):
    return render(request, 'core/support/help_center.html')

def safety_rules_view(request):
    return render(request, 'core/support/safety_rules.html')

def selling_tips_view(request):
    return render(request, 'core/support/selling_tips.html')

@csrf_exempt
def save_marketing_consent(request):
    if request.method == 'POST':
        import json
        data = json.loads(request.body)
        
        email = data.get('email')
        allows_notifications = data.get('allows_notifications', False)
        allows_marketing = data.get('allows_marketing', False)
        
        # Si el usuario está logueado, priorizamos su cuenta
        if request.user.is_authenticated:
            MarketingConsent.objects.update_or_create(
                user=request.user,
                defaults={
                    'email': request.user.email,
                    'allows_notifications': allows_notifications,
                    'allows_marketing': allows_marketing
                }
            )
        elif email:
            MarketingConsent.objects.update_or_create(
                email=email,
                defaults={
                    'allows_notifications': allows_notifications,
                    'allows_marketing': allows_marketing
                }
            )
            
        return JsonResponse({'status': 'success'})
    return JsonResponse({'status': 'error'}, status=400)

@login_required
def my_listings(request):
    """Panel del vendedor: sus anuncios por estado, con métricas y acciones rápidas."""
    listings = list(
        Listing.objects.filter(user=request.user)
        .select_related('category', 'city')
        .annotate(
            fav_n=Count('favorites', distinct=True),
            # solo chats donde alguien escribió de verdad (los abiertos y vacíos no cuentan)
            chat_n=Count('conversations', filter=Q(conversations__messages__isnull=False), distinct=True),
            extra_n=Count('images', distinct=True),
        )
        .order_by('-created_at')
    )
    counts = {k: 0 for k, _ in Listing.STATUS_CHOICES}
    counts['reserved'] = 0
    for l in listings:
        counts[l.status] = counts.get(l.status, 0) + 1
        if l.is_reserved and l.status == Listing.STATUS_ACTIVE:
            counts['reserved'] += 1
        l.photo_n = l.extra_n + (1 if l.image else 0)
        l.tips = _listing_quality_tips(l)
        l.quality = max(0, 100 - 20 * len(l.tips))
    active = [l for l in listings if l.status == Listing.STATUS_ACTIVE]

    # Impulsos: qué tiene cada anuncio y cuánto le queda
    from . import credits as _credits
    now = timezone.now()
    payments_on = SystemPaymentSetting.get_solo().enabled
    is_pro = bool(getattr(getattr(request.user, 'profile', None), 'is_pro', False))
    running = {}
    from .models import ListingBoost
    for b in ListingBoost.objects.filter(listing__user=request.user, ends_at__gt=now).order_by('starts_at'):
        running.setdefault(b.listing_id, []).append(b)
    boosted_n = 0
    for l in listings:
        l.boost = None
        if not payments_on or l.status != Listing.STATUS_ACTIVE:
            continue
        if l.featured_until and l.featured_until > now:
            chain = running.get(l.id, [])
            start = min((b.starts_at for b in chain), default=now)
            total = max((l.featured_until - start).total_seconds(), 1)
            left = (l.featured_until - now).total_seconds()
            names = ['Destacado']
            extras = {'bump': '⬆️ Subido', 'urgent3': '🔥 Urge', 'home1': '🚀 Portada'}
            for b in chain:
                t = extras.get(b.option)
                if t and t not in names:
                    names.append(t)
            from .stats import views_since
            l.boost = {
                'views': views_since(l, start),
                'names': names or ['Destacado'],
                'left': _time_left(l.featured_until - now),
                'until': l.featured_until,
                'pct': max(3, min(100, round(100 * left / total))),
                'urgent': bool(l.urgent_until and l.urgent_until > now),
                'home': bool(l.home_until and l.home_until > now),
                'pro': False,
            }
        elif is_pro:
            l.boost = {'names': ['PRO'], 'left': '', 'pct': 100, 'pro': True, 'urgent': False, 'home': False}
        if l.boost:
            boosted_n += 1

    unread = (
        Message.objects.filter(conversation__listing__user=request.user, is_read=False, is_deleted=False)
        .exclude(sender=request.user).count()
    )
    return render(request, "core/my_listings.html", {
        'boost_options': _credits.BOOSTS,
        'boost_now': now,
        'boosted_n': boosted_n,
        'listings': listings,
        'counts': counts,
        'total': len(listings),
        'fav_total': sum(l.fav_n for l in active),
        'views_total': sum(l.views_count for l in listings),
        'chat_total': sum(l.chat_n for l in listings),
        'unread_sales': unread,
        'needs_work': sum(1 for l in active if l.tips),
    })


def _time_left(delta):
    """'2 d 5 h' / '5 h 20 min' / '12 min'."""
    secs = max(int(delta.total_seconds()), 0)
    d, rem = divmod(secs, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return f"{d} d {h} h" if h else f"{d} d"
    if h:
        return f"{h} h {m} min" if m else f"{h} h"
    return f"{max(m, 1)} min"


def _listing_quality_tips(listing):
    """Consejos concretos para que un anuncio venda más (cada uno resta 20 % de calidad)."""
    tips = []
    if listing.photo_n == 0:
        tips.append("Agregá al menos una foto")
    elif listing.photo_n < 3:
        tips.append("Subí 3 fotos o más")
    if len((listing.description or '').strip()) < 80:
        tips.append("Contá más en la descripción")
    if not listing.condition:
        tips.append("Indicá si es nuevo o usado")
    if not listing.city_id:
        tips.append("Elegí el municipio")
    return tips


@csrf_exempt  # inofensivo: solo suma una vista única por persona y día
@require_POST
def record_listing_view(request, listing_id):
    """Lo llama la página del anuncio al abrirse (funciona aunque la página esté en caché)."""
    from .stats import count_view
    listing = Listing.objects.filter(pk=listing_id, status=Listing.STATUS_ACTIVE).first()
    if not listing:
        return JsonResponse({"ok": False}, status=404)
    return JsonResponse({"ok": True, "counted": count_view(request, listing)})


@login_required
@require_POST
def listing_set_status(request, listing_id):
    """Pausar, reactivar o marcar como vendido un anuncio propio."""
    listing = get_object_or_404(Listing, id=listing_id, user=request.user)
    status = request.POST.get('status')
    # Reservar / quitar reserva: el anuncio sigue activo y visible para todos
    if status in ('reserved', 'available'):
        if listing.status != Listing.STATUS_ACTIVE:
            return JsonResponse({'ok': False, 'message': 'Solo se pueden reservar anuncios activos.'}, status=400)
        was_reserved = listing.is_reserved
        listing.is_reserved = status == 'reserved'
        listing.reserved_at = timezone.now() if listing.is_reserved else None
        listing.save(update_fields=['is_reserved', 'reserved_at', 'updated_at'])
        if was_reserved and not listing.is_reserved:
            from .alerts import notify_available_again
            notify_available_again(listing)
        return JsonResponse({'ok': True, 'status': listing.status, 'reserved': listing.is_reserved,
                             'label': 'Reservado' if listing.is_reserved else listing.get_status_display()})
    if status not in (Listing.STATUS_ACTIVE, Listing.STATUS_PAUSED, Listing.STATUS_SOLD):
        return JsonResponse({'ok': False, 'message': 'Estado no válido.'}, status=400)
    listing.status = status
    if status != Listing.STATUS_ACTIVE:
        listing.is_reserved = False
        listing.reserved_at = None
    listing.save(update_fields=['status', 'is_active', 'is_reserved', 'reserved_at', 'updated_at'])
    return JsonResponse({'ok': True, 'status': listing.status, 'reserved': listing.is_reserved, 'label': listing.get_status_display()})


@login_required
def edit_listing(request, listing_id):
    """
    Vista para editar un anuncio existente. Reutiliza la lógica de creación.
    """
    listing = get_object_or_404(Listing, id=listing_id, user=request.user)
    
    if request.method == 'POST':
        title = (request.POST.get('title') or '').strip()
        description = (request.POST.get('description') or '').strip()
        price = (request.POST.get('price') or '').strip()
        is_negotiable = request.POST.get('is_negotiable') == 'on'
        category_id = request.POST.get('category')
        subcategory_id = request.POST.get('subcategory')
        location = request.POST.get('location', 'Nicaragua')
        is_active = request.POST.get('is_active') == 'on'
        publish_mode = request.POST.get('publish_mode', 'free')
        payment_methods_list = request.POST.getlist('payment_methods')
        payment_methods = ", ".join(payment_methods_list) if payment_methods_list else "Efectivo"
        system_payments_enabled = SystemPaymentSetting.get_solo().enabled
        deleted_images = request.POST.get('deleted_images', '')
        condition, city = _listing_condition_and_city(request.POST)
        barrio = (request.POST.get('location') or '').strip()
        location = _compose_location(barrio, city) or location

        pending_token, pending_urls, kept_names = _pending_state_from_post(request.POST)
        new_images = request.FILES.getlist('images')

        form_data = {
            'title': title,
            'price': price,
            'is_negotiable': is_negotiable,
            'category_id': category_id,
            'subcategory_id': subcategory_id,
            'location': location,
            'description': description,
            'payment_methods': payment_methods_list,
            'publish_mode': publish_mode,
            'deleted_images': deleted_images,
            'is_active': is_active,
            'condition': condition or '',
            'city_id': str(city.id) if city else '',
            'city_label': f"{city.name}, {city.department.name}" if city else '',
            'barrio': barrio,
        }

        errors = _listing_form_errors(request.POST)
        if errors:
            return _listing_form_error_response(
                request, form_data, errors, pending_token, kept_names, new_images,
                listing=listing, is_edit=True,
            )

        category = get_object_or_404(Category, id=category_id)
        subcategory = None
        if subcategory_id and str(subcategory_id).isdigit():
            subcategory = Subcategory.objects.filter(id=subcategory_id, category=category).first()

        # Imágenes conservadas de un intento anterior + recién subidas
        new_files, new_default = _ordered_new_files(pending_token, pending_urls, kept_names, new_images)
        images = list(new_files.values())
        try:
            listing.title = title
            listing.description = description
            listing.price = price if price not in (None, '') else 0
            listing.is_negotiable = is_negotiable
            listing.category = category
            listing.subcategory = subcategory
            listing.location = location
            listing.condition = condition
            listing.city = city
            listing.department = city.department if city else listing.department
            listing.status = Listing.STATUS_ACTIVE if is_active else Listing.STATUS_PAUSED
            listing.payment_methods = payment_methods
            # Gestionar eliminación de imágenes existentes
            if deleted_images:
                ids_to_delete = [id_str for id_str in deleted_images.split(',') if id_str]
                if 'main' in ids_to_delete:
                    listing.image = None

                other_ids = [int(i) for i in ids_to_delete if i.isdigit()]
                ListingImage.objects.filter(id__in=other_ids, listing=listing).delete()

            # Orden de la galería (arrastrando): la primera foto es la portada.
            # Claves: 'e:main' (portada actual), 'e:<id>' (fotos extra guardadas),
            # 'p:<i>' / 'n:<j>' (conservadas / recién subidas).
            extras = {f"e:{im.id}": im for im in listing.images.all()}
            old_main = listing.image.name if listing.image else None
            existing_default = (["e:main"] if old_main else []) + list(extras)
            valid = set(existing_default) | set(new_files)
            order = _image_order(request.POST, valid, existing_default + new_default)

            promoted = None
            first = order[0] if order else None
            if first is None:
                listing.image = None
            elif first == "e:main":
                pass
            elif first in extras:
                promoted = extras[first]
                listing.image = promoted.image.name
            else:
                listing.image = new_files[first]

            for pos, key in enumerate(order[1:], start=1):
                if key == "e:main":
                    ListingImage.objects.create(listing=listing, image=old_main, position=pos)
                elif key in extras:
                    extras[key].position = pos
                    extras[key].save(update_fields=["position"])
                else:
                    ListingImage.objects.create(listing=listing, image=new_files[key], position=pos)
            # La extra que pasó a portada deja de estar repetida en la galería (el archivo se conserva)
            if promoted is not None:
                promoted.delete()

            listing.save()
            _drop_pending_files(pending_token)
            messages.success(request, "¡Tu anuncio ha sido actualizado correctamente!")
            return redirect('my_listings')
        except Exception as e:
            form_data_errors = {'form': f"Hubo un error al actualizar: {str(e)}"}
            return _listing_form_error_response(
                request, form_data, form_data_errors, pending_token, kept_names, new_images,
                listing=listing, is_edit=True,
            )
        finally:
            _close_files(images)

    return _render_listing_form(request, {'listing': listing, 'is_edit': True})


@login_required
def delete_listing(request, listing_id):
    """
    Elimina un anuncio del usuario actual junto con sus archivos asociados.
    """
    listing = get_object_or_404(Listing, id=listing_id, user=request.user)

    if request.method != "POST":
        messages.error(request, "La eliminación debe confirmarse desde el formulario.")
        return redirect('my_listings')

    from .utils import get_thumbnail_path

    media_files = []
    if listing.image:
        media_files.append(listing.image.path)

    for listing_image in listing.images.all():
        if listing_image.image:
            media_files.append(listing_image.image.path)
            for suffix in ('thumb', 'medium', 'large'):
                media_files.append(os.path.join(settings.MEDIA_ROOT, get_thumbnail_path(listing_image.image.name, suffix)))

    if listing.image:
        for suffix in ('thumb', 'medium', 'large'):
            media_files.append(os.path.join(settings.MEDIA_ROOT, get_thumbnail_path(listing.image.name, suffix)))

    listing.delete()

    for file_path in media_files:
        if file_path and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass

    messages.success(request, "Tu anuncio se eliminó correctamente.")
    return redirect('my_listings')
