"""
Portadas curadas para las categorías de la home (solo demo).

Algunas categorías heredaban la foto del último anuncio y podían mostrar
animales (Mascotas) o personas (Niña/Niño). Aquí se fijan portadas con
artículos reales y licencia libre (CC0), sin animales ni personas:

    python manage.py demo_category_covers
    python manage.py demo_category_covers --force

Solo modifica categorías que aún no tienen imagen, salvo que se use --force.
Las fotos y sus créditos quedan en media/categories/ y
media/demo_photos/CREDITOS_CATEGORIAS.json.
"""
import hashlib
import io
import json
import os

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from PIL import Image, ImageOps

from applications.core.models import Category

CACHE_DIR = os.path.join(settings.MEDIA_ROOT, "demo_photos")
CREDITS = os.path.join(CACHE_DIR, "CREDITOS_CATEGORIAS.json")
UA = {"User-Agent": "igualo-demo-seed/1.0 (development script)"}
PREFIX = "category-"

# Portadas elegidas a mano: productos, nunca animales ni personas.
COVERS = {
    "mascotas": {
        "url": "https://live.staticflickr.com/65535/52858870711_9b61869d7e_b.jpg",
        "page": "https://www.flickr.com/photos/196406308@N04/52858870711",
        "title": "33 Dog Toys For Sale",
        "creator": "The Fun Chronicles",
        "license": "CC0",
        "provider": "flickr",
        "why": "juguetes para mascotas",
    },
    "nina": {
        "url": "https://images.rawpixel.com/editor_1024/czNmcy1wcml2YXRlL3Jhd3BpeGVsX2ltYWdlcy93ZWJzaXRlX2NvbnRlbnQvbHIvcHg3MTk3MjEtaW1hZ2Uta3d2eGlnYXMuanBn.jpg",
        "page": "https://www.rawpixel.com/image/5921684/photo-image-public-domain-children-free",
        "title": "Free kids clothes hanging outside",
        "creator": "",
        "license": "CC0",
        "provider": "rawpixel",
        "why": "ropa infantil",
    },
    "nino": {
        "url": "https://cdn.stocksnap.io/img-thumbs/960w/9CNXOCMUPN.jpg",
        "page": "https://stocksnap.io/photo/toy-car-9CNXOCMUPN",
        "title": "Toy Car",
        "creator": "Steinar Engeland",
        "license": "CC0",
        "provider": "stocksnap",
        "why": "juguete infantil",
    },
}


class Command(BaseCommand):
    help = "Pone portadas curadas (artículos, sin animales ni personas) a categorías demo."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Sobrescribir portadas existentes.")

    def handle(self, *args, **opts):
        if not settings.DEBUG:
            raise CommandError("Solo para entornos de desarrollo/demo (DEBUG=True).")

        os.makedirs(CACHE_DIR, exist_ok=True)
        credits = self._load_json(CREDITS)
        done = skipped = failed = 0

        for slug, cover in COVERS.items():
            category = Category.objects.filter(slug=slug).first()
            if not category:
                self.stdout.write(self.style.WARNING(f"· No existe la categoría {slug}"))
                failed += 1
                continue
            if category.image and not opts["force"]:
                skipped += 1
                self.stdout.write(f"· {category.name}: ya tiene portada, se omite")
                continue

            data = self._download(cover["url"])
            if not data:
                failed += 1
                self.stdout.write(self.style.WARNING(f"✗ {category.name}: no se pudo descargar la foto"))
                continue

            self._remove_variants(category.image)
            name = f"{PREFIX}{slug}.jpg"
            category.image.save(name, ContentFile(data), save=False)
            category.save()
            credits[slug] = {
                "source": cover["url"], "page": cover["page"], "title": cover["title"],
                "creator": cover["creator"], "license": cover["license"],
                "provider": cover["provider"], "query": cover["why"],
            }
            self._save_json(CREDITS, credits)
            done += 1
            self.stdout.write(self.style.SUCCESS(f"✓ {category.name} ← {cover['title']} ({cover['why']})"))

        self.stdout.write(self.style.SUCCESS(
            f"Listo: {done} portadas actualizadas, {skipped} ya tenían, {failed} con problemas."
        ))

    def _download(self, url):
        digest = hashlib.sha1(url.encode()).hexdigest()[:16]
        cache_key = os.path.join(CACHE_DIR, f"category-cover-{digest}.jpg")
        if os.path.exists(cache_key):
            with open(cache_key, "rb") as fh:
                return fh.read()
        try:
            r = requests.get(url, headers=UA, timeout=30)
            r.raise_for_status()
            if not r.headers.get("Content-Type", "").startswith("image/"):
                return None
            if len(r.content) > 15 * 1024 * 1024:
                return None
            img = Image.open(io.BytesIO(r.content))
            img.verify()
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(r.content))).convert("RGB")
        except Exception:
            return None
        if img.width < 600 or img.height < 450:
            return None
        img.thumbnail((1400, 1400))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=86, optimize=True)
        data = buf.getvalue()
        with open(cache_key, "wb") as fh:
            fh.write(data)
        return data

    def _remove_variants(self, field):
        if not field or not field.name:
            return
        base, _ = os.path.splitext(field.path)
        for path in [field.path] + [f"{base}_{s}.webp" for s in ("thumb", "medium", "large")]:
            if os.path.exists(path):
                os.remove(path)

    def _load_json(self, path):
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        return {}

    def _save_json(self, path, data):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
