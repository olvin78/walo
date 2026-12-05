"""
Siembra datos de DEMO: categorías/subcategorías, marcas/modelos, usuarios
ficticios y anuncios con imágenes generadas.

Todos los usuarios demo tienen username "demo_*" y email @example.com.
Es idempotente: ejecutarlo varias veces no duplica datos.

    python manage.py seed_demo            # crea lo que falte
    python manage.py seed_demo --reset    # borra usuarios/anuncios demo y vuelve a crear
    python manage.py seed_demo --photos   # además, fotos reales CC0 (Openverse)
"""
import io
import random
import unicodedata
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify
from PIL import Image, ImageDraw, ImageFont

from applications.core.models import Brand, Category, City, Conversation, Listing, ListingImage, Message, Model, Subcategory

DEMO_PREFIX = "demo_"
DEMO_PASSWORD = "demo1234"

# --------------------------------------------------------------------------
# Categorías nuevas (las existentes se respetan; solo se añade lo que falta)
# slug: (nombre, icono, orden, color_imagen, [(sub_slug, sub_nombre, icono)])
# --------------------------------------------------------------------------
CATEGORIES = {
    "electronica": ("Electrónica", "📱", 10, (37, 99, 235), [
        ("electronica-celulares", "Celulares", "📱"),
        ("electronica-computadoras", "Computadoras y laptops", "💻"),
        ("electronica-tablets", "Tablets", "📲"),
        ("electronica-tv-audio", "TV y audio", "📺"),
        ("electronica-videojuegos", "Videojuegos y consolas", "🎮"),
        ("electronica-accesorios", "Accesorios", "🎧"),
    ]),
    "vehiculos": ("Vehículos", "🚗", 20, (220, 38, 38), [
        ("vehiculos-carros", "Carros", "🚗"),
        ("vehiculos-motos", "Motos", "🏍️"),
        ("vehiculos-camionetas", "Camionetas", "🛻"),
        ("vehiculos-repuestos", "Repuestos", "🔧"),
        ("vehiculos-bicicletas", "Bicicletas", "🚲"),
    ]),
    "hogar": ("Hogar y muebles", "🛋️", 30, (217, 119, 6), [
        ("hogar-muebles", "Muebles", "🛋️"),
        ("hogar-electrodomesticos", "Electrodomésticos", "🧊"),
        ("hogar-cocina", "Cocina", "🍳"),
        ("hogar-decoracion", "Decoración", "🖼️"),
        ("hogar-herramientas", "Herramientas", "🛠️"),
    ]),
    "moda": ("Moda", "👗", 40, (219, 39, 119), [
        ("moda-mujer", "Ropa de mujer", "👚"),
        ("moda-hombre", "Ropa de hombre", "👕"),
        ("moda-zapatos", "Zapatos", "👟"),
        ("moda-bolsos", "Bolsos y carteras", "👜"),
        ("moda-relojes-joyas", "Relojes y joyas", "⌚"),
    ]),
    "inmuebles": ("Inmuebles", "🏠", 50, (5, 150, 105), [
        ("inmuebles-casas-venta", "Casas en venta", "🏡"),
        ("inmuebles-alquiler", "Alquiler", "🔑"),
        ("inmuebles-terrenos", "Terrenos", "🌄"),
        ("inmuebles-locales", "Locales comerciales", "🏪"),
    ]),
    "deportes": ("Deportes", "⚽", 60, (124, 58, 237), [
        ("deportes-gimnasio", "Gimnasio y fitness", "🏋️"),
        ("deportes-futbol", "Fútbol", "⚽"),
        ("deportes-beisbol", "Béisbol", "⚾"),
        ("deportes-camping", "Camping y aire libre", "⛺"),
    ]),
}

# Colores para categorías que ya existían
EXTRA_COLORS = {
    "mascotas": (234, 88, 12), "libros": (71, 85, 105), "jardineria": (22, 163, 74),
    "nina": (236, 72, 153), "nino": (14, 165, 233), "empleo": (79, 70, 229),
    "formacion": (8, 145, 178), "seguros": (100, 116, 139),
}

