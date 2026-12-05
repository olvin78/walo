import json
import re

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from .models import Brand, Category, City, Department, Listing, Model, Story, department_listings_q
from .search import search_listings


class SearchEngineTests(TestCase):
    """Motor de búsqueda P1 — Fase 1 (applications/core/search.py).

    Todavía no está conectado a ningún endpoint de Web ni de App: estos
    tests validan el motor de forma aislada, contra PostgreSQL real
    (unaccent + pg_trgm), tal como se probó manualmente durante la
    auditoría antes de escribir este archivo.
    """

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="buscador_test", password="x")

        category_cache: dict[str, Category] = {}

        def cat(slug):
            if slug not in category_cache:
                category_cache[slug], _ = Category.objects.get_or_create(
                    slug=slug, defaults={"name": slug.capitalize(), "icon": "🔎"},
                )
            return category_cache[slug]

        listings = [
            ("ps5_console", "PS5 Console", cat("videojuegos")),
            ("iphone_15_pro", "iPhone 15 Pro Max 256GB", cat("celulares")),
            ("iphone_13", "iPhone 13 usado buen estado", cat("celulares")),
            ("cafetera_pro", "Cafetera Pro 12 tazas", cat("hogar")),
            ("libros_nuevos", "Libros nuevos colección completa", cat("libros")),
            ("lata_coca_cola", "Lata de Coca Cola coleccionable", cat("otros")),
            ("multiplataforma_15cm", "Multiplataforma 15CM decorativa", cat("otros")),
            ("sofa_gris", "Sofá 3 puestos color gris", cat("hogar")),
            ("sofa_barato", "Sofa cama barato usado", cat("hogar")),
            ("zapatos_baratos", "Zapatos baratos talla 40", cat("moda")),
            ("bicicleta_montana", "Bicicleta de montaña rodado 29", cat("deporte")),
            ("bicicleta_ninos", "Bicicletas para niños rin 20", cat("deporte")),
            ("cabana_montana", "Cabaña en alquiler en la montaña", cat("inmuebles")),
            ("camisa_azul", "Camisa azul talla M", cat("ropa")),
            ("telefono_antiguo", "Teléfono antiguo de colección", cat("celulares")),
        ]
        cls.ids = {}
        for key, title, category in listings:
            listing = Listing.objects.create(
                title=title,
                description="Anuncio de prueba para test_search",
                price=100,
                category=category,
                user=cls.user,
                location="Managua",
                is_active=True,
            )
            cls.ids[key] = listing.id

    def qs(self):
        return Listing.objects.filter(id__in=self.ids.values())

    def titles_for(self, query):
        return set(search_listings(self.qs(), query).values_list("title", flat=True))

    # --- Positivos ---

    def test_ps5_encuentra_ps5_console(self):
        self.assertEqual(self.titles_for("ps5"), {"PS5 Console"})

    def test_playstation_5_encuentra_ps5_console(self):
        self.assertEqual(self.titles_for("playstation 5"), {"PS5 Console"})

    def test_sofa_sin_tilde_encuentra_sofa_con_tilde(self):
        result = self.titles_for("sofa")
        self.assertIn("Sofá 3 puestos color gris", result)

    def test_sofa_con_tilde_encuentra_lo_mismo(self):
        result = self.titles_for("sofá")
        self.assertIn("Sofá 3 puestos color gris", result)

    def test_telefono_sin_tilde_encuentra_telefono_con_tilde(self):
        result = self.titles_for("telefono")
        self.assertIn("Teléfono antiguo de colección", result)

    def test_telefono_con_tilde_encuentra_lo_mismo(self):
        result = self.titles_for("teléfono")
        self.assertIn("Teléfono antiguo de colección", result)

    def test_camisa_singular_encuentra_el_anuncio(self):
        self.assertIn("Camisa azul talla M", self.titles_for("camisa"))

    def test_camisas_plural_comportamiento_coherente(self):
        # Sin stemming manual: el plural no hace match estricto, pero el
        # fallback por trigramas sí lo recupera (comportamiento documentado,
        # no un bug).
        self.assertIn("Camisa azul talla M", self.titles_for("camisas"))

    def test_typo_leve_via_trigram_cuando_es_matematicamente_viable(self):
        # "biciclta montaña" (falta una "e") tiene similitud > 0.45 contra
        # el título real, muy por encima del umbral (0.2) -> debe recuperarse.
        self.assertIn(
            "Bicicleta de montaña rodado 29",
            self.titles_for("biciclta montaña"),
        )

    # --- Negativos (el bug original reportado) ---

    def test_iphone_15_pro_no_devuelve_cafetera_pro(self):
        result = self.titles_for("iphone 15 pro")
        self.assertNotIn("Cafetera Pro 12 tazas", result)

    def test_iphone_15_pro_no_devuelve_libros_nuevos(self):
        result = self.titles_for("iphone 15 pro")
        self.assertNotIn("Libros nuevos colección completa", result)

    def test_iphone_15_pro_no_devuelve_lata_de_coca_cola(self):
        result = self.titles_for("iphone 15 pro")
        self.assertNotIn("Lata de Coca Cola coleccionable", result)

    def test_iphone_15_pro_no_devuelve_multiplataforma_15cm(self):
        result = self.titles_for("iphone 15 pro")
        self.assertNotIn("Multiplataforma 15CM decorativa", result)

    def test_iphone_15_pro_si_encuentra_el_iphone_real(self):
        result = self.titles_for("iphone 15 pro")
        self.assertIn("iPhone 15 Pro Max 256GB", result)

    def test_sofa_barato_no_devuelve_solo_por_barato(self):
        result = self.titles_for("sofa barato")
        self.assertNotIn("Zapatos baratos talla 40", result)
        self.assertNotIn("Sofá 3 puestos color gris", result)  # no tiene "barato"
        self.assertIn("Sofa cama barato usado", result)

    def test_bicicleta_montana_no_devuelve_solo_por_montana(self):
        result = self.titles_for("bicicleta montaña")
        self.assertNotIn("Cabaña en alquiler en la montaña", result)
        self.assertIn("Bicicleta de montaña rodado 29", result)

    # --- Contrato del motor ---

    def test_devuelve_queryset_no_lista(self):
        from django.db.models import QuerySet

        result = search_listings(self.qs(), "iphone")
        self.assertIsInstance(result, QuerySet)

    def test_query_vacia_devuelve_el_queryset_sin_filtrar(self):
        self.assertEqual(search_listings(self.qs(), "").count(), self.qs().count())
        self.assertEqual(search_listings(self.qs(), None).count(), self.qs().count())


