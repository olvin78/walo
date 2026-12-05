"""
Sustituye las imágenes de colores de los anuncios DEMO por fotos reales de
productos con licencia libre (CC0 / dominio público) buscadas en Openverse
(https://openverse.org). Solo toca anuncios de usuarios "demo_*".

    python manage.py demo_photos            # fotos para los que aún no tienen
    python manage.py demo_photos --force    # vuelve a buscar para todos

Los créditos (autor, licencia, origen) quedan en media/demo_photos/CREDITOS.json.
"""
import hashlib
import io
import json
import os
import time

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from PIL import Image, ImageOps

from applications.core.models import Listing, ListingImage

API = "https://api.openverse.org/v1/images/"
COMMONS = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "igualo-demo-seed/1.0"}
CACHE_DIR = os.path.join(settings.MEDIA_ROOT, "demo_photos")
CREDITS = os.path.join(CACHE_DIR, "CREDITOS.json")
SEARCHES = os.path.join(CACHE_DIR, "busquedas.json")  # caché de resultados de la API
PREFIX = "demo-photo-"

# Búsqueda (en inglés, que es donde Openverse tiene más fotos) por anuncio
QUERIES = {
    "Samsung Galaxy S23 256GB": "samsung galaxy smartphone",
    "Samsung Galaxy A54 como nuevo": "android smartphone",
    "iPhone 14 128GB batería 92%": "iphone",
    "iPhone 12 64GB liberado": "iphone hand",
    "Redmi Note 12 nuevo en caja": "smartphone box",
    "Poco X5 5G 256GB": "smartphone screen",
    "MacBook Air M1 8GB/256GB": "macbook",
    "Laptop HP Pavilion 15 Ryzen 5": "laptop computer desk",
    "HP Victus 16 gamer RTX 3050": "gaming laptop",
    "Lenovo ThinkPad T480 i5": "thinkpad laptop",
    "Lenovo IdeaPad 3 nueva sellada": "laptop",
    "iPad 9ª generación 64GB": "ipad tablet",
    "Galaxy Tab S8 con S Pen": "tablet stylus",
    "Smart TV Samsung 55\" 4K": "television living room",
    "Parlante JBL Flip 6": "bluetooth speaker",
    "PlayStation 5 con 2 controles": "playstation controller",
    "PS4 Slim 1TB + 5 juegos": "game controller",
    "Nintendo Switch OLED blanco": "nintendo switch",
    "AirPods Pro 2ª gen originales": "wireless earbuds",
    "Cargador rápido 65W USB-C": "phone charger cable",
    "Toyota Corolla 2018 automático": "toyota corolla",
    "Toyota Yaris 2016 económico": "small car",
    "Nissan Sentra 2019 full extras": "sedan car",
    "Nissan Versa 2020 único dueño": "white car",
    "Hyundai Accent 2017 mecánico": "hyundai car",
    "Honda Civic 2015 bien cuidado": "honda civic",
    "Toyota Hilux 2017 4x4 diésel": "pickup truck",
    "Nissan Frontier 2018 doble cabina": "pickup truck road",
    "Toyota RAV4 2016 papeles al día": "suv car",
    "Hyundai Tucson 2019": "suv",
    "Moto Genesis KA 150 2022": "motorcycle",
    "Yamaha FZ 2.0 2021": "yamaha motorcycle",
    "Honda XR150L 2023 como nueva": "dirt bike motorcycle",
    "Yamaha YBR 125 2020": "motorbike street",
    "Llantas 205/55 R16 (juego de 4)": "car tires",
    "Batería 12V para carro": "car battery",
    "Bicicleta montañera aro 29": "mountain bike",
    "Juego de sala 3-2-1 color gris": "grey sofa",
    "Comedor de madera 6 sillas": "dining table chairs",
    "Cama matrimonial con colchón": "bed bedroom",
    "Escritorio de oficina en L": "office desk",
    "Refrigeradora LG 14 pies": "refrigerator kitchen",
    "Lavadora Mabe 17kg": "washing machine",
    "Aire acondicionado inverter 12000 BTU": "air conditioner",
    "Microondas Panasonic": "microwave oven",
    "Cocina de 4 quemadores con horno": "kitchen stove",
    "Licuadora Oster 10 velocidades": "blender kitchen",
    "Cuadros decorativos (set de 3)": "wall art frames",
    "Taladro DeWalt inalámbrico 20V": "cordless drill",
    "Set de herramientas 120 piezas": "tool set",
    "Vestido de fiesta talla M": "dress fashion",
    "Blusas variadas (paca de 10)": "blouses clothing rack",
    "Camisas formales talla L": "dress shirts",
    "Jeans Levi's 501 talla 32": "jeans denim",
    "Nike Air Force 1 talla 42": "white sneakers",
    "Adidas Ultraboost talla 40": "running shoes",
    "Cartera de cuero genuino": "leather handbag",
    "Reloj Casio G-Shock": "wristwatch",
    "Casa 3 habitaciones con garaje": "house exterior",
    "Casa esquinera en residencial": "house facade",
    "Apartamento amueblado 2 habitaciones": "apartment interior",
    "Cuarto para estudiante con baño": "small bedroom",
    "Terreno 500 vrs² con escritura": "land field",
    "Local comercial céntrico": "storefront shop",
    "Mancuernas ajustables 2x20kg": "dumbbells",
    "Caminadora eléctrica plegable": "treadmill",
    "Tacos Adidas Predator talla 41": "soccer cleats",
    "Balón oficial de fútbol #5": "soccer ball",
    "Guante de béisbol Rawlings": "baseball glove",
    "Casa de campaña para 4 personas": "camping tent",
    "Transportadora para perro mediano": "dog carrier",
    "Saco de concentrado 20kg": "dog food",
    "Rascador para gato de 3 niveles": "cat tree",
    "Pecera de 40 galones con filtro": "aquarium fish tank",
    "Colección Harry Potter (7 libros)": "books stack",
    "Libros de texto de secundaria": "school books",
    "Cuentos infantiles ilustrados (lote)": "children books",
    "Manguera 30m con pistola": "garden hose",
    "Juego de jardín 4 sillas y mesa": "patio furniture",
    "Vestidos para niña 4-6 años (3 piezas)": "girl dress",
    "Zapatos escolares niña talla 30": "kids shoes",
    "Carro a control remoto": "remote control car toy",
    "Uniforme escolar completo talla 10": "school uniform",
    "Se busca vendedor/a de tienda": "retail store",
    "Desarrollador web junior (remoto)": "programmer laptop code",
    "Clases de inglés personalizadas": "teacher classroom",
    "Reforzamiento de matemáticas": "math notebook",
    # anuncios de prueba creados a mano
    "Bicicleta urbana en buen estado": "city bicycle",
    "Sofá de 3 puestos gris": "grey couch",
    "iPhone 13 128GB": "iphone smartphone",
}
CATEGORY_FALLBACK = {
    "electronica": "electronics", "vehiculos": "car", "hogar": "furniture",
    "moda": "clothing", "inmuebles": "house", "deportes": "sports equipment",
    "mascotas": "pet", "libros": "books", "jardineria": "garden",
    "nina": "kids clothes", "nino": "toys", "empleo": "office work",
    "formacion": "classroom", "seguros": "family",
}