# marca: (categoria_slug, [modelos])
BRANDS = {
    "Samsung": ("electronica", ["Galaxy S23", "Galaxy A54", "Galaxy Tab S8", "Smart TV 55\" Crystal UHD"]),
    "Apple": ("electronica", ["iPhone 14", "iPhone 12", "MacBook Air M1", "iPad 9ª gen"]),
    "Xiaomi": ("electronica", ["Redmi Note 12", "Poco X5"]),
    "HP": ("electronica", ["Pavilion 15", "Victus 16"]),
    "Lenovo": ("electronica", ["IdeaPad 3", "ThinkPad T480"]),
    "Sony": ("electronica", ["PlayStation 5", "PlayStation 4 Slim"]),
    "Nintendo": ("electronica", ["Switch OLED"]),
    "Toyota": ("vehiculos", ["Corolla", "Hilux", "Yaris", "RAV4"]),
    "Nissan": ("vehiculos", ["Sentra", "Frontier", "Versa"]),
    "Hyundai": ("vehiculos", ["Accent", "Tucson"]),
    "Honda": ("vehiculos", ["CRV", "Civic", "XR150L"]),
    "Yamaha": ("vehiculos", ["FZ 2.0", "YBR 125"]),
    "Genesis": ("vehiculos", ["KA 150"]),
}

