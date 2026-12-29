from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView
from django.views.static import serve

from applications.core.sitemaps import sitemap_view, sitemaps


def media(request, path):
    """Fotos subidas. Las de anuncios no cambian nunca: el celular las guarda 30 días y no las vuelve a bajar."""
    response = serve(request, path, document_root=settings.MEDIA_ROOT)
    if path.startswith(("listings/", "categories/")):
        response["Cache-Control"] = "public, max-age=2592000, s-maxage=14400"
    return response


urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("allauth.urls")),
    path("api/v1/", include("applications.api.urls")),
    path("", include("applications.core.urls")),
    path(
        "robots.txt",
        TemplateView.as_view(template_name="robots.txt", content_type="text/plain"),
    ),
    # Google Search Console: demuestra que la web es nuestra. No borrar o se pierde la verificación.
    path("google16dd21e8241bd246.html", TemplateView.as_view(template_name="google16dd21e8241bd246.html")),
    path("sitemap.xml", sitemap_view, {"sitemaps": sitemaps}, name="sitemap"),
]

urlpatterns += [
    path("media/<path:path>", media),
]