class Command(BaseCommand):
    help = "Pone fotos reales (CC0) a los anuncios demo, buscadas en Openverse."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Volver a buscar fotos para todos los anuncios demo.")
        parser.add_argument("--delay", type=float, default=3.5, help="Segundos entre búsquedas (límite de la API).")
        parser.add_argument("--commons", action="store_true", help="Usar solo Wikimedia Commons (sin Openverse).")

    def handle(self, *args, **opts):
        if not settings.DEBUG:
            raise CommandError("Solo para entornos de desarrollo/demo (DEBUG=True).")
        os.makedirs(CACHE_DIR, exist_ok=True)
        credits = self._load_credits()
        self._searches = self._load_json(SEARCHES)
        self._last_was_api = False
        self._openverse_ok = not opts["commons"]  # si Openverse se queda sin cupo, pasamos a Commons
        used = {c["source"] for c in credits.values()}

        # Anuncios demo + cualquier anuncio sin imagen (solo en desarrollo)
        from django.db.models import Q
        listings = (
            Listing.objects.filter(Q(user__username__startswith="demo_") | Q(image="") | Q(image__isnull=True))
            .select_related("category").prefetch_related("images").order_by("pk")
        )
        done = skipped = failed = 0
        for listing in listings:
            if not opts["force"] and listing.image and os.path.basename(listing.image.name).startswith(PREFIX):
                skipped += 1
                continue
            extras = list(listing.images.all())
            need = 1 + len(extras)
            query = QUERIES.get(listing.title) or CATEGORY_FALLBACK.get(listing.category.slug, "product")
            photos = self._find(query, need, used)
            if len(photos) < need and query != CATEGORY_FALLBACK.get(listing.category.slug):
                time.sleep(opts["delay"])
                photos += self._find(CATEGORY_FALLBACK.get(listing.category.slug, "product"), need - len(photos), used)
            if not photos:
                failed += 1
                self.stdout.write(self.style.WARNING(f"Sin fotos: {listing.title} ({query})"))
                time.sleep(opts["delay"])
                continue

            # Foto principal
            data, meta = photos[0]
            self._replace(listing.image, data, f"{PREFIX}{listing.pk}.jpg")
            listing.save()
            credits[f"{listing.title}#1"] = meta
            # Galería: las que haya; si faltan, se reutiliza la principal
            for i, extra in enumerate(extras, start=1):
                data_i, meta_i = photos[i] if i < len(photos) else photos[0]
                self._replace(extra.image, data_i, f"{PREFIX}{listing.pk}-{i + 1}.jpg")
                extra.save()
                credits[f"{listing.title}#{i + 1}"] = meta_i
            done += 1
            self.stdout.write(f"✓ {listing.title}  ←  {query} ({len(photos)} foto/s)")
            self._save_credits(credits)
            if self._last_was_api:
                time.sleep(opts["delay"])

        self.stdout.write(self.style.SUCCESS(f"Listo: {done} anuncios con fotos, {skipped} ya tenían, {failed} sin resultado."))

    # ------------------------------------------------------------------
    def _find(self, query, n, used):
        """Busca fotos libres (caché → Openverse → Wikimedia Commons) y descarga hasta n."""
        if query in self._searches:
            self._last_was_api = False
            out = self._pick(self._searches[query], query, n, used)
            if len(out) >= n:
                return out
        self._last_was_api = True
        results = self._openverse(query) if self._openverse_ok else None
        if not results:
            results = self._commons(query)
        self._searches[query] = (self._searches.get(query) or []) + (results or [])
        with open(SEARCHES, "w", encoding="utf-8") as f:
            json.dump(self._searches, f)
        return self._pick(self._searches[query], query, n, used)

    def _openverse(self, query):
        try:
            r = requests.get(API, params={
                "q": query, "license": "cc0,pdm", "category": "photograph",
                "mature": "false", "page_size": 20,  # máximo sin autenticación
            }, headers=UA, timeout=25)
        except requests.RequestException:
            return []
        if r.status_code in (401, 429):
            self.stdout.write(self.style.WARNING("  Openverse sin cupo; sigo con Wikimedia Commons"))
            self._openverse_ok = False
            return []
        return r.json().get("results", []) if r.status_code == 200 else []

    def _commons(self, query):
        """Wikimedia Commons: primero fotos importadas de Unsplash/Pexels (calidad de producto)."""
        import re
        found = []
        for q in (f"{query} Unsplash", f"{query} Pexels", query):
            try:
                r = requests.get(COMMONS, params={
                    "action": "query", "format": "json", "generator": "search",
                    "gsrsearch": f"{q} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 20,
                    "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1200,
                }, headers={"User-Agent": "igualo-demo-seed/1.0 (development script)"}, timeout=25)
                pages = (r.json().get("query") or {}).get("pages") or {}
            except (requests.RequestException, ValueError):
                pages = {}
            for pg in sorted(pages.values(), key=lambda p: p.get("index", 0)):
                ii = (pg.get("imageinfo") or [{}])[0]
                md = ii.get("extmetadata") or {}
                if ii.get("mime") != "image/jpeg":
                    continue
                found.append({
                    "url": ii.get("thumburl") or ii.get("url"),
                    "width": ii.get("thumbwidth") or ii.get("width"),
                    "height": ii.get("thumbheight") or ii.get("height"),
                    "title": pg.get("title", "").replace("File:", ""),
                    "creator": re.sub(r"<[^>]+>", "", (md.get("Artist") or {}).get("value", "")).strip(),
                    "license": (md.get("LicenseShortName") or {}).get("value"),
                    "provider": "wikimedia_commons",
                    "foreign_landing_url": ii.get("descriptionurl"),
                })
            if len(found) >= 8:
                break
            time.sleep(0.5)
        return found

    def _pick(self, results, query, n, used):
        out = []
        for it in results:
            if len(out) >= n:
                break
            url = it.get("url")
            if not url or url in used or (it.get("width") or 0) < 600 or (it.get("height") or 0) < 450:
                continue
            data = self._download(url)
            if not data:
                continue
            used.add(url)
            out.append((data, {
                "source": url, "page": it.get("foreign_landing_url"), "title": it.get("title"),
                "creator": it.get("creator"), "license": it.get("license"), "provider": it.get("provider"),
                "query": query,
            }))
        return out

    def _download(self, url):
        """Descarga, valida con Pillow y normaliza a JPEG cuadrado-recortable de máx. 1200 px."""
        cache = os.path.join(CACHE_DIR, hashlib.sha1(url.encode()).hexdigest()[:16] + ".jpg")
        if os.path.exists(cache):
            with open(cache, "rb") as f:
                return f.read()
        try:
            for attempt in range(3):  # Wikimedia frena descargas seguidas (429): esperar y reintentar
                r = requests.get(url, headers={"User-Agent": "igualo-demo-seed/1.0 (development script)"}, timeout=30, stream=True)
                if r.status_code != 429:
                    break
                time.sleep(5 * (attempt + 1))
            r.raise_for_status()
            if not r.headers.get("Content-Type", "").startswith("image/"):
                return None
            raw = r.raw.read(15 * 1024 * 1024 + 1, decode_content=True)
            if len(raw) > 15 * 1024 * 1024:
                return None
            img = Image.open(io.BytesIO(raw))
            img.verify()
            img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
        except Exception:
            return None
        if img.width < 500 or img.height < 400:
            return None
        img.thumbnail((1200, 1200))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=85, optimize=True)
        data = buf.getvalue()
        with open(cache, "wb") as f:
            f.write(data)
        return data

    def _replace(self, field, data, name):
        """Borra la imagen anterior (y sus variantes webp) y guarda la nueva."""
        if field and field.name:
            base, _ = os.path.splitext(field.path)
            for path in [field.path] + [f"{base}_{s}.webp" for s in ("thumb", "medium", "large")]:
                if os.path.exists(path):
                    os.remove(path)
        field.save(name, ContentFile(data), save=False)

    def _load_credits(self):
        return self._load_json(CREDITS)

    def _load_json(self, path):
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        return {}

    def _save_credits(self, credits):
        with open(CREDITS, "w", encoding="utf-8") as f:
            json.dump(credits, f, ensure_ascii=False, indent=1)
