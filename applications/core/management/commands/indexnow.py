from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from applications.core import indexnow
from applications.core.sitemaps import _CanonicalSite, sitemaps


class Command(BaseCommand):
    help = "Envía a Bing y otros buscadores todas las páginas del sitemap."

    def handle(self, *args, **options):
        if not settings.INDEXNOW_ENABLED:
            raise CommandError("Solo funciona en la web publicada.")
        urls = sorted({u["location"] for s in sitemaps.values() for u in s().get_urls(site=_CanonicalSite(), protocol="https")})
        self.stdout.write(f"{len(urls)} páginas enviadas, respuesta {indexnow.submit(urls)}")