class WebSearchIntegrationTests(TestCase):
    """P1 — Fase 2: integración del motor de búsqueda en la Web (home/explore).

    Valida que las vistas `home` y `explore` usan applications/core/search.py
    (en vez de la antigua build_search_query) sin romper filtros existentes
    de categoría/subcategoría/precio/ubicación/orden.
    """

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="web_search_test", password="x")

        cls.cat_celulares = Category.objects.get_or_create(
            slug="celulares", defaults={"name": "Celulares", "icon": "📱"},
        )[0]
        cls.cat_hogar = Category.objects.get_or_create(
            slug="hogar", defaults={"name": "Hogar", "icon": "🏠"},
        )[0]
        cls.cat_videojuegos = Category.objects.get_or_create(
            slug="videojuegos", defaults={"name": "Videojuegos", "icon": "🎮"},
        )[0]
        cls.cat_otros = Category.objects.get_or_create(
            slug="otros", defaults={"name": "Otros", "icon": "🔎"},
        )[0]

        def make(title, category, price, **extra):
            defaults = dict(
                title=title,
                description="Anuncio de prueba para test_web_search",
                price=price,
                category=category,
                user=cls.user,
                location="Managua",
                is_active=True,
            )
            defaults.update(extra)
            return Listing.objects.create(**defaults)

        cls.iphone = make("iPhone 15 Pro Max 256GB", cls.cat_celulares, 900)
        cls.iphone_barato = make("iPhone 15 Pro usado", cls.cat_celulares, 700)
        cls.cafetera = make("Cafetera Pro 12 tazas", cls.cat_hogar, 40)
        cls.libros = make("Libros nuevos colección completa", cls.cat_otros, 10)
        cls.ps5 = make("PS5 Console", cls.cat_videojuegos, 500)
        cls.sofa = make("Sofá 3 puestos color gris", cls.cat_hogar, 300)
        cls.telefono = make("Teléfono antiguo de colección", cls.cat_celulares, 50)
        cls.inactivo = make(
            "iPhone 15 Pro descontinuado", cls.cat_celulares, 1, status="paused",
        )

    # --- Consultas obligatorias de la Fase 2 ---

    def test_explore_iphone_15_pro_no_devuelve_cafetera(self):
        resp = self.client.get(reverse("explore"), {"q": "iphone 15 pro"})
        self.assertEqual(resp.status_code, 200)
        titles = {l.title for l in resp.context["listings"]}
        self.assertIn("iPhone 15 Pro Max 256GB", titles)
        self.assertNotIn("Cafetera Pro 12 tazas", titles)
        self.assertNotIn("Libros nuevos colección completa", titles)

    def test_explore_ps5(self):
        resp = self.client.get(reverse("explore"), {"q": "ps5"})
        titles = {l.title for l in resp.context["listings"]}
        self.assertEqual(titles, {"PS5 Console"})

    def test_explore_playstation_5(self):
        resp = self.client.get(reverse("explore"), {"q": "playstation 5"})
        titles = {l.title for l in resp.context["listings"]}
        self.assertEqual(titles, {"PS5 Console"})

    def test_explore_sofa_sin_tilde(self):
        resp = self.client.get(reverse("explore"), {"q": "sofa"})
        titles = {l.title for l in resp.context["listings"]}
        self.assertIn("Sofá 3 puestos color gris", titles)

    def test_explore_sofa_con_tilde(self):
        resp = self.client.get(reverse("explore"), {"q": "sofá"})
        titles = {l.title for l in resp.context["listings"]}
        self.assertIn("Sofá 3 puestos color gris", titles)

    def test_explore_telefono_sin_tilde(self):
        resp = self.client.get(reverse("explore"), {"q": "telefono"})
        titles = {l.title for l in resp.context["listings"]}
        self.assertIn("Teléfono antiguo de colección", titles)

    def test_explore_telefono_con_tilde(self):
        resp = self.client.get(reverse("explore"), {"q": "teléfono"})
        titles = {l.title for l in resp.context["listings"]}
        self.assertIn("Teléfono antiguo de colección", titles)

    def test_explore_solo_incluye_activos(self):
        resp = self.client.get(reverse("explore"), {"q": "iphone 15 pro"})
        titles = {l.title for l in resp.context["listings"]}
        self.assertNotIn("iPhone 15 Pro descontinuado", titles)

    # --- Sin q: comportamiento sin cambios ---

    def test_explore_sin_q_devuelve_todos_los_activos(self):
        resp = self.client.get(reverse("explore"))
        self.assertEqual(resp.status_code, 200)
        titles = {l.title for l in resp.context["listings"]}
        self.assertNotIn("iPhone 15 Pro descontinuado", titles)  # inactivo, filtrado igual que antes
        self.assertIn("Cafetera Pro 12 tazas", titles)
        self.assertIn("PS5 Console", titles)

    def test_explore_sin_q_orden_por_defecto_es_cronologico(self):
        resp = self.client.get(reverse("explore"))
        listings = list(resp.context["listings"])
        ids = [l.id for l in listings]
        self.assertEqual(ids, sorted(ids, reverse=True))

    # --- Filtros existentes combinados con búsqueda ---

    def test_explore_query_mas_categoria(self):
        resp = self.client.get(
            reverse("explore"), {"q": "iphone 15 pro", "category": "hogar"}
        )
        titles = {l.title for l in resp.context["listings"]}
        self.assertEqual(titles, set())  # el iPhone no es de categoría "hogar"

    def test_explore_query_mas_precio(self):
        resp = self.client.get(
            reverse("explore"),
            {"q": "iphone 15 pro", "min_price": "800"},
        )
        titles = {l.title for l in resp.context["listings"]}
        self.assertIn("iPhone 15 Pro Max 256GB", titles)
        self.assertNotIn("iPhone 15 Pro usado", titles)  # 700 < 800

    def test_explore_query_mas_ubicacion(self):
        resp = self.client.get(
            reverse("explore"), {"q": "iphone 15 pro", "location": "Managua"}
        )
        titles = {l.title for l in resp.context["listings"]}
        self.assertIn("iPhone 15 Pro Max 256GB", titles)

    # --- Ordenación: relevancia por defecto, orden explícito respetado ---

    def test_explore_query_orden_por_defecto_es_relevancia(self):
        resp = self.client.get(reverse("explore"), {"q": "iphone 15 pro"})
        listings = list(resp.context["listings"])
        self.assertTrue(hasattr(listings[0], "relevance_score"))

    def test_explore_query_mas_sort_precio_asc_respeta_orden_explicito(self):
        resp = self.client.get(
            reverse("explore"), {"q": "iphone 15 pro", "sort": "price_asc"}
        )
        listings = list(resp.context["listings"])
        prices = [l.price for l in listings]
        self.assertEqual(prices, sorted(prices))

    def test_explore_query_mas_sort_precio_desc_respeta_orden_explicito(self):
        resp = self.client.get(
            reverse("explore"), {"q": "iphone 15 pro", "sort": "price_desc"}
        )
        listings = list(resp.context["listings"])
        prices = [l.price for l in listings]
        self.assertEqual(prices, sorted(prices, reverse=True))

    def test_explore_desempate_relevancia_created_at_id(self):
        # Ambos iPhone hacen match estricto por título -> mismo relevance_score;
        # el desempate cae a -created_at, -id (el más nuevo primero).
        resp = self.client.get(reverse("explore"), {"q": "iphone 15 pro"})
        listings = list(resp.context["listings"])
        ids = [l.id for l in listings if l.title.startswith("iPhone 15 Pro")]
        self.assertEqual(ids, sorted(ids, reverse=True))

    # --- Home: la búsqueda vive en /explorar/; la home redirige ?q= allí ---

    def test_home_sin_q_muestra_feed(self):
        resp = self.client.get(reverse("home"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("latest", resp.context)
        self.assertLessEqual(len(resp.context["latest"]), 24)

    def test_home_con_q_redirige_a_explorar(self):
        resp = self.client.get(reverse("home"), {"q": "iphone 15 pro"})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp["Location"].startswith(reverse("explore")))
        self.assertIn("q=iphone+15+pro", resp["Location"])

    def test_home_con_q_resultados_relevantes_en_explorar(self):
        resp = self.client.get(reverse("home"), {"q": "iphone 15 pro"}, follow=True)
        titles = {l.title for l in resp.context["listings"]}
        self.assertIn("iPhone 15 Pro Max 256GB", titles)
        self.assertNotIn("Cafetera Pro 12 tazas", titles)


class ListingDataModelTests(TestCase):
    """FASE 2 — Modelo de datos SEO: status/condition/brand/model/year/geo."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="datos_test", password="x")
        cls.cat, _ = Category.objects.get_or_create(slug="celulares", defaults={"name": "Celulares", "icon": "📱"})
        cls.brand = Brand.objects.create(name="Apple", slug="apple")
        cls.model_iphone = Model.objects.create(name="iPhone 15 Pro", slug="iphone-15-pro", brand=cls.brand, category=cls.cat)
        cls.dept, _ = Department.objects.get_or_create(slug="managua", defaults={"name": "Managua"})
        cls.city, _ = City.objects.get_or_create(slug="managua", defaults={"name": "Managua", "department": cls.dept})

    def detail_url(self, listing):
        return reverse("listing_detail", kwargs={"listing_id": listing.pk, "slug": listing.slug})

    def test_is_active_derivado_de_status(self):
        l = Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="Activo", price=100, location="Managua")
        self.assertTrue(l.is_active)
        l.status = Listing.STATUS_PAUSED
        l.save()
        l.refresh_from_db()
        self.assertFalse(l.is_active)
        l.status = Listing.STATUS_SOLD
        l.save()
        l.refresh_from_db()
        self.assertFalse(l.is_active)

    def test_filter_is_active_equivale_a_status_active(self):
        Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="A1", price=100, location="Managua")
        Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="A2", price=100, location="Managua", status=Listing.STATUS_SOLD)
        Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="A3", price=100, location="Managua", status=Listing.STATUS_PAUSED)
        ids_activos = set(Listing.objects.filter(is_active=True).values_list("id", flat=True))
        ids_por_status = set(Listing.objects.filter(status=Listing.STATUS_ACTIVE).values_list("id", flat=True))
        self.assertEqual(ids_activos, ids_por_status)
        self.assertEqual(len(ids_activos), 1)

    def test_location_property_lee_y_escribe_address_text(self):
        l = Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="Loc", price=100, location="Managua")
        self.assertEqual(l.address_text, "Managua")
        self.assertEqual(l.location, "Managua")
        l.location = "Boaco"
        l.save()
        l.refresh_from_db()
        self.assertEqual(l.address_text, "Boaco")
        self.assertEqual(l.location, "Boaco")

    def test_modelo_deriva_brand_y_category(self):
        l = Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="Modelo", price=100, model=self.model_iphone, location="Managua")
        l.refresh_from_db()
        self.assertEqual(l.brand_id, self.brand.id)
        self.assertEqual(l.category_id, self.cat.id)

    def test_city_deriva_department(self):
        l = Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="Geo", price=100, city=self.city, location="Managua")
        l.refresh_from_db()
        self.assertEqual(l.department_id, self.dept.id)

    def test_clean_valida_marca_modelo_y_ano(self):
        other_brand = Brand.objects.create(name="Samsung", slug="samsung")
        l = Listing(user=self.user, category=self.cat, title="Inválido", price=100, brand=other_brand, model=self.model_iphone, location="Managua")
        with self.assertRaises(ValidationError):
            l.full_clean()
        l2 = Listing(user=self.user, category=self.cat, title="Año malo", price=100, year=1900, location="Managua")
        with self.assertRaises(ValidationError):
            l2.full_clean()
        l3 = Listing(user=self.user, category=self.cat, description="Desc", title="Año ok", price=100, year=2024, location="Managua")
        l3.full_clean()

    def test_unique_brand_model(self):
        with self.assertRaises(Exception):
            Model.objects.create(name="iPhone 15 Pro", brand=self.brand, category=self.cat)

    def test_department_listings_q(self):
        dept_boaco, _ = Department.objects.get_or_create(slug="boaco", defaults={"name": "Boaco"})
        Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="Dept Managua", price=100, department=self.dept, location="Managua")
        Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="Sin dept", price=100, department=None, location="Managua, Nicaragua")
        Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="Boaco", price=100, department=None, location="Boaco")
        titles = set(Listing.objects.filter(department_listings_q(self.dept)).values_list("title", flat=True))
        self.assertIn("Dept Managua", titles)
        self.assertIn("Sin dept", titles)
        self.assertNotIn("Boaco", titles)

    def test_sold_listing_200_noindex_y_badge(self):
        l = Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="Vendido", price=100, location="Managua", status=Listing.STATUS_SOLD)
        resp = self.client.get(self.detail_url(l))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        self.assertIn('name="robots" content="noindex, follow"', content)
        self.assertIn(">Vendido<", content)

    def test_paused_404_anomimo_y_200_dueno(self):
        l = Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="Pausado", price=100, location="Managua", status=Listing.STATUS_PAUSED)
        self.assertEqual(self.client.get(self.detail_url(l)).status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.detail_url(l)).status_code, 200)

    def test_json_ld_availability_condition_brand(self):
        l = Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="JSONLD", price=100, location="Managua", condition=Listing.CONDITION_NEW, brand=self.brand, model=self.model_iphone)
        self.client.force_login(self.user)
        content = self.client.get(self.detail_url(l)).content.decode()
        self.assertIn("https://schema.org/InStock", content)
        self.assertIn("https://schema.org/NewCondition", content)
        self.assertIn('"@type": "Brand"', content)
        self.assertIn("Apple", content)
        l.status = Listing.STATUS_SOLD
        l.save()
        content = self.client.get(self.detail_url(l)).content.decode()
        self.assertIn("https://schema.org/SoldOut", content)
        l2 = Listing.objects.create(user=self.user, category=self.cat, description="Desc", title="Min", price=100, location="Managua")
        content = self.client.get(self.detail_url(l2)).content.decode()
        self.assertNotIn("itemCondition", content)
        self.assertNotIn('"@type": "Brand"', content)

    def _product_json_ld(self, content):
        """Extrae y parsea el bloque JSON-LD @type=Product de un HTML de anuncio."""
        blocks = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', content, re.S,
        )
        for block in blocks:
            data = json.loads(block)
            if data.get("@type") == "Product":
                return data
        raise AssertionError("No se encontró un bloque JSON-LD @type=Product")

    def test_json_ld_price_no_usa_coma_decimal(self):
        """El precio del Offer debe ser JSON válido con punto decimal (schema.org
        Number), nunca la coma que produce la localización es-NI de Django."""
        l = Listing.objects.create(
            user=self.user, category=self.cat, description="Desc",
            title="Precio con miles", price="280000.00", location="Managua",
        )
        content = self.client.get(self.detail_url(l)).content.decode()
        product = self._product_json_ld(content)
        price = product["offers"]["price"]
        self.assertNotIn(",", price)
        self.assertEqual(float(price), 280000.00)

        # El precio visible al usuario (fuera del JSON-LD) se muestra con
        # separador de miles y sin decimales.
        self.assertIn('<b>C$ 280,000</b>', content)


class UserProfilePublicTests(TestCase):
    """El perfil de vendedor es una página pública (landing SEO de vendedor):
    accesible sin sesión, indexable, sin datos privados (teléfono/email)."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="vendedor_publico", password="x")

    def test_perfil_accesible_sin_login(self):
        resp = self.client.get(reverse("user_profile", kwargs={"username": self.user.username}))
        self.assertEqual(resp.status_code, 200)

    def test_perfil_robots_index_follow(self):
        content = self.client.get(
            reverse("user_profile", kwargs={"username": self.user.username})
        ).content.decode()
        self.assertIn('name="robots" content="index, follow"', content)

    def test_perfil_canonical_autoreferenciado(self):
        from django.conf import settings

        path = reverse("user_profile", kwargs={"username": self.user.username})
        content = self.client.get(path).content.decode()
        expected = f'{settings.PUBLIC_BASE_URL.rstrip("/")}{path}'
        self.assertIn(f'href="{expected}"', content)

    def test_perfil_no_expone_telefono_ni_email(self):
        self.user.email = "correo-privado@example.com"
        self.user.save()
        self.user.profile.phone = "+505 8888 0000"
        self.user.profile.save()
        content = self.client.get(
            reverse("user_profile", kwargs={"username": self.user.username})
        ).content.decode()
        self.assertNotIn("correo-privado@example.com", content)
        self.assertNotIn("+505 8888 0000", content)


class SitemapProfileCoverageTests(TestCase):
    """Regresión: ProfileSitemap debía listar Profile en vez de User, y por
    tanto se saltaba usuarios reales e indexables cuya fila Profile no se
    hubiera creado (p. ej. inserción que evita la señal post_save, como
    bulk_create). La fuente de verdad de "tiene página indexable" es User
    (is_active, sin prefijo "_"), no la existencia de Profile."""

    @classmethod
    def setUpTestData(cls):
        cls.normal_user = User.objects.create_user(username="con_profile", password="x")
        # bulk_create no llama a save() -> no dispara post_save -> sin Profile.
        cls.orphan_user = User.objects.bulk_create([
            User(username="sin_profile_huerfano", is_active=True)
        ])[0]
        cls.system_user = User.objects.create_user(username="_sistema_interno", password="x")
        cls.inactive_user = User.objects.create_user(username="usuario_inactivo", password="x", is_active=False)

    def test_usuario_sin_fila_profile_no_tiene_profile_persistido(self):
        from .models import Profile
        self.assertFalse(Profile.objects.filter(user=self.orphan_user).exists())

    def test_profile_sitemap_incluye_usuarios_sin_fila_profile(self):
        from .sitemaps import ProfileSitemap

        usernames = {u.username for u in ProfileSitemap().items()}
        self.assertIn("sin_profile_huerfano", usernames)
        self.assertIn("con_profile", usernames)

    def test_profile_sitemap_excluye_sistema_e_inactivos(self):
        from .sitemaps import ProfileSitemap

        usernames = {u.username for u in ProfileSitemap().items()}
        self.assertNotIn("_sistema_interno", usernames)
        self.assertNotIn("usuario_inactivo", usernames)

    def test_indexables_reales_menos_sitemap_es_cero(self):
        """URLs de perfil indexables reales - URLs de perfil en el sitemap = 0."""
        from .sitemaps import ProfileSitemap

        indexables_reales = set(
            User.objects.filter(is_active=True).exclude(username__startswith="_")
            .values_list("username", flat=True)
        )
        en_sitemap = {u.username for u in ProfileSitemap().items()}
        self.assertEqual(indexables_reales - en_sitemap, set())
        self.assertEqual(len(indexables_reales), len(en_sitemap))

    def test_sitemap_xml_renderiza_sin_error_para_usuario_huerfano(self):
        resp = self.client.get(reverse("sitemap"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn(f"/perfil/{self.orphan_user.username}/", resp.content.decode())

    def test_perfil_huerfano_es_accesible_y_coincide_con_location_del_sitemap(self):
        resp = self.client.get(reverse("user_profile", kwargs={"username": self.orphan_user.username}))
        self.assertEqual(resp.status_code, 200)


class StoryUploadTests(TestCase):
    """Historias: solo se acepta música de la biblioteca propia."""

    def setUp(self):
        self.user = User.objects.create_user(username="hist_test", password="x")
        self.client.force_login(self.user)

    def _image(self):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        buf = io.BytesIO()
        Image.new("RGB", (108, 192), "#22c55e").save(buf, "JPEG")
        return SimpleUploadedFile("h.jpg", buf.getvalue(), content_type="image/jpeg")

    def test_musica_externa_se_descarta(self):
        resp = self.client.post(reverse("upload_story"), {
            "image": self._image(), "audio_url": "https://example.com/rastreo.mp3", "audio_start": "5",
        })
        self.assertEqual(resp.status_code, 200)
        story = Story.objects.get(user=self.user)
        self.assertEqual(story.audio_url, "")
        self.assertEqual(story.audio_start, 0)

    def test_sin_imagen_se_rechaza(self):
        resp = self.client.post(reverse("upload_story"), {"audio_url": ""})
        self.assertEqual(resp.status_code, 400)


class ChatWhatsAppTests(TestCase):
    """Eliminar chat/mensajes, editar y reaccionar (reglas estilo WhatsApp)."""

    def setUp(self):
        from .models import Conversation, Message
        self.a = User.objects.create_user(username="chat_a", password="x")
        self.b = User.objects.create_user(username="chat_b", password="x")
        self.conv = Conversation.objects.create()
        self.conv.participants.add(self.a, self.b)
        self.m1 = Message.objects.create(conversation=self.conv, sender=self.a, text="hola")
        self.m2 = Message.objects.create(conversation=self.conv, sender=self.b, text="qué tal", reply_to=self.m1)
        self.client.force_login(self.a)

    def _age(self, msg, **delta):
        import datetime
        from django.utils import timezone
        type(msg).objects.filter(pk=msg.pk).update(created_at=timezone.now() - datetime.timedelta(**delta))

    def test_eliminar_chat_es_solo_para_mi(self):
        resp = self.client.post(reverse("delete_chat", args=[self.conv.id]))
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn(self.conv.id, [c.id for c in self.client.get(reverse("inbox")).context["conversations"]])
        self.client.force_login(self.b)
        self.assertIn(self.conv.id, [c.id for c in self.client.get(reverse("inbox")).context["conversations"]])

    def test_eliminar_chat_requiere_post(self):
        self.assertEqual(self.client.get(reverse("delete_chat", args=[self.conv.id])).status_code, 405)

    def test_eliminar_para_todos_dentro_y_fuera_de_plazo(self):
        ok = self.client.post(reverse("delete_message"), {"scope": "everyone", "message_ids": str(self.m1.id)})
        self.assertEqual(ok.status_code, 200)
        from .models import Message
        m3 = Message.objects.create(conversation=self.conv, sender=self.a, text="viejo")
        self._age(m3, hours=49)
        late = self.client.post(reverse("delete_message"), {"scope": "everyone", "message_ids": str(m3.id)})
        self.assertEqual(late.status_code, 403)
        self.assertFalse(Message.objects.get(pk=m3.pk).is_deleted)

    def test_no_se_puede_eliminar_para_todos_un_mensaje_ajeno(self):
        resp = self.client.post(reverse("delete_message"), {"scope": "everyone", "message_ids": str(self.m2.id)})
        self.assertEqual(resp.status_code, 403)

    def test_editar_en_plazo_y_fuera_de_plazo(self):
        resp = self.client.post(reverse("edit_message"), {"message_id": self.m1.id, "text": "hola editado"})
        self.assertEqual(resp.status_code, 200)
        self.m1.refresh_from_db()
        self.assertEqual(self.m1.text, "hola editado")
        self.assertIsNotNone(self.m1.edited_at)
        self._age(self.m1, minutes=16)
        late = self.client.post(reverse("edit_message"), {"message_id": self.m1.id, "text": "tarde"})
        self.assertEqual(late.status_code, 403)

    def test_no_se_edita_un_mensaje_ajeno(self):
        resp = self.client.post(reverse("edit_message"), {"message_id": self.m2.id, "text": "hack"})
        self.assertEqual(resp.status_code, 403)

    def test_reaccionar_cambiar_y_quitar(self):
        url = reverse("react_message")
        r = self.client.post(url, {"message_id": self.m2.id, "emoji": "❤️"}).json()
        self.assertEqual(r["reactions"], [["❤️", 1, True]])
        r = self.client.post(url, {"message_id": self.m2.id, "emoji": "😂"}).json()
        self.assertEqual(r["reactions"], [["😂", 1, True]])
        r = self.client.post(url, {"message_id": self.m2.id, "emoji": "😂"}).json()
        self.assertEqual(r["reactions"], [])
        bad = self.client.post(url, {"message_id": self.m2.id, "emoji": "<b>"})
        self.assertEqual(bad.status_code, 400)

    def test_eliminado_para_todos_pierde_cita_y_reacciones(self):
        from .models import MessageReaction
        self.client.force_login(self.b)
        MessageReaction.objects.create(message=self.m2, user=self.a, emoji="👍")
        self.client.post(reverse("delete_message"), {"scope": "everyone", "message_ids": str(self.m2.id)})
        self.m2.refresh_from_db()
        self.assertTrue(self.m2.is_deleted)
        self.assertIsNone(self.m2.reply_to)
        self.assertFalse(self.m2.reactions.exists())


class ReportAndProfileTests(TestCase):
    """Reportes de anuncios/perfiles, seguir y calificar."""

    def setUp(self):
        from .models import Category, Listing
        self.a = User.objects.create_user(username="rep_a", password="x")
        self.b = User.objects.create_user(username="rep_b", password="x")
        cat = Category.objects.create(name="Cat", slug="cat-rep", icon="📦")
        self.listing = Listing.objects.create(user=self.b, title="Algo", description="d", price=10, category=cat)
        self.client.force_login(self.a)

    def post(self, **data):
        return self.client.post(reverse("report_content"), data)

    def test_reportar_anuncio_y_no_duplicar(self):
        from .models import ListingReport
        self.assertEqual(self.post(kind="listing", target=self.listing.id, reason="fraud").status_code, 200)
        r = self.post(kind="listing", target=self.listing.id, reason="spam", description="repetido")
        self.assertTrue(r.json()["updated"])
        self.assertEqual(ListingReport.objects.count(), 1)
        self.assertEqual(ListingReport.objects.get().reason, "spam")

    def test_no_se_reporta_lo_propio(self):
        self.client.force_login(self.b)
        self.assertEqual(self.post(kind="listing", target=self.listing.id, reason="fraud").status_code, 400)
        self.assertEqual(self.post(kind="profile", target="rep_b", reason="fraud").status_code, 400)

    def test_reportar_perfil_y_validaciones(self):
        from .models import ProfileReport
        self.assertEqual(self.post(kind="profile", target="rep_b", reason="inventado").status_code, 400)
        self.assertEqual(self.post(kind="profile", target="rep_b", reason="other", description="corto").status_code, 400)
        self.assertEqual(self.post(kind="profile", target="rep_b", reason="other", description="Me insultó por el chat").status_code, 200)
        self.assertEqual(ProfileReport.objects.get().reporter, self.a)

    def test_limite_diario(self):
        from .views import REPORT_DAILY_LIMIT
        from .models import ProfileReport
        for _ in range(REPORT_DAILY_LIMIT):
            ProfileReport.objects.create(reported_user=self.b, reporter=self.a, reason="spam", status="reviewed")
        self.assertEqual(self.post(kind="profile", target="rep_b", reason="fraud").status_code, 429)

    def test_seguir_solo_por_post(self):
        url = reverse("toggle_follow", args=["rep_b"])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertTrue(self.client.post(url).json()["following"])

    def test_calificar_valida_estrellas(self):
        from .models import Conversation, Message
        url = reverse("rate_profile", args=["rep_b"])
        self.assertEqual(self.client.post(url, {"rating": 9}).status_code, 400)
        c = Conversation.objects.create(listing=self.listing)
        c.participants.add(self.a, self.b)
        Message.objects.create(conversation=c, sender=self.a, text="Hola")
        Message.objects.create(conversation=c, sender=self.b, text="Hola")
        self.assertEqual(self.client.post(url, {"rating": 4, "comment": "Bien"}).json()["status"], "success")

    def test_perfil_no_muestra_telefono(self):
        self.b.profile.phone = "88887777"
        self.b.profile.save()
        resp = self.client.get(reverse("user_profile", args=["rep_b"]))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "88887777")


class MyListingsTests(TestCase):
    def setUp(self):
        from .models import Category, Listing
        self.a = User.objects.create_user(username="ml_a", password="x")
        self.b = User.objects.create_user(username="ml_b", password="x")
        cat = Category.objects.create(name="Cat", slug="cat-ml", icon="📦")
        self.l = Listing.objects.create(user=self.a, title="Silla", description="d", price=10, category=cat)
        self.client.force_login(self.a)

    def test_panel_carga_con_consejos(self):
        r = self.client.get(reverse("my_listings"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Silla")
        self.assertContains(r, "Agregá al menos una foto")

    def test_cambiar_estado(self):
        url = reverse("listing_set_status", args=[self.l.id])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"status": "sold"}).json()["status"], "sold")
        self.l.refresh_from_db()
        self.assertFalse(self.l.is_active)
        self.assertEqual(self.client.post(url, {"status": "expired"}).status_code, 400)

    def test_no_se_cambia_estado_ajeno(self):
        self.client.force_login(self.b)
        self.assertEqual(self.client.post(reverse("listing_set_status", args=[self.l.id]), {"status": "paused"}).status_code, 404)


class SettingsPageTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user(username="cfg_u", password="x")
        self.client.force_login(self.u)

    def test_guardar_datos_y_quedarse_en_configuracion(self):
        r = self.client.post(reverse("edit_profile"), {
            "first_name": " Ana ", "last_name": "Ruiz", "bio": "x" * 900,
            "phone": "8888-7777<script>", "location": "Masaya", "latitude": "12,01", "longitude": "-86.07",
            "section": "perfil",
        })
        self.assertRedirects(r, reverse("edit_profile") + "#perfil", fetch_redirect_response=False)
        self.u.refresh_from_db()
        self.assertEqual(self.u.get_full_name(), "Ana Ruiz")
        self.assertEqual(len(self.u.profile.bio), 500)
        self.assertEqual(self.u.profile.phone, "88887777")
        self.assertEqual(float(self.u.profile.latitude), 12.01)

    def test_rechaza_archivo_que_no_es_imagen(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        fake = SimpleUploadedFile("a.jpg", b"no soy una imagen", content_type="image/jpeg")
        self.client.post(reverse("edit_profile"), {"avatar": fake, "first_name": "Ana"})
        self.u.refresh_from_db()
        self.assertFalse(self.u.profile.avatar)
        self.assertEqual(self.u.first_name, "")

    def test_verificacion_valida_la_foto(self):
        url = reverse("verify_profile")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"image": "data:image/png;base64,AAAA"}).status_code, 400)
        self.assertEqual(self.client.post(url, {"image": "hola"}).status_code, 400)


