"""Completa el catálogo: corrige nombres, agrega subcategorías y categorías nuevas.
Idempotente: se puede ejecutar varias veces sin duplicar nada.

    python manage.py complete_categories
"""
from django.core.management.base import BaseCommand
from django.utils.text import slugify

from applications.core.models import Category, Subcategory

RENAME = {"nino": "Niño", "nina": "Niña", "jardineria": "Jardinería"}

# slug de categoría -> [(icono, nombre, palabras clave)]
NEW_SUBS = {
    "nino": [
        ("✏️", "Útiles escolares", "cuadernos lápices colores borrador regla escuela"),
        ("🥪", "Loncheras y botellas", "lonchera termo pachón botella escuela"),
        ("🚲", "Bicicletas y patinetas", "bicicleta patineta scooter patines"),
        ("📘", "Libros escolares", "libros texto escuela primaria"),
    ],
    "nina": [
        ("✏️", "Útiles escolares", "cuadernos lápices colores borrador regla escuela"),
        ("🥪", "Loncheras y botellas", "lonchera termo pachón botella escuela"),
        ("🚲", "Bicicletas y patinetas", "bicicleta patineta scooter patines"),
        ("📘", "Libros escolares", "libros texto escuela primaria"),
    ],
    "electronica": [
        ("📷", "Cámaras y fotografía", "cámara lente trípode gopro"),
        ("⌚", "Relojes inteligentes", "smartwatch apple watch galaxy watch banda"),
        ("🎧", "Audífonos y bocinas", "audífonos parlante bocina airpods jbl"),
        ("🖨️", "Impresoras y oficina", "impresora tinta escáner"),
        ("🔌", "Componentes y redes", "router memoria ram disco ssd tarjeta"),
    ],
    "vehiculos": [
        ("🚚", "Camiones y buses", "camión bus microbus"),
        ("🛞", "Llantas y rines", "llantas rines aros neumáticos"),
        ("🧰", "Accesorios para vehículos", "radio alarma polarizado cubreasientos"),
        ("🚤", "Lanchas y botes", "lancha bote panga motor fuera de borda"),
    ],
    "hogar": [
        ("🛏️", "Camas y colchones", "cama colchón litera cuna"),
        ("💡", "Iluminación", "lámpara bombillo luces"),
        ("🛁", "Baño", "toallas cortina baño espejo"),
        ("🧺", "Limpieza y lavandería", "escoba trapeador plancha"),
        ("❄️", "Aires y abanicos", "aire acondicionado abanico ventilador"),
    ],
    "moda": [
        ("🏃", "Ropa deportiva", "licra short deportivo camiseta deportiva"),
        ("🕶️", "Lentes y gafas", "lentes de sol gafas"),
        ("🧢", "Gorras y accesorios", "gorra cinturón billetera"),
        ("🎒", "Mochilas", "mochila bolso de viaje"),
    ],
    "inmuebles": [
        ("🏢", "Apartamentos", "apartamento depa"),
        ("🌾", "Fincas y quintas", "finca quinta hacienda"),
        ("🛏️", "Cuartos en alquiler", "cuarto habitación estudiante"),
        ("🏬", "Oficinas y bodegas", "oficina bodega"),
    ],
    "deportes": [
        ("🚴", "Ciclismo", "bicicleta casco ciclismo"),
        ("🏀", "Baloncesto", "balón basket aro"),
        ("🥊", "Boxeo y artes marciales", "guantes boxeo karate"),
        ("🎣", "Pesca", "caña de pescar anzuelos carrete"),
        ("🏊", "Natación y playa", "natación lentes de natación tabla surf"),
    ],
    "jardineria": [
        ("🌱", "Plantas y semillas", "plantas semillas árboles frutales"),
        ("🪴", "Macetas y jardineras", "macetas maceteros jardinera"),
        ("🧤", "Herramientas de jardín", "pala rastrillo tijera podadora"),
        ("🐛", "Control de plagas", "insecticida fumigadora"),
    ],
    "libros": [
        ("🦸", "Cómics y manga", "cómic manga historieta"),
        ("🎓", "Libros universitarios", "universidad medicina ingeniería derecho"),
        ("🌟", "Autoayuda y desarrollo personal", "autoayuda superación"),
        ("🙏", "Religión y espiritualidad", "biblia religión"),
    ],
}

