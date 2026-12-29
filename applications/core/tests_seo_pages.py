import json
import re
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from . import indexnow, push
from .models import Category, Listing, Subcategory


class SeoPagesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("ana", password="x")
        self.cat = Category.objects.create(name="Tecnología", slug="tec")
        self.sub = Subcategory.objects.create(category=self.cat, name="Celulares", slug="celus", icon="x")
        for i in range(2):
            self.add(f"Celular \"{i}\"", self.sub)
        self.add("Radio", None)

    def add(self, title, sub):
        return Listing.objects.create(user=self.user, title=title, description="x", price=500, category=self.cat, subcategory=sub)

    def get(self, url, **kw):
        return self.client.get(url, **kw).content.decode()

    def test_subcategoria_tiene_pagina_propia(self):
        h = self.get("/categoria/tec/celus/")
        self.assertIn("<title>Celulares en Nicaragua: anuncios y precios | IGUALO</title>", h)
        self.assertIn('content="2 anuncios de celulares en Nicaragua.', h)
        self.assertRegex(h, r'rel="canonical" href="https?://[^/]+/categoria/tec/celus/"')
        self.assertIn('content="index, follow"', h)
        self.assertNotIn("Radio</", h)

    def test_datos_estructurados_validos(self):
        for url in ("/", "/categoria/tec/", "/categoria/tec/celus/", Listing.objects.first().get_absolute_url()):
            blocks = re.findall(r'ld\+json">(.*?)</script>', self.get(url), re.S)
            self.assertTrue(blocks, url)
            for b in blocks:
                json.loads(b)

    def test_enlace_antiguo_redirige(self):
        r = self.client.get("/categoria/tec/?sub=celus&sort=price_asc")
        self.assertRedirects(r, "/categoria/tec/celus/?sort=price_asc", status_code=301)

    def test_ordenada_o_casi_vacia_no_se_indexa(self):
        self.assertIn('content="noindex, follow"', self.get("/categoria/tec/celus/?sort=price_asc"))
        Listing.objects.filter(subcategory=self.sub).first().delete()
        cache.clear()
        self.assertIn('content="noindex, follow"', self.get("/categoria/tec/celus/"))
        self.assertNotIn("/celus/", self.get("/sitemap.xml"))

    def test_en_el_sitemap_y_404(self):
        self.assertIn("/categoria/tec/celus/</loc>", self.get("/sitemap.xml"))
        self.assertEqual(self.client.get("/categoria/tec/nada/").status_code, 404)

    def test_indexnow(self):
        self.assertEqual(self.get(f"/{indexnow.key()}.txt"), indexnow.key())
        with patch.object(push._pool, "submit") as submit, self.captureOnCommitCallbacks(execute=True):
            self.add("Tablet", None)
        submit.assert_not_called()
        with override_settings(INDEXNOW_ENABLED=True, PUBLIC_BASE_URL="https://igualo.com"), \
                patch.object(push._pool, "submit") as submit, self.captureOnCommitCallbacks(execute=True):
            listing = self.add("Laptop", None)
        self.assertEqual(submit.call_args.args[1], ["https://igualo.com" + listing.get_absolute_url()])
        with patch("requests.post", return_value=Mock(status_code=202)):
            self.assertEqual(indexnow.submit(["https://igualo.com/"]), 202)

    @override_settings(GOOGLE_SITE_VERIFICATION="abc123")
    def test_codigo_de_google(self):
        self.assertIn('name="google-site-verification" content="abc123"', self.get("/categoria/tec/"))

    def test_archivo_de_google(self):
        name = "google16dd21e8241bd246.html"
        self.assertEqual(self.get(f"/{name}").strip(), f"google-site-verification: {name}")