class ExploreV2Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from .models import Category, Department, City
        cls.u = User.objects.create_user(username="ex_u", password="x")
        cls.cat = Category.objects.create(name="Cosas", slug="cosas-ex", icon="📦")
        dep = Department.objects.create(name="Depto Test", slug="depto-test")
        cls.city = City.objects.create(name="Ciudad Test", slug="ciudad-test", department=dep)
        for i in range(30):
            Listing.objects.create(user=cls.u, title=f"Silla {i}", description="d", price=100 + i, category=cls.cat,
                                   condition="new" if i % 2 else "used", city=cls.city if i < 5 else None)

    def test_paginacion_y_cargar_mas(self):
        r = self.client.get(reverse("explore"))
        self.assertEqual(len(r.context["listings"]), 24)
        self.assertEqual(r.context["total"], 30)
        d = self.client.get(reverse("explore"), {"page": 2, "partial": 1}).json()
        self.assertFalse(d["has_next"])
        self.assertEqual(d["shown"], 30)
        self.assertEqual(d["html"].count('class="hx-card"'), 6)

    def test_filtros_nuevos(self):
        g = lambda **kw: self.client.get(reverse("explore"), kw).context["total"]
        self.assertEqual(g(condition="new"), 15)
        self.assertEqual(g(dept="depto-test"), 5)
        self.assertEqual(g(min_price="125", max_price="abc"), 5)
        self.assertEqual(g(min_price="129", max_price="100"), 30)  # invertidos se corrigen

    def test_pastillas_de_filtros(self):
        r = self.client.get(reverse("explore"), {"condition": "used", "category": "cosas-ex"})
        labels = [l for l, _ in r.context["active_filters"]]
        self.assertIn("Usado", labels)
        self.assertEqual(r.context["filters_count"], 1)

    def test_sugerencias(self):
        d = self.client.get(reverse("explore_suggest"), {"q": "sil"}).json()
        self.assertTrue(d["listings"])
        self.assertEqual(self.client.get(reverse("explore_suggest"), {"q": "s"}).json()["listings"], [])