# Categorías nuevas: (slug, icono, nombre, orden, [(icono, subcategoría, palabras clave)])
NEW_CATEGORIES = [
    ("bebes", "👶", "Bebés", 15, [
        ("🍼", "Coches y cargadores", "coche cargador portabebé"),
        ("🛏️", "Cunas y corrales", "cuna corral moisés"),
        ("🚗", "Sillas para carro", "silla carro bebé"),
        ("🧸", "Juguetes para bebé", "sonajero gimnasio estimulación"),
        ("👶", "Ropa de bebé", "mameluco pañalero recién nacido"),
        ("🍽️", "Alimentación", "pacha extractor silla de comer"),
    ]),
    ("musica", "🎸", "Música", 60, [
        ("🎸", "Guitarras y bajos", "guitarra bajo acústica eléctrica"),
        ("🎹", "Teclados y pianos", "teclado piano"),
        ("🥁", "Baterías y percusión", "batería percusión"),
        ("🎤", "Audio y DJ", "consola micrófono amplificador dj"),
        ("🎺", "Instrumentos de viento", "trompeta saxofón flauta"),
    ]),
    ("salud-belleza", "💄", "Salud y belleza", 55, [
        ("💄", "Maquillaje", "maquillaje labial base"),
        ("🧴", "Cuidado de la piel", "crema protector solar"),
        ("🌸", "Perfumes", "perfume colonia"),
        ("💇", "Cuidado del cabello", "plancha secadora champú"),
        ("🩺", "Equipo médico", "tensiómetro glucómetro silla de ruedas"),
    ]),
    ("servicios", "🛠️", "Servicios", 70, [
        ("🔧", "Reparaciones", "técnico electricista fontanero reparación"),
        ("🧹", "Limpieza", "limpieza casas oficinas"),
        ("🚚", "Mudanzas y fletes", "mudanza flete acarreo"),
        ("🎉", "Eventos", "decoración fiestas catering fotógrafo"),
        ("💅", "Belleza a domicilio", "uñas maquillaje peinado"),
        ("💻", "Diseño y tecnología", "diseño web páginas redes sociales"),
    ]),
]


class Command(BaseCommand):
    help = "Corrige nombres y agrega subcategorías y categorías que faltan (sin duplicar)."

    def _sub(self, cat, icon, name, keywords, order):
        slug = f"{cat.slug}-{slugify(name)}"[:50]
        sub, created = Subcategory.objects.get_or_create(
            slug=slug, defaults={"category": cat, "name": name, "icon": icon, "keywords": keywords, "order": order})
        if not created and sub.category_id == cat.id and not sub.keywords:
            sub.keywords = keywords
            sub.save(update_fields=["keywords"])
        return created

    def handle(self, *args, **opts):
        renamed = 0
        for slug, name in RENAME.items():
            renamed += Category.objects.filter(slug=slug).exclude(name=name).update(name=name)
        subs_new = cats_new = 0
        for slug, items in NEW_SUBS.items():
            cat = Category.objects.filter(slug=slug).first()
            if not cat:
                continue
            base = cat.subcategories.count()
            for i, (icon, name, kw) in enumerate(items):
                if cat.subcategories.filter(name__iexact=name).exists():
                    continue
                subs_new += self._sub(cat, icon, name, kw, (base + i + 1) * 10)
        for slug, icon, name, order, items in NEW_CATEGORIES:
            cat, created = Category.objects.get_or_create(slug=slug, defaults={"name": name, "icon": icon, "order": order})
            cats_new += created
            for i, (sicon, sname, kw) in enumerate(items):
                if cat.subcategories.filter(name__iexact=sname).exists():
                    continue
                subs_new += self._sub(cat, sicon, sname, kw, (i + 1) * 10)
        self.stdout.write(self.style.SUCCESS(
            f"Nombres corregidos: {renamed} · categorías nuevas: {cats_new} · subcategorías nuevas: {subs_new}"))