# (categoria, subcategoria, titulo, precio_min, precio_max, condicion, marca, modelo, año)
PRODUCTS = [
    # Electrónica
    ("electronica", "electronica-celulares", "Samsung Galaxy S23 256GB", 18000, 24000, "used", "Samsung", "Galaxy S23", None),
    ("electronica", "electronica-celulares", "Samsung Galaxy A54 como nuevo", 9000, 11500, "used", "Samsung", "Galaxy A54", None),
    ("electronica", "electronica-celulares", "iPhone 14 128GB batería 92%", 24000, 29000, "used", "Apple", "iPhone 14", None),
    ("electronica", "electronica-celulares", "iPhone 12 64GB liberado", 13000, 16000, "used", "Apple", "iPhone 12", None),
    ("electronica", "electronica-celulares", "Redmi Note 12 nuevo en caja", 6500, 7800, "new", "Xiaomi", "Redmi Note 12", None),
    ("electronica", "electronica-celulares", "Poco X5 5G 256GB", 8500, 9900, "new", "Xiaomi", "Poco X5", None),
    ("electronica", "electronica-computadoras", "MacBook Air M1 8GB/256GB", 28000, 34000, "used", "Apple", "MacBook Air M1", None),
    ("electronica", "electronica-computadoras", "Laptop HP Pavilion 15 Ryzen 5", 17000, 21000, "used", "HP", "Pavilion 15", None),
    ("electronica", "electronica-computadoras", "HP Victus 16 gamer RTX 3050", 32000, 38000, "used", "HP", "Victus 16", None),
    ("electronica", "electronica-computadoras", "Lenovo ThinkPad T480 i5", 11000, 13500, "used", "Lenovo", "ThinkPad T480", None),
    ("electronica", "electronica-computadoras", "Lenovo IdeaPad 3 nueva sellada", 19000, 22000, "new", "Lenovo", "IdeaPad 3", None),
    ("electronica", "electronica-tablets", "iPad 9ª generación 64GB", 11000, 13000, "used", "Apple", "iPad 9ª gen", None),
    ("electronica", "electronica-tablets", "Galaxy Tab S8 con S Pen", 19000, 23000, "used", "Samsung", "Galaxy Tab S8", None),
    ("electronica", "electronica-tv-audio", "Smart TV Samsung 55\" 4K", 17000, 21000, "new", "Samsung", "Smart TV 55\" Crystal UHD", None),
    ("electronica", "electronica-tv-audio", "Parlante JBL Flip 6", 3500, 4500, "used", None, None, None),
    ("electronica", "electronica-videojuegos", "PlayStation 5 con 2 controles", 21000, 25000, "used", "Sony", "PlayStation 5", None),
    ("electronica", "electronica-videojuegos", "PS4 Slim 1TB + 5 juegos", 8000, 10000, "used", "Sony", "PlayStation 4 Slim", None),
    ("electronica", "electronica-videojuegos", "Nintendo Switch OLED blanco", 11000, 13500, "used", "Nintendo", "Switch OLED", None),
    ("electronica", "electronica-accesorios", "AirPods Pro 2ª gen originales", 5500, 7000, "used", None, None, None),
    ("electronica", "electronica-accesorios", "Cargador rápido 65W USB-C", 450, 750, "new", None, None, None),
    # Vehículos
    ("vehiculos", "vehiculos-carros", "Toyota Corolla 2018 automático", 380000, 450000, "used", "Toyota", "Corolla", 2018),
    ("vehiculos", "vehiculos-carros", "Toyota Yaris 2016 económico", 260000, 310000, "used", "Toyota", "Yaris", 2016),
    ("vehiculos", "vehiculos-carros", "Nissan Sentra 2019 full extras", 360000, 420000, "used", "Nissan", "Sentra", 2019),
    ("vehiculos", "vehiculos-carros", "Nissan Versa 2020 único dueño", 330000, 380000, "used", "Nissan", "Versa", 2020),
    ("vehiculos", "vehiculos-carros", "Hyundai Accent 2017 mecánico", 240000, 290000, "used", "Hyundai", "Accent", 2017),
    ("vehiculos", "vehiculos-carros", "Honda Civic 2015 bien cuidado", 300000, 360000, "used", "Honda", "Civic", 2015),
    ("vehiculos", "vehiculos-camionetas", "Toyota Hilux 2017 4x4 diésel", 850000, 980000, "used", "Toyota", "Hilux", 2017),
    ("vehiculos", "vehiculos-camionetas", "Nissan Frontier 2018 doble cabina", 720000, 830000, "used", "Nissan", "Frontier", 2018),
    ("vehiculos", "vehiculos-camionetas", "Toyota RAV4 2016 papeles al día", 560000, 650000, "used", "Toyota", "RAV4", 2016),
    ("vehiculos", "vehiculos-camionetas", "Hyundai Tucson 2019", 600000, 690000, "used", "Hyundai", "Tucson", 2019),
    ("vehiculos", "vehiculos-motos", "Moto Genesis KA 150 2022", 48000, 58000, "used", "Genesis", "KA 150", 2022),
    ("vehiculos", "vehiculos-motos", "Yamaha FZ 2.0 2021", 70000, 82000, "used", "Yamaha", "FZ 2.0", 2021),
    ("vehiculos", "vehiculos-motos", "Honda XR150L 2023 como nueva", 85000, 95000, "used", "Honda", "XR150L", 2023),
    ("vehiculos", "vehiculos-motos", "Yamaha YBR 125 2020", 52000, 60000, "used", "Yamaha", "YBR 125", 2020),
    ("vehiculos", "vehiculos-repuestos", "Llantas 205/55 R16 (juego de 4)", 9000, 12000, "new", None, None, None),
    ("vehiculos", "vehiculos-repuestos", "Batería 12V para carro", 3200, 4200, "new", None, None, None),
    ("vehiculos", "vehiculos-bicicletas", "Bicicleta montañera aro 29", 7000, 9500, "used", None, None, None),
    # Hogar
    ("hogar", "hogar-muebles", "Juego de sala 3-2-1 color gris", 18000, 26000, "used", None, None, None),
    ("hogar", "hogar-muebles", "Comedor de madera 6 sillas", 14000, 20000, "used", None, None, None),
    ("hogar", "hogar-muebles", "Cama matrimonial con colchón", 9000, 14000, "used", None, None, None),
    ("hogar", "hogar-muebles", "Escritorio de oficina en L", 4500, 6500, "new", None, None, None),
    ("hogar", "hogar-electrodomesticos", "Refrigeradora LG 14 pies", 16000, 21000, "used", None, None, None),
    ("hogar", "hogar-electrodomesticos", "Lavadora Mabe 17kg", 11000, 14500, "used", None, None, None),
    ("hogar", "hogar-electrodomesticos", "Aire acondicionado inverter 12000 BTU", 15000, 19000, "new", None, None, None),
    ("hogar", "hogar-electrodomesticos", "Microondas Panasonic", 2500, 3500, "used", None, None, None),
    ("hogar", "hogar-cocina", "Cocina de 4 quemadores con horno", 8000, 11000, "used", None, None, None),
    ("hogar", "hogar-cocina", "Licuadora Oster 10 velocidades", 1500, 2200, "new", None, None, None),
    ("hogar", "hogar-decoracion", "Cuadros decorativos (set de 3)", 900, 1600, "new", None, None, None),
    ("hogar", "hogar-herramientas", "Taladro DeWalt inalámbrico 20V", 4500, 6000, "used", None, None, None),
    ("hogar", "hogar-herramientas", "Set de herramientas 120 piezas", 2200, 3200, "new", None, None, None),
    # Moda
    ("moda", "moda-mujer", "Vestido de fiesta talla M", 900, 1800, "used", None, None, None),
    ("moda", "moda-mujer", "Blusas variadas (paca de 10)", 1200, 2000, "new", None, None, None),
    ("moda", "moda-hombre", "Camisas formales talla L", 450, 800, "new", None, None, None),
    ("moda", "moda-hombre", "Jeans Levi's 501 talla 32", 900, 1500, "used", None, None, None),
    ("moda", "moda-zapatos", "Nike Air Force 1 talla 42", 2800, 3800, "new", None, None, None),
    ("moda", "moda-zapatos", "Adidas Ultraboost talla 40", 2500, 3500, "used", None, None, None),
    ("moda", "moda-bolsos", "Cartera de cuero genuino", 1500, 2600, "new", None, None, None),
    ("moda", "moda-relojes-joyas", "Reloj Casio G-Shock", 2400, 3400, "used", None, None, None),
    # Inmuebles
    ("inmuebles", "inmuebles-casas-venta", "Casa 3 habitaciones con garaje", 2800000, 4200000, None, None, None, None),
    ("inmuebles", "inmuebles-casas-venta", "Casa esquinera en residencial", 3500000, 5000000, None, None, None, None),
    ("inmuebles", "inmuebles-alquiler", "Apartamento amueblado 2 habitaciones", 12000, 18000, None, None, None, None),
    ("inmuebles", "inmuebles-alquiler", "Cuarto para estudiante con baño", 3500, 5500, None, None, None, None),
    ("inmuebles", "inmuebles-terrenos", "Terreno 500 vrs² con escritura", 600000, 900000, None, None, None, None),
    ("inmuebles", "inmuebles-locales", "Local comercial céntrico", 15000, 25000, None, None, None, None),
    # Deportes
    ("deportes", "deportes-gimnasio", "Mancuernas ajustables 2x20kg", 3500, 5000, "used", None, None, None),
    ("deportes", "deportes-gimnasio", "Caminadora eléctrica plegable", 12000, 16000, "used", None, None, None),
    ("deportes", "deportes-futbol", "Tacos Adidas Predator talla 41", 1800, 2600, "used", None, None, None),
    ("deportes", "deportes-futbol", "Balón oficial de fútbol #5", 700, 1100, "new", None, None, None),
    ("deportes", "deportes-beisbol", "Guante de béisbol Rawlings", 1800, 2800, "used", None, None, None),
    ("deportes", "deportes-camping", "Casa de campaña para 4 personas", 2200, 3200, "new", None, None, None),
    # Categorías existentes
    ("mascotas", "mascotas-camas-transportadoras", "Transportadora para perro mediano", 1200, 1800, "used", None, None, None),
    ("mascotas", "mascotas-alimento-snacks", "Saco de concentrado 20kg", 1600, 2100, "new", None, None, None),
    ("mascotas", "mascotas-rascadores", "Rascador para gato de 3 niveles", 1400, 2000, "new", None, None, None),
    ("mascotas", "mascotas-acuarios-accesorios", "Pecera de 40 galones con filtro", 2500, 3800, "used", None, None, None),
    ("libros", "libros-ficcion", "Colección Harry Potter (7 libros)", 2200, 3200, "used", None, None, None),
    ("libros", "libros-educacion", "Libros de texto de secundaria", 300, 700, "used", None, None, None),
    ("libros", "libros-infantiles", "Cuentos infantiles ilustrados (lote)", 400, 800, "used", None, None, None),
    ("jardineria", "jardineria-riego", "Manguera 30m con pistola", 600, 950, "new", None, None, None),
    ("jardineria", "jardineria-muebles", "Juego de jardín 4 sillas y mesa", 5000, 7500, "used", None, None, None),
    ("nina", "nina-vestidos", "Vestidos para niña 4-6 años (3 piezas)", 600, 1000, "used", None, None, None),
    ("nina", "nina-zapatos", "Zapatos escolares niña talla 30", 450, 700, "new", None, None, None),
    ("nino", "nino-juguetes", "Carro a control remoto", 900, 1500, "new", None, None, None),
    ("nino", "nino-uniformes", "Uniforme escolar completo talla 10", 500, 800, "new", None, None, None),
    ("empleo", "empleo-ventas", "Se busca vendedor/a de tienda", 9000, 12000, None, None, None, None),
    ("empleo", "empleo-tecnologia", "Desarrollador web junior (remoto)", 18000, 25000, None, None, None, None),
    ("formacion", "formacion-idiomas", "Clases de inglés personalizadas", 250, 450, None, None, None, None),
    ("formacion", "formacion-matematicas", "Reforzamiento de matemáticas", 200, 350, None, None, None, None),
]