class ListingDetailV2Tests(TestCase):
    def setUp(self):
        from .models import Category
        self.seller = User.objects.create_user(username="ld_s", password="x")
        self.buyer = User.objects.create_user(username="ld_b", password="x")
        cat = Category.objects.create(name="Cat", slug="cat-ld", icon="📦")
        self.l = Listing.objects.create(user=self.seller, title="Bici roja", description="d", price=10000, category=cat)

    def test_visitante_ve_ofertas_sugeridas_y_preguntas(self):
        self.client.force_login(self.buyer)
        r = self.client.get(self.l.get_absolute_url())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["offer_options"], [9500, 9000, 8500])
        self.assertContains(r, "Escribir al vendedor")
        self.assertNotContains(r, "Es tu anuncio")

    def test_dueno_ve_su_panel(self):
        self.client.force_login(self.seller)
        r = self.client.get(self.l.get_absolute_url())
        self.assertContains(r, "Es tu anuncio")
        self.assertNotContains(r, "Escribir al vendedor")

    def test_pregunta_rapida_llega_al_chat(self):
        self.client.force_login(self.buyer)
        r = self.client.get(reverse("start_chat", args=[self.l.id]), {"msg": "¿Sigue disponible?"})
        self.assertIn("msg=", r["Location"])
        chat = self.client.get(r["Location"])
        self.assertContains(chat, 'value="¿Sigue disponible?"')


