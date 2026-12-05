"""
Agrega subcategorías útiles para Niña y Niño (ropa, calzado, útiles, etc.).

Es idempotente: crea las que faltan y actualiza nombre/icono/orden de las
existentes por slug. No borra subcategorías.

    python manage.py seed_kids_subcategories
"""
from django.core.management.base import BaseCommand
from django.utils.text import slugify

from applications.core.models import Category, Subcategory


DATA = {
    "nina": [
        ("Vestidos y Faldas", "nina-vestidos", "👗", 10),
        ("Blusas y Camisetas", "nina-blusas", "👚", 20),
        ("Pantalones y Shorts", "nina-pantalones-shorts", "👖", 30),
        ("Conjuntos", "nina-conjuntos", "🧥", 40),
        ("Suéteres y Abrigos", "nina-abrigos", "🧶", 50),
        ("Ropa de Baño", "nina-ropa-bano", "🩱", 60),
        ("Zapatos y Sandalias", "nina-zapatos", "👟", 70),
        ("Ropa Interior y Pijamas", "nina-ropa-interior", "🌙", 80),
        ("Uniformes Escolares", "nina-uniformes", "🎒", 90),
        ("Mochilas y Útiles", "nina-mochilas-utiles", "📚", 100),
        ("Accesorios y Joyería", "nina-accesorios", "🎀", 110),
        ("Prensapelos y Lazos", "nina-prensapelos", "🎗️", 120),
        ("Gorras y Sombreros", "nina-gorras-sombreros", "👒", 130),
        ("Calcetines y Medias", "nina-calcetines-medias", "🧦", 140),
        ("Juguetes y Muñecas", "nina-juguetes", "🧸", 150),
        ("Disfraces", "nina-disfraces", "🦄", 160),
        ("Deportes", "nina-deportes", "⚽", 170),
        ("Ropa de Bebé", "nina-bebe", "🍼", 180),
    ],
    "nino": [
        ("Camisas y Polos", "nino-camisas", "👕", 10),
        ("Pantalones y Shorts", "nino-pantalones-shorts", "👖", 20),
        ("Conjuntos", "nino-conjuntos", "🧥", 30),
        ("Suéteres y Abrigos", "nino-abrigos", "🧶", 40),
        ("Ropa de Baño", "nino-ropa-bano", "🩳", 50),
        ("Zapatos y Tenis", "nino-zapatos", "👟", 60),
        ("Ropa Interior y Pijamas", "nino-ropa-interior", "🌙", 70),
        ("Uniformes Escolares", "nino-uniformes", "🎒", 80),
        ("Mochilas y Útiles", "nino-mochilas-utiles", "📚", 90),
        ("Accesorios", "nino-accesorios", "⌚", 100),
        ("Gorras y Sombreros", "nino-gorras-sombreros", "🧢", 110),
        ("Calcetines y Medias", "nino-calcetines-medias", "🧦", 120),
        ("Juguetes y Juegos", "nino-juguetes", "🚗", 130),
        ("Disfraces", "nino-disfraces", "🦸", 140),
        ("Deportes", "nino-deportes", "⚽", 150),
        ("Ropa de Bebé", "nino-bebe", "🍼", 160),
    ],
}


class Command(BaseCommand):
    help = "Crea/actualiza subcategorías completas para Niña y Niño."

    def handle(self, *args, **options):
        created = updated = 0
        for cat_slug, items in DATA.items():
            category = Category.objects.filter(slug=cat_slug).first()
            if not category:
                self.stdout.write(self.style.WARNING(f"· No existe la categoría {cat_slug}"))
                continue
            for name, slug, icon, order in items:
                obj, was_created = Subcategory.objects.get_or_create(
                    slug=slug,
                    defaults={"category": category, "name": name, "icon": icon, "order": order},
                )
                if was_created:
                    created += 1
                    self.stdout.write(f"+ {category.name} / {name}")
                    continue
                changed = []
                for field, value in (("category", category), ("name", name), ("icon", icon), ("order", order)):
                    if getattr(obj, field) != value:
                        setattr(obj, field, value)
                        changed.append(field)
                if changed:
                    obj.save(update_fields=changed)
                    updated += 1
                    self.stdout.write(f"~ {category.name} / {name} ({', '.join(changed)})")
        self.stdout.write(self.style.SUCCESS(
            f"Listo: {created} subcategorías creadas, {updated} actualizadas."
        ))