DESCRIPTIONS = [
    "{t}. En excelente estado, se puede revisar sin compromiso. Precio {neg}.",
    "Vendo {t}. Lo entrego en punto céntrico o a domicilio por un costo adicional. {neg_cap}.",
    "{t} — funciona perfecto, sin detalles. Escríbeme por el chat para más fotos. {neg_cap}.",
    "Oferta: {t}. Motivo de venta: viaje. Solo personas interesadas, {neg}.",
]

FIRST_NAMES = ["María", "José", "Ana", "Carlos", "Lucía", "Javier", "Sofía", "Luis",
               "Valeria", "Miguel", "Gabriela", "Fernando", "Daniela", "Ricardo", "Karla"]
LAST_NAMES = ["López", "Martínez", "García", "Hernández", "Rodríguez", "Pérez", "Castillo",
              "Mendoza", "Rivera", "Gutiérrez", "Morales", "Chamorro", "Sandino", "Obando", "Úbeda"]
BIOS = [
    "Vendo cosas que ya no uso. Respondo rápido 📲",
    "Tienda pequeña de electrónica, entregas en todo el país.",
    "Emprendedora. Ropa y accesorios nuevos.",
    "Compro y vendo vehículos con papeles en regla.",
    "Me mudo, vendo todo lo de la casa.",
    "",
]
PAYMENTS = ["Efectivo", "Efectivo, Transferencia", "Efectivo, Transferencia, Tarjeta"]