from unittest import mock as _mock
from django.test import override_settings as _override


class CreditsTests(TestCase):
    """Fichas ✦: saldo, compras, impulsos y webhooks."""

    def setUp(self):
        from .models import Category, SystemPaymentSetting
        s = SystemPaymentSetting.get_solo(); s.enabled = True; s.save()
        self.u = User.objects.create_user(username="cr_u", password="x")
        self.other = User.objects.create_user(username="cr_o", password="x")
        cat = Category.objects.create(name="Cat", slug="cat-cr", icon="📦")
        self.l = Listing.objects.create(user=self.u, title="Moto", description="d", price=1000, category=cat)
        self.client.force_login(self.u)

    def test_impulso_sin_fichas_responde_402_y_no_cobra(self):
        from . import credits
        r = self.client.post(reverse("boost_listing", args=[self.l.id]), {"option": "feat3"})
        self.assertEqual(r.status_code, 402)
        self.assertEqual(r.json()["missing"], 3)
        self.assertEqual(credits.balance(self.u), 0)

    def test_impulso_destacado_descuenta_y_activa(self):
        from . import credits
        credits.grant(self.u, 10, "admin", "test")
        r = self.client.post(reverse("boost_listing", args=[self.l.id]), {"option": "feat3"})
        self.assertTrue(r.json()["ok"])
        self.l.refresh_from_db()
        self.assertTrue(self.l.is_featured_paid)
        self.assertEqual(credits.balance(self.u), 7)
        # extender suma tiempo en lugar de reemplazarlo
        first_end = self.l.featured_until
        self.client.post(reverse("boost_listing", args=[self.l.id]), {"option": "feat1"})
        self.l.refresh_from_db()
        self.assertGreater(self.l.featured_until, first_end)

    def test_no_se_impulsa_anuncio_ajeno(self):
        from . import credits
        credits.grant(self.other, 10, "admin")
        self.client.force_login(self.other)
        self.assertEqual(self.client.post(reverse("boost_listing", args=[self.l.id]), {"option": "bump"}).status_code, 404)

    def test_toda_opcion_incluye_borde_dorado(self):
        from . import credits
        credits.grant(self.u, 20, "admin")
        for code in ("bump", "urgent3", "home1"):
            Listing.objects.filter(pk=self.l.pk).update(is_featured_paid=False, featured_until=None)
            self.client.post(reverse("boost_listing", args=[self.l.id]), {"option": code})
            self.l.refresh_from_db()
            self.assertTrue(self.l.is_featured_paid, code)

    def test_destacado_vencido_se_apaga(self):
        from django.utils import timezone
        from . import credits
        Listing.objects.filter(pk=self.l.pk).update(is_featured_paid=True, featured_until=timezone.now() - timezone.timedelta(minutes=1))
        credits.expire_boosts(force=True)
        self.l.refresh_from_db()
        self.assertFalse(self.l.is_featured_paid)

    def test_compra_se_acredita_una_sola_vez(self):
        from . import credits
        start = credits.balance(self.u)  # incluye el regalo de bienvenida
        p = credits.create_purchase(self.u, "p15", "manual")
        self.assertTrue(credits.fulfill_purchase(p.pk))
        self.assertFalse(credits.fulfill_purchase(p.pk))
        self.assertEqual(credits.balance(self.u) - start, 33)  # primera compra: 15×2 + 3
        credits.refund_purchase(p)
        self.assertEqual(credits.balance(self.u), start)

    def test_primera_compra_doble_solo_una_vez(self):
        from . import credits
        a = credits.create_purchase(self.u, "p5", "manual")
        b = credits.create_purchase(self.u, "p5", "manual")  # dos pedidos pendientes a la vez
        credits.fulfill_purchase(a.pk)
        credits.fulfill_purchase(b.pk)
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual(sorted([a.credits, b.credits]), [5, 10])

    def test_regalo_al_registrarse(self):
        from . import credits
        with self.captureOnCommitCallbacks(execute=True):
            nuevo = User.objects.create_user(username="cr_nuevo", password="x")
        self.assertEqual(credits.balance(nuevo), credits.SIGNUP_BONUS)

    def test_precio_lo_decide_el_servidor(self):
        r = self.client.post(reverse("credits_buy"), {"pack": "inventado", "provider": "manual"})
        self.assertEqual(r.status_code, 302)
        from .models import CreditPurchase
        self.assertFalse(CreditPurchase.objects.exists())

    @_override(STRIPE_SECRET_KEY="sk_test", STRIPE_WEBHOOK_SECRET="whsec_test")
    def test_vuelta_de_stripe_verifica_importe(self):
        from . import credits
        p = credits.create_purchase(self.u, "p5", "stripe")
        bad = {"payment_status": "paid", "metadata": {"purchase_id": str(p.pk)}, "amount_total": 1, "currency": "usd"}
        with _mock.patch("applications.core.stripe_client.retrieve_checkout_session", return_value=bad):
            self.client.get(reverse("credits_stripe_return"), {"p": p.pk, "session_id": "cs_1"})
        self.assertEqual(credits.balance(self.u), 0)
        good = dict(bad, amount_total=99, payment_intent="pi_1")
        with _mock.patch("applications.core.stripe_client.retrieve_checkout_session", return_value=good):
            self.client.get(reverse("credits_stripe_return"), {"p": p.pk, "session_id": "cs_1"})
        self.assertEqual(credits.balance(self.u), 10)

    @_override(STRIPE_WEBHOOK_SECRET="whsec_test")
    def test_webhook_stripe_firma(self):
        import hashlib, hmac, json, time
        from . import credits
        p = credits.create_purchase(self.u, "p5", "manual")
        p.provider = "stripe"; p.save()
        body = json.dumps({"type": "checkout.session.completed", "data": {"object": {
            "mode": "payment", "payment_status": "paid", "amount_total": 99, "id": "cs_9",
            "payment_intent": "pi_9", "metadata": {"purchase_id": str(p.pk)}}}}).encode()
        r = self.client.post(reverse("stripe_webhook"), body, content_type="application/json", HTTP_STRIPE_SIGNATURE="t=1,v1=falsa")
        self.assertEqual(r.status_code, 400)
        t = int(time.time())
        sig = hmac.new(b"whsec_test", f"{t}.".encode() + body, hashlib.sha256).hexdigest()
        r = self.client.post(reverse("stripe_webhook"), body, content_type="application/json", HTTP_STRIPE_SIGNATURE=f"t={t},v1={sig}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(credits.balance(self.u), 10)
        # el mismo evento repetido no vuelve a sumar
        self.client.post(reverse("stripe_webhook"), body, content_type="application/json", HTTP_STRIPE_SIGNATURE=f"t={t},v1={sig}")
        self.assertEqual(credits.balance(self.u), 10)

    def test_publicar_ya_no_destaca_gratis(self):
        from .models import Category
        r = self.client.get(reverse("create_listing"))
        self.assertNotContains(r, "setPublishMode('promoted'")

    def test_regalo_al_verificar(self):
        from . import credits
        with self.captureOnCommitCallbacks(execute=True):
            self.u.profile.is_verified = True
            self.u.profile.save()
        self.assertEqual(credits.balance(self.u), credits.WELCOME_BONUS)
        with self.captureOnCommitCallbacks(execute=True):
            self.u.profile.is_verified = False; self.u.profile.save()
            self.u.profile.is_verified = True; self.u.profile.save()
        self.assertEqual(credits.balance(self.u), credits.WELCOME_BONUS)


class BankTransferTests(TestCase):
    def setUp(self):
        from .models import SystemPaymentSetting
        s = SystemPaymentSetting.get_solo(); s.enabled = True; s.save()
        self.u = User.objects.create_user(username="bt_u", password="x")
        self.client.force_login(self.u)

    def _png(self):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        buf = io.BytesIO(); Image.new("RGB", (4, 4)).save(buf, "PNG")
        return SimpleUploadedFile("c.png", buf.getvalue(), content_type="image/png")

    def test_comprobante_y_confirmacion_del_admin(self):
        from . import credits
        from .models import CreditPurchase
        start = credits.balance(self.u)
        self.client.post(reverse("credits_buy"), {"pack": "p5", "provider": "manual"})
        p = CreditPurchase.objects.get(user=self.u)
        # archivo falso: rechazado
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.post(reverse("credits_order", args=[p.pk]), {"proof": SimpleUploadedFile("x.png", b"nada")})
        p.refresh_from_db(); self.assertFalse(p.proof)
        self.client.post(reverse("credits_order", args=[p.pk]), {"proof": self._png(), "note": "ref 1"})
        p.refresh_from_db(); self.assertTrue(p.proof); self.assertEqual(p.status, "pending")
        self.assertEqual(credits.balance(self.u), start)  # subir comprobante NO suma fichas
        # el admin confirma desde la acción del listado
        admin_user = User.objects.create_superuser("bt_admin", "a@a.com", "x")
        self.client.force_login(admin_user)
        self.client.post(reverse("admin:core_creditpurchase_changelist"),
                         {"action": "confirm_manual_payment", "_selected_action": [p.pk]})
        p.refresh_from_db()
        self.assertEqual(p.status, "paid")
        self.assertEqual(credits.balance(self.u), start + 10)  # primera compra: doble
        self.assertEqual(self.client.get(reverse("payment_proof", args=[p.pk])).status_code, 200)


class AdminBoostTests(TestCase):
    def setUp(self):
        from .models import Category, SystemPaymentSetting
        s = SystemPaymentSetting.get_solo(); s.enabled = True; s.save()
        self.owner = User.objects.create_user(username="ab_owner", password="x")
        cat = Category.objects.create(name="Cat", slug="cat-ab", icon="📦")
        self.l = Listing.objects.create(user=self.owner, title="Silla", description="d", price=10, category=cat)
        self.admin = User.objects.create_superuser("ab_admin", "a@a.com", "x")

    def test_admin_impulsa_con_fichas_del_dueno_o_cortesia(self):
        from . import credits
        credits.grant(self.owner, 4, "admin")
        self.client.force_login(self.admin)
        url = reverse("admin:core_listing_boost")
        self.client.post(url, {"ids": self.l.pk, "option": "feat3", "pay": "owner", "apply": "1"})
        self.assertEqual(credits.balance(self.owner), 1)
        self.client.post(url, {"ids": self.l.pk, "option": "feat7", "pay": "free", "apply": "1"})
        self.assertEqual(credits.balance(self.owner), 1)
        self.l.refresh_from_db()
        self.assertTrue(self.l.is_featured_paid)

    def test_usuario_comun_no_puede_regalar_impulsos(self):
        from . import credits
        with self.assertRaises(credits.CreditError):
            credits.apply_boost(self.owner, self.l, "feat3", admin=self.owner, free=True)
        self.client.force_login(self.owner)
        r = self.client.post(reverse("admin:core_listing_boost"), {"ids": self.l.pk, "option": "feat3", "pay": "free", "apply": "1"})
        self.assertEqual(r.status_code, 302)  # el admin lo manda al login
        self.l.refresh_from_db()
        self.assertFalse(self.l.is_featured_paid)


class MessageRetentionTests(TestCase):
    """Los mensajes borrados/editados desaparecen para los usuarios pero se
    conserva una copia interna 12 meses (requerimientos de autoridades)."""

    def setUp(self):
        from .models import Conversation, Message
        self.a = User.objects.create_user(username="rt_a", password="x")
        self.b = User.objects.create_user(username="rt_b", password="x")
        self.c = Conversation.objects.create()
        self.c.participants.add(self.a, self.b)
        self.m = Message.objects.create(conversation=self.c, sender=self.a, text="Pasame el dinero por adelantado")
        self.client.force_login(self.a)

    def test_borrar_para_todos_conserva_copia(self):
        from .models import RetainedMessage
        r = self.client.post(reverse("delete_message"), {"message_ids": str(self.m.id), "scope": "everyone"})
        self.assertEqual(r.status_code, 200)
        self.m.refresh_from_db()
        self.assertTrue(self.m.is_deleted)
        self.assertEqual(self.m.text, "")
        kept = RetainedMessage.objects.get(original_id=self.m.id)
        self.assertEqual(kept.text, "Pasame el dinero por adelantado")
        self.assertIn("rt_b", kept.participants)

    def test_editar_conserva_version_anterior(self):
        from .models import RetainedMessage
        self.client.post(reverse("edit_message"), {"message_id": self.m.id, "text": "Hola"})
        self.assertEqual(RetainedMessage.objects.get(original_id=self.m.id, reason="edited").text, "Pasame el dinero por adelantado")

    def test_purga_tras_el_plazo(self):
        from django.core.management import call_command
        from django.utils import timezone
        from .models import RetainedMessage
        RetainedMessage.keep(self.m, "deleted")
        RetainedMessage.objects.update(purge_after=timezone.now() - timezone.timedelta(days=1))
        call_command("purge_retained_messages")
        self.assertFalse(RetainedMessage.objects.exists())

    def test_solo_superusuario_ve_las_copias(self):
        staff = User.objects.create_user(username="rt_staff", password="x", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get("/admin/core/retainedmessage/").status_code, 403)


class ViewsReviewsAlertsTests(TestCase):
    def setUp(self):
        from .models import Category, Conversation, Message
        self.seller = User.objects.create_user(username="vr_s", password="x")
        self.buyer = User.objects.create_user(username="vr_b", password="x")
        self.cat = Category.objects.create(name="Tel", slug="tel-vr", icon="📱")
        self.l = Listing.objects.create(user=self.seller, title="iPhone 12 negro", description="d", price=9000, category=self.cat)
        self.Conversation, self.Message = Conversation, Message

    # ---- vistas
    def test_vista_unica_por_dia_y_no_cuenta_el_dueno(self):
        url = reverse("record_listing_view", args=[self.l.id])
        self.client.force_login(self.buyer)
        self.client.post(url); self.client.post(url)
        self.client.force_login(self.seller)
        self.client.post(url)
        self.client.logout()
        self.client.post(url, HTTP_USER_AGENT="Googlebot/2.1")
        self.l.refresh_from_db()
        self.assertEqual(self.l.views_count, 1)

    # ---- valoraciones verificadas
    def test_solo_opina_quien_chateo_de_verdad(self):
        url = reverse("rate_profile", args=["vr_s"])
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.post(url, {"rating": 5}).status_code, 403)
        c = self.Conversation.objects.create(listing=self.l); c.participants.add(self.seller, self.buyer)
        self.Message.objects.create(conversation=c, sender=self.buyer, text="Hola")
        self.assertEqual(self.client.post(url, {"rating": 5}).status_code, 403)  # el vendedor aún no respondió
        self.Message.objects.create(conversation=c, sender=self.seller, text="Hola, sí")
        r = self.client.post(url, {"rating": 4, "comment": "Bien"})
        self.assertEqual(r.json()["status"], "success")
        self.seller.profile.refresh_from_db()
        self.assertEqual(float(self.seller.profile.rating), 4.0)
        self.assertEqual(self.seller.profile.reviews_count, 1)
        from .models import ProfileReview
        self.assertTrue(ProfileReview.objects.get().is_verified)

    def test_sin_opiniones_no_hay_estrellas(self):
        self.assertEqual(self.seller.profile.reviews_count, 0)
        r = self.client.get(reverse("explore"))
        self.assertNotContains(r, 'class="hx-rating"')

    # ---- alertas y notificaciones
    def test_alerta_avisa_cuando_publican_algo_que_coincide(self):
        from .models import Notification, SavedSearch
        self.client.force_login(self.buyer)
        r = self.client.post(reverse("alert_create"), {"q": "iphone", "max_price": "10000", "page": "3"})
        self.assertTrue(r.json()["ok"])
        self.assertEqual(SavedSearch.objects.get().params, "q=iphone&max_price=10000")
        with self.captureOnCommitCallbacks(execute=True):
            Listing.objects.create(user=self.seller, title="iPhone 11 rojo", description="d", price=8000, category=self.cat)
            Listing.objects.create(user=self.seller, title="iPhone 14 Pro", description="d", price=30000, category=self.cat)  # muy caro
            Listing.objects.create(user=self.seller, title="Licuadora", description="d", price=500, category=self.cat)
        notes = Notification.objects.filter(user=self.buyer, notification_type="alert")
        self.assertEqual(notes.count(), 1)
        self.assertIn("iPhone 11", notes.get().title)

    def test_bajada_de_precio_avisa_a_favoritos(self):
        from .models import Notification
        self.l.favorites.add(self.buyer)
        with self.captureOnCommitCallbacks(execute=True):
            self.l.price = 7500
            self.l.save()
        n = Notification.objects.get(user=self.buyer, notification_type="price_drop")
        self.assertIn("C$ 7,500", n.body)

    def test_campana_y_pagina_de_notificaciones(self):
        from .models import Notification
        Notification.objects.create(user=self.buyer, notification_type="alert", title="🔔 Nuevo", body="x", url="/explorar/")
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(reverse("notifications_feed")).json()["unread"], 1)
        self.client.get(reverse("notifications"))
        self.assertEqual(self.client.get(reverse("notifications_feed")).json()["unread"], 0)


