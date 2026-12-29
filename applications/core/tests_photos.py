import os
import shutil
import tempfile
from io import BytesIO, StringIO

from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from PIL import Image

from .models import Category, Listing


class PhotoTests(TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        settings = override_settings(MEDIA_ROOT=self.dir)
        settings.enable()
        self.addCleanup(settings.disable)
        self.user = User.objects.create_user("ana", password="x")
        self.cat = Category.objects.create(name="Cosas", slug="cosas")

    def listing(self, name, fmt, cut=0):
        out = BytesIO()
        Image.effect_noise((900, 700), 50).convert("RGB").save(out, fmt)
        raw = out.getvalue()
        return Listing.objects.create(user=self.user, title="Foto", description="x", price=5, category=self.cat,
                                      image=ContentFile(raw[:len(raw) - cut], name=name))

    def test_iphone_y_cortadas_tienen_version_reducida(self):
        for args in (("a.heic", "HEIF"), ("b.jpg", "JPEG", 40), ("c.png", "PNG")):
            item = self.listing(*args)
            self.assertTrue(item.get_thumb.endswith("_thumb.webp"), args)
            self.assertTrue(item.get_large.endswith("_large.webp"), args)

    def test_repara_solo_las_que_faltan(self):
        ok, bad = self.listing("ok.png", "PNG"), self.listing("mal.png", "PNG")
        path = os.path.join(self.dir, bad.get_thumb.removeprefix("/media/"))
        os.remove(path)
        out = StringIO()
        call_command("generate_ad_thumbnails", "--missing", stdout=out)
        self.assertTrue(os.path.exists(path))
        self.assertNotIn(ok.image.name, out.getvalue())

    def test_las_fotos_se_guardan_en_el_celular(self):
        r = self.client.get(self.listing("a.png", "PNG").get_thumb)
        self.assertIn("max-age=2592000", r["Cache-Control"])
        b"".join(r.streaming_content)