def _font(size):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _ascii(text):
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def _delete_image_files(field):
    """Borra la imagen original y sus variantes webp (thumb/medium/large)."""
    import os
    if not field:
        return
    base, _ = os.path.splitext(field.path)
    for path in [field.path] + [f"{base}_{size}.webp" for size in ("thumb", "medium", "large")]:
        if os.path.exists(path):
            os.remove(path)


def make_image(title, category_name, color):
    """Imagen 1000x1000 con degradado del color de la categoría y el título."""
    # La fuente por defecto de Pillow no trae tildes: se quitan solo en la imagen.
    title, category_name = _ascii(title), _ascii(category_name)
    w = h = 1000
    img = Image.new("RGB", (w, h), color)
    draw = ImageDraw.Draw(img)
    r, g, b = color
    for y in range(h):
        k = y / h
        draw.line([(0, y), (w, y)], fill=(int(r * (1 - 0.45 * k)), int(g * (1 - 0.45 * k)), int(b * (1 - 0.45 * k))))
    draw.ellipse((620, -180, 1180, 380), fill=(min(r + 40, 255), min(g + 40, 255), min(b + 40, 255)))

    # Sin texto: la tarjeta ya muestra el título. Solo formas suaves.
    rng = random.Random(title)
    for _ in range(3):
        cx, cy, rad = rng.randint(0, w), rng.randint(h // 3, h), rng.randint(140, 320)
        tint = tuple(min(c + rng.randint(10, 50), 255) for c in color)
        draw.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=tint, width=6)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return ContentFile(buf.getvalue())