class ReservedListingTests(TestCase):
    def setUp(self):
        from .models import Category
        self.s = User.objects.create_user(username="rs_s", password="x")
        self.b = User.objects.create_user(username="rs_b", password="x")
        cat = Category.objects.create(name="C", slug="c-rs", icon="📦")
        self.l = Listing.objects.create(user=self.s, title="Bici", description="d", price=100, category=cat)
        self.url = reverse("listing_set_status", args=[self.l.id])
        self.client.force_login(self.s)

    def test_reservado_sigue_visible_con_etiqueta(self):
        self.assertTrue(self.client.post(self.url, {"status": "reserved"}).json()["reserved"])
        self.client.logout()
        r = self.client.get(reverse("explore"))
        self.assertContains(r, "🤝 Reservado")
        self.assertEqual(self.client.get(reverse("explore"), {"hide_reserved": "1"}).context["total"], 0)

    def test_quitar_reserva_avisa_a_favoritos_y_vender_la_quita(self):
        from .models import Notification
        self.l.favorites.add(self.b)
        self.client.post(self.url, {"status": "reserved"})
        self.client.post(self.url, {"status": "available"})
        self.assertTrue(Notification.objects.filter(user=self.b, notification_type="available").exists())
        self.client.post(self.url, {"status": "reserved"})
        self.client.post(self.url, {"status": "sold"})
        self.l.refresh_from_db()
        self.assertFalse(self.l.is_reserved)
        self.assertEqual(self.client.post(self.url, {"status": "reserved"}).status_code, 400)  # vendido no se reserva


class PriceWatchTests(TestCase):
    def setUp(self):
        from .models import Category
        self.s = User.objects.create_user(username="pw_s", password="x")
        self.b = User.objects.create_user(username="pw_b", password="x")
        cat = Category.objects.create(name="C", slug="c-pw", icon="📦")
        self.l = Listing.objects.create(user=self.s, title="Moto", description="d", price=50000, category=cat)
        self.client.force_login(self.b)

    def _drop(self, price):
        with self.captureOnCommitCallbacks(execute=True):
            self.l.price = price
            self.l.save()

    def test_precio_objetivo(self):
        from .models import Notification
        url = reverse("price_watch_set", args=[self.l.id])
        self.assertEqual(self.client.post(url, {"target": "60000"}).status_code, 400)  # mayor que el actual
        self.assertTrue(self.client.post(url, {"target": "45000"}).json()["ok"])
        self._drop(48000)  # baja, pero no llega al objetivo
        self.assertFalse(Notification.objects.filter(user=self.b).exists())
        self._drop(44000)
        n = Notification.objects.get(user=self.b, notification_type="price_drop")
        self.assertIn("Llegó a tu precio", n.body)

    def test_cualquier_bajada_y_sin_duplicar_con_favoritos(self):
        from .models import Notification
        self.client.post(reverse("price_watch_set", args=[self.l.id]), {"target": ""})
        self.l.favorites.add(self.b)
        self._drop(49000)
        self.assertEqual(Notification.objects.filter(user=self.b, notification_type="price_drop").count(), 1)

    def test_avisa_si_se_cancela_la_reserva(self):
        from .models import Notification
        self.client.post(reverse("price_watch_set", args=[self.l.id]))
        self.client.force_login(self.s)
        url = reverse("listing_set_status", args=[self.l.id])
        self.client.post(url, {"status": "reserved"})
        self.client.post(url, {"status": "available"})
        self.assertTrue(Notification.objects.filter(user=self.b, notification_type="available").exists())

    def test_no_se_vigila_el_propio_anuncio(self):
        self.client.force_login(self.s)
        self.assertEqual(self.client.post(reverse("price_watch_set", args=[self.l.id])).status_code, 400)