class Command(BaseCommand):
    help = "Crea categorías, marcas, usuarios ficticios y anuncios de demostración (idempotente)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Borra usuarios demo (y sus anuncios) antes de sembrar.")
        parser.add_argument("--users", type=int, default=12, help="Número de usuarios ficticios (máx 15).")
        parser.add_argument("--no-images", action="store_true", help="No generar imágenes.")
        parser.add_argument("--force", action="store_true", help="Permitir ejecución con DEBUG=False.")
        parser.add_argument("--photos", action="store_true", help="Al terminar, poner fotos reales CC0 (comando demo_photos).")

    def handle(self, *args, **opts):
        if not settings.DEBUG and not opts["force"]:
            raise CommandError("DEBUG=False: esto parece producción. Usa --force si de verdad quieres datos demo aquí.")
        rng = random.Random(42)

        if opts["reset"]:
            qs = User.objects.filter(username__startswith=DEMO_PREFIX)
            listings = Listing.objects.filter(user__in=qs)
            n = listings.count()
            for listing in listings:
                _delete_image_files(listing.image)
                for extra in listing.images.all():
                    _delete_image_files(extra.image)
            qs.delete()
            self.stdout.write(self.style.WARNING(f"Borrados usuarios demo y {n} anuncios."))

        with transaction.atomic():
            cats = self._seed_categories()
            brands = self._seed_brands(cats)
            users = self._seed_users(rng, min(opts["users"], 15))
        self._seed_listings(rng, cats, brands, users, with_images=not opts["no_images"])
        self._seed_conversations(users)
        if opts["photos"] and not opts["no_images"]:
            from django.core.management import call_command
            call_command("demo_photos", stdout=self.stdout)

    # ------------------------------------------------------------------
    def _seed_categories(self):
        created_c = created_s = 0
        for slug, (name, icon, order, _color, subs) in CATEGORIES.items():
            cat, created = Category.objects.get_or_create(
                slug=slug, defaults={"name": name, "icon": icon, "order": order,
                                     "description": f"Anuncios de {name.lower()} en Nicaragua."})
            created_c += created
            for i, (sslug, sname, sicon) in enumerate(subs):
                _, created = Subcategory.objects.get_or_create(
                    slug=sslug, defaults={"category": cat, "name": sname, "icon": sicon, "order": (i + 1) * 10})
                created_s += created
        self.stdout.write(f"Categorías nuevas: {created_c} · subcategorías nuevas: {created_s}")
        return {c.slug: c for c in Category.objects.all()}

    def _seed_brands(self, cats):
        created_b = created_m = 0
        result = {}
        for i, (bname, (cslug, models)) in enumerate(BRANDS.items()):
            brand, created = Brand.objects.get_or_create(
                slug=slugify(bname), defaults={"name": bname, "order": (i + 1) * 10})
            created_b += created
            for mname in models:
                m, created = Model.objects.get_or_create(
                    brand=brand, slug=slugify(mname), defaults={"name": mname, "category": cats.get(cslug)})
                created_m += created
                result[(bname, mname)] = m
            result[bname] = brand
        self.stdout.write(f"Marcas nuevas: {created_b} · modelos nuevos: {created_m}")
        return result

    def _seed_users(self, rng, count):
        cities = list(City.objects.select_related("department").order_by("id"))
        users, created_n = [], 0
        for i in range(count):
            first, last = FIRST_NAMES[i], LAST_NAMES[i]
            username = f"{DEMO_PREFIX}{slugify(first)}{slugify(last)}".replace("-", "")
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"first_name": first, "last_name": last, "email": f"{username}@example.com"})
            if created:
                created_n += 1
                user.set_password(DEMO_PASSWORD)
                user.save()
                profile = user.profile
                city = rng.choice(cities) if cities else None
                profile.bio = rng.choice(BIOS)
                profile.location = f"{city.name}, {city.department.name}" if city else "Managua"
                profile.is_verified = rng.random() < 0.4
                profile.save()
            users.append(user)
        self.stdout.write(f"Usuarios demo nuevos: {created_n} (contraseña: {DEMO_PASSWORD})")
        return users

    def _seed_listings(self, rng, cats, brands, users, with_images):
        cities = list(City.objects.select_related("department"))
        managua = [c for c in cities if c.department.slug == "managua"]
        created_n = 0
        for idx, (cslug, sslug, title, pmin, pmax, cond, bname, mname, year) in enumerate(PRODUCTS):
            cat = cats.get(cslug)
            if not cat:
                self.stdout.write(self.style.WARNING(f"Categoría '{cslug}' no existe, salto: {title}"))
                continue
            user = users[idx % len(users)]
            if Listing.objects.filter(user__username__startswith=DEMO_PREFIX, title=title).exists():
                continue
            # 60% Managua para que el feed se vea realista
            city = rng.choice(managua) if managua and rng.random() < 0.6 else (rng.choice(cities) if cities else None)
            step = 50 if pmax < 10000 else 1000
            price = Decimal(rng.randrange(pmin, pmax + 1, step) if pmax > pmin else pmin)
            negotiable = rng.random() < 0.1
            neg = "negociable" if negotiable else "fijo"
            listing = Listing(
                title=title,
                description=rng.choice(DESCRIPTIONS).format(t=title, neg=neg, neg_cap=f"Precio {neg}"),
                price=price,
                is_negotiable=negotiable,
                category=cat,
                subcategory=Subcategory.objects.filter(slug=sslug).first(),
                condition=cond,
                brand=brands.get(bname) if bname else None,
                model=brands.get((bname, mname)) if mname else None,
                year=year,
                city=city,
                department=city.department if city else None,
                address_text=f"{city.name}, {city.department.name}" if city else "Managua",
                payment_methods=rng.choice(PAYMENTS),
                status=Listing.STATUS_ACTIVE,
                is_featured_paid=rng.random() < 0.12,
                user=user,
            )
            if with_images:
                color = CATEGORIES.get(cslug, (None, None, None, EXTRA_COLORS.get(cslug, (51, 65, 85))))[3]
                listing.image.save(f"demo-{slugify(title)[:60]}.jpg", make_image(title, cat.name, color), save=False)
            listing.save()
            # Fotos extra (0-4) con variaciones de tono, para la galería
            if with_images:
                for n in range(rng.choice([0, 1, 2, 2, 3, 4])):
                    shade = tuple(max(0, min(255, int(ch * (0.75 + 0.12 * n)))) for ch in color)
                    extra = ListingImage(listing=listing)
                    extra.image.save(f"demo-{slugify(title)[:50]}-{n + 2}.jpg",
                                     make_image(f"{title} ({n + 2})", cat.name, shade), save=False)
                    extra.save()
            # Fechas repartidas en los últimos 14 días (created_at es auto_now_add)
            when = timezone.now() - timedelta(minutes=rng.randint(5, 14 * 24 * 60))
            Listing.objects.filter(pk=listing.pk).update(created_at=when, updated_at=when)
            created_n += 1
        total = Listing.objects.filter(user__username__startswith=DEMO_PREFIX).count()
        self.stdout.write(self.style.SUCCESS(f"Anuncios nuevos: {created_n} · total anuncios demo: {total}"))