class UsernameCheckTests(TestCase):
    def test_libre_ocupado_y_sugerencias(self):
        User.objects.create_user(username="maria_ni_test", password="x")
        url = reverse("username_check")
        d = self.client.get(url, {"u": "Maria_Ni_Test"}).json()
        self.assertEqual(d["status"], "taken")
        self.assertTrue(d["suggestions"])
        for s in d["suggestions"]:
            self.assertFalse(User.objects.filter(username__iexact=s).exists())
        self.assertEqual(self.client.get(url, {"u": "alguien_nuevo_123"}).json()["status"], "free")
        self.assertEqual(self.client.get(url, {"u": "María López"}).json()["status"], "invalid")
        self.assertEqual(self.client.get(url, {"u": "admin"}).json()["status"], "taken")

    def test_registro_rechaza_usuario_con_espacios(self):
        r = self.client.post(reverse("account_signup"), {"email": "x1@ejemplo.com", "username": "con espacios",
                                                          "password1": "Igualo2026!x", "password2": "Igualo2026!x"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(email="x1@ejemplo.com").exists())


class AccountDeletionTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        from .models import Category
        cache.clear()
        self.u = User.objects.create_user(username="borrame", email="borrame@ejemplo.com", password="Clave123!x", first_name="Ana")
        self.other = User.objects.create_user(username="otro_user", password="x")
        cat = Category.objects.create(name="C", slug="c-del", icon="📦")
        self.l = Listing.objects.create(user=self.u, title="Silla", description="d", price=100, category=cat)
        Listing.objects.create(user=self.other, title="Mesa", description="d", price=100, category=cat).favorites.add(self.u)
        from .models import CreditTransaction
        self.tx = CreditTransaction.objects.create(user=self.u, amount=5, kind="purchase", description="Compra")
        self.client.force_login(self.u)
        self.url = reverse("account_delete")

    def _code(self, **data):
        data = data or {"password": "Clave123!x", "confirm": "ELIMINAR"}
        r = self.client.post(reverse("account_delete_code"), data)
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual((len(d["code"]), d["expires_in"]), (6, 30))
        return d["code"]

    def test_el_codigo_caduca(self):
        from unittest import mock
        import time as _t
        code = self._code()
        with mock.patch("applications.core.views_account.time.time", return_value=_t.time() + 40):
            self.client.post(self.url, {"password": "Clave123!x", "confirm": "ELIMINAR", "code": code})
        self.u.refresh_from_db()
        self.assertTrue(self.u.is_active)

    def test_sin_codigo_o_con_codigo_malo_no_borra(self):
        self.client.post(self.url, {"password": "Clave123!x", "confirm": "ELIMINAR"})
        self._code()
        self.client.post(self.url, {"password": "Clave123!x", "confirm": "ELIMINAR", "code": "000000"})
        self.u.refresh_from_db()
        self.assertTrue(self.u.is_active)
        self.assertTrue(Listing.objects.filter(pk=self.l.pk).exists())

    def test_contraseña_incorrecta_no_da_codigo(self):
        r = self.client.post(reverse("account_delete_code"), {"password": "mala", "confirm": "ELIMINAR"})
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("code", r.json())

    def test_demasiados_intentos_invalida_el_codigo(self):
        code = self._code()
        for _ in range(5):
            self.client.post(self.url, {"password": "Clave123!x", "confirm": "ELIMINAR", "code": "999999" if code != "999999" else "888888"})
        self.client.post(self.url, {"password": "Clave123!x", "confirm": "ELIMINAR", "code": code})
        self.u.refresh_from_db()
        self.assertTrue(self.u.is_active)  # ni con el código bueno: hay que pedir otro

    def test_elimina_y_anonimiza(self):
        from .models import CreditTransaction
        from .templatetags.home_tags import display_name
        code = self._code()
        r = self.client.post(self.url, {"password": "Clave123!x", "confirm": "eliminar", "code": code})
        self.assertRedirects(r, reverse("home"), fetch_redirect_response=False)
        self.u.refresh_from_db()
        self.assertFalse(self.u.is_active)
        self.assertEqual(self.u.username, f"eliminado_{self.u.pk}")
        self.assertEqual((self.u.email, self.u.first_name), ("", ""))
        self.assertFalse(self.u.has_usable_password())
        self.assertFalse(Listing.objects.filter(pk=self.l.pk).exists())
        self.assertFalse(self.u.favorite_listings.exists())
        self.assertTrue(CreditTransaction.objects.filter(pk=self.tx.pk).exists())  # la ley obliga a conservar pagos
        self.assertEqual(display_name(self.u), "Usuario eliminado")
        self.assertFalse(self.client.login(username="borrame", password="Clave123!x"))
        self.assertEqual(self.client.get(reverse("user_profile", args=[self.u.username])).status_code, 404)

    def test_cuenta_de_redes_sociales_confirma_con_codigo(self):
        self.u.set_unusable_password(); self.u.save()
        self.client.force_login(self.u)
        code = self._code(confirm="ELIMINAR")
        self.client.post(self.url, {"confirm": "ELIMINAR", "code": code})
        self.u.refresh_from_db()
        self.assertFalse(self.u.is_active)

    def test_api_eliminar_cuenta(self):
        from rest_framework.test import APIClient
        api = APIClient(); api.force_authenticate(self.u)
        self.assertEqual(api.post("/api/v1/account/delete/", {"password": "Clave123!x"}).status_code, 400)
        r = api.post("/api/v1/account/delete/", {"password": "Clave123!x", "confirm": "ELIMINAR"})
        self.assertEqual(r.status_code, 202)
        code = r.json()["code"]
        self.assertEqual(api.post("/api/v1/account/delete/", {"password": "Clave123!x", "confirm": "ELIMINAR", "code": code}).status_code, 200)
        self.u.refresh_from_db()
        self.assertFalse(self.u.is_active)