# Conversaciones de ejemplo: (índice del comprador, guion). Cada línea es
# (quién habla: "b" comprador / "s" vendedor, texto, minutos atrás).
CHATS = [
    [("b", "Hola 👋 ¿todavía está disponible?", 240), ("s", "¡Hola! Sí, está disponible 😊", 236),
     ("b", "¿Cuál es el precio final?", 230), ("s", "Te lo dejo un poco más barato si pasás hoy", 228),
     ("b", "📢 HE HECHO UNA OFERTA: C$ {offer}\n\nNota: ¿Te sirve? Puedo pasar por la tarde", 225),
     ("s", "Trato hecho 🤝 ¿A las 5 en Metrocentro?", 12), ("b", "Perfecto, ahí nos vemos", 9)],
    [("b", "Buenas, ¿hacés entregas a domicilio?", 1500), ("s", "Sí, en Managua el envío es gratis", 1490),
     ("b", "Excelente, ¿me mandás más fotos?", 60)],
    [("b", "Hola, ¿acepta tarjeta?", 4300), ("s", "Solo efectivo o transferencia", 4290),
     ("b", "Ok, gracias. Lo pienso y te aviso", 4200)],
    [("b", "¿Está en buen estado? ¿Tiene garantía?", 30), ("b", "Me interesa bastante", 28)],
]


def _seed_conversations_impl(cmd, users):
    """Crea 4 conversaciones para el primer usuario demo (como vendedor y comprador)."""
    me = users[0]
    if Conversation.objects.filter(participants=me, listing__user__username__startswith=DEMO_PREFIX).exists():
        return
    mine = list(Listing.objects.filter(user=me).exclude(image="")[:2])
    theirs = list(Listing.objects.filter(user__username__startswith=DEMO_PREFIX).exclude(user=me).exclude(image="")[:2])
    plans = [(mine[0], users[1], me), (theirs[0], me, theirs[0].user)] if mine and theirs else []
    if len(mine) > 1:
        plans.append((mine[1], users[2], me))
    if len(theirs) > 1:
        plans.append((theirs[1], users[3], theirs[1].user))
    now = timezone.now()
    for (listing, buyer, seller), script in zip(plans, CHATS):
        conv = Conversation.objects.create(listing=listing)
        conv.participants.add(buyer, seller)
        offer = f"{int((listing.price or 0) * Decimal('0.9')):,}"
        last = None
        for who, text, ago in script:
            sender = buyer if who == "b" else seller
            msg = Message.objects.create(conversation=conv, sender=sender, text=text.format(offer=offer))
            when = now - timedelta(minutes=ago)
            # Leído todo menos los 2 últimos mensajes recibidos por "me" en el 2º y 4º chat
            Message.objects.filter(pk=msg.pk).update(created_at=when, is_read=True)
            last = when
        Conversation.objects.filter(pk=conv.pk).update(updated_at=last)
    # Mensajes sin leer para que se vea el contador
    for conv in Conversation.objects.filter(participants=me):
        tail = list(conv.messages.exclude(sender=me).order_by("-created_at")[:1])
        if tail and (now - tail[0].created_at).total_seconds() < 3600 * 2:
            Message.objects.filter(pk=tail[0].pk).update(is_read=False)
    cmd.stdout.write(f"Conversaciones demo para {me.username}: {Conversation.objects.filter(participants=me).count()}")


Command._seed_conversations = lambda self, users: _seed_conversations_impl(self, users)
