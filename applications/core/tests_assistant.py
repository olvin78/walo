import json
from unittest import mock

import anthropic
import httpx2
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from . import assistant, assistant_guide
from .models import Category, Listing
from .search import search_any


def api_reply(data, stop_reason="end_turn"):
    return httpx2.Response(200, json={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": json.dumps(data)}], "stop_reason": stop_reason,
        "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
    })


@override_settings(ANTHROPIC_API_KEY="", GROQ_API_KEY="", PUBLIC_BASE_URL="http://testserver", SECURE_SSL_REDIRECT=False)
class AssistantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = User.objects.create_user(username="ia_vendedor", password="x")
        cat, _ = Category.objects.get_or_create(slug="electronica", defaults={"name": "Electrónica", "icon": "📱"})

        def make(title, price, **kw):
            return Listing.objects.create(title=title, description="En buen estado", price=price, category=cat, user=user, **kw)
        cls.cheap = make("Teléfono Samsung A15", 5000, condition="used")
        cls.dear = make("Celular iPhone 15", 30000, condition="new")
        cls.sold = make("Celular vendido", 3000, status=Listing.STATUS_SOLD)
        cls.sofa = make("Sofá gris", 4000)

    def setUp(self):
        cache.clear()
        self.sent = []

    def ask(self, message, **extra):
        return self.client.post(reverse("assistant"), json.dumps({"message": message, **extra}), content_type="application/json")

    def fake_api(self, *replies):
        replies = iter(replies)

        def handler(request):
            self.sent.append(json.loads(request.content))
            return next(replies)
        client = anthropic.Anthropic(api_key="x", max_retries=0, http_client=anthropic.DefaultHttpxClient(
            transport=httpx2.MockTransport(handler)))
        return mock.patch.object(assistant, "_client", return_value=client)

    def filters(self, **kw):
        return {"tipo": "buscar", "terminos": ["celular"], "categoria": None, "precio_min": None, "precio_max": None,
                "condicion": None, "departamento": None, "orden": None, "respuesta": None, "consulta": None, **kw}

    def shown(self, url):
        """Ids que de verdad enseña Explorar con los filtros devueltos."""
        cache.clear()  # una página cacheada no trae context
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        return [l.id for l in page.context["listings"]]

    def test_reglas_entiende_plural_sinonimo_y_precio(self):
        d = self.ask("Busco celulares por menos de 8 mil").json()
        self.assertEqual(d["mode"], "basic")
        self.assertIn("max_price=8000", d["url"])
        self.assertEqual(self.shown(d["url"]), [self.cheap.id])

    def test_reglas_afina_lo_anterior(self):
        d = self.ask("pero mas baratas sabes", history=["busco un celular"]).json()
        self.assertEqual(self.shown(d["url"]), [self.cheap.id, self.dear.id])
        d = self.ask("ahora solo nuevos", history=["busco un celular", "más baratos"]).json()
        self.assertEqual(self.shown(d["url"]), [self.dear.id])
        d = self.ask("un sofá", history=["celular hasta 100"]).json()
        self.assertEqual(self.shown(d["url"]), [self.sofa.id])

    def test_sin_nada_que_buscar_pregunta(self):
        for history in ([], ["busco un celular"]):
            d = self.ask("hola", history=history).json()
            self.assertNotIn("url", d)
            self.assertTrue(d["message"])

    def test_responde_como_chat(self):
        d = self.ask("celular usado hasta 8 mil").json()
        self.assertEqual((d["message"], d["count"]), ("Encontré 1 anuncio de celular en estado usado hasta C$ 8,000.", 1))
        self.assertIn("¡Con gusto!", self.ask("muchas gracias", history=["celular"]).json()["message"])
        self.assertTrue(self.ask("hola").json()["message"].startswith("¡Hola!"))

    def test_ideas_se_convierten_en_productos(self):
        f = assistant.parse_basic("un regalo para un niño hasta 2 mil")
        self.assertIn("juguete", f.terminos)
        self.assertEqual(f.precio_max, 2000)
        self.assertEqual(assistant.parse_basic("laptop para estudiar").terminos[0], "laptop")

    def test_charla_no_se_busca_como_producto(self):
        for text in ("que tal?", "como estas?", "como etsas?", "gracias", "quien sos", "ok"):
            d = self.ask(text, history=["celular"]).json()
            self.assertNotIn("url", d, text)
            self.assertNotIn("no hay anuncios", d["message"], text)

    def wiki(self, *pages):
        pages = [{"index": i, "title": t, "extract": x, "fullurl": f"https://es.wikipedia.org/wiki/{t}"} for i, (t, x) in enumerate(pages)]
        return mock.patch.object(assistant.requests, "get", return_value=mock.Mock(**{"json.return_value": {"query": {"pages": pages}}}))

    def test_preguntas_se_contestan_con_wikipedia(self):
        with self.wiki(("Departamento de Boaco", "Boaco es un departamento."),
                       ("Boaco", "Boaco (del náhuatl (sic)) es un municipio. Tiene ríos. Se encuentra en Nicaragua, a 88 km de Managua.")) as get:
            for text in ("sabes done esta boaco?", "¿Dónde queda Boaco?"):
                d = self.ask(text, history=["celular"]).json()
                self.assertEqual(d, {"mode": "basic", "message": "Boaco: se encuentra en Nicaragua, a 88 km de Managua.",
                                     "source": "https://es.wikipedia.org/wiki/Boaco", "source_label": "Wikipedia"})
            self.assertEqual(get.call_count, 1)  # la segunda sale de la caché
            d = self.ask("mas baratas", history=["celular", "donde queda boaco"]).json()
            self.assertEqual(self.shown(d["url"]), [self.cheap.id, self.dear.id])  # la pregunta no filtra
            self.assertIn("url", self.ask("donde esta el sofá").json())  # hay anuncios: es un producto
            self.assertNotIn("source", self.ask("donde esta mi anuncio").json())
            self.assertIn("anuncios de Nicaragua", self.ask("que es igualo?").json()["message"])
            self.assertEqual(get.call_count, 1)
        with self.wiki(("Nicaragua", "Nicaragua es un país de América.")):
            for text in ("sabes de nicaragua", "contame algo sobre nicaragua", "conoces nicaragua?"):
                self.assertEqual(self.ask(text).json()["message"], "Nicaragua es un país de América.", text)
        with self.wiki(("Camará", "Camará es un distrito.")) as get:
            self.assertIn("no hay anuncios", self.ask("camara de fotos").json()["message"])  # producto, no pregunta
            get.assert_not_called()
        with mock.patch.object(assistant.requests, "get", side_effect=assistant.requests.ConnectionError()), \
                self.assertLogs("applications.core.assistant", "WARNING"):
            self.assertIn("No encontré", self.ask("quien es ruben dario").json()["message"])

    @override_settings(ANTHROPIC_API_KEY="x")
    def test_ia_busca_en_internet_y_cita(self):
        found = {"id": "msg_2", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": "end_turn",
                 "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}, "content": [
                     {"type": "text", "text": "Voy a buscarlo."},
                     {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {"query": "clima"}},
                     {"type": "web_search_tool_result", "tool_use_id": "s1", "content": []},
                     {"type": "text", "text": "Hoy llueve.", "citations": [{
                         "type": "web_search_result_location", "url": "https://clima.example/ni", "title": "Clima", "encrypted_index": "x", "cited_text": "llueve"}]}]}
        ask_web = api_reply(self.filters(tipo="charla", terminos=[], consulta="clima Managua hoy"))
        with self.fake_api(ask_web, httpx2.Response(200, json=found)):
            d = self.ask("va a llover hoy?").json()
        self.assertEqual(d, {"mode": "ai", "message": "Hoy llueve.", "source": "https://clima.example/ni", "source_label": "Clima"})
        self.assertEqual(self.sent[1]["tools"][0]["name"], "web_search")

    def test_sabe_de_la_app(self):
        for text, expected in (("como publico un anuncio?", "«Publicar»"), ("¿Cómo elimino mi cuenta?", "Cuenta y seguridad"), ("hacen envios a leon?", "no hace envíos"),
                               ("cuanto cuestan las fichas", "fichas"), ("como evito una estafa", "adelantado"), ("puedo vender un perro", "animales")):
            d = self.ask(text, history=["celular"]).json()
            self.assertIn(expected, d["message"], text)
            self.assertNotIn("url", d, text)
        self.assertEqual(self.ask("como publico algo").json()["url_alt"], reverse("create_listing"))
        for start, name, _ in assistant_guide.LINKS:  # cada botón va con una respuesta y una página que existen
            self.assertTrue(any(reply.startswith(start) for _, reply in assistant_guide.guide()), start)
            self.assertTrue(reverse(name))
        for product in ("celular", "un sofá barato", "telefono samsung"):
            self.assertIn("url", self.ask(product).json(), product)

    @override_settings(GROQ_API_KEY="x")
    def test_ia_gratis_filtra_conversa_y_consulta_wikipedia(self):
        def reply(content):
            return mock.Mock(**{"json.return_value": {"choices": [{"message": {"content": content}}]}})
        talk = json.dumps(self.filters(tipo="charla", terminos=[], respuesta="Queda en el centro.", consulta="Boaco"))
        with mock.patch.object(assistant.requests, "post", side_effect=[reply(json.dumps(self.filters(precio_max=8000))), reply(talk), reply("A 88 km de Managua.")]) as post:
            d = self.ask("un celular barato").json()
            self.assertEqual((d["mode"], self.shown(d["url"])), ("ai", [self.cheap.id]))
            sent = post.call_args.kwargs["json"]
            schema = sent["response_format"]["json_schema"]["schema"]
            self.assertFalse(schema["additionalProperties"])  # lo exige el modo estricto, igual que todo obligatorio
            self.assertCountEqual(schema["required"], schema["properties"])
            self.assertIn("«Eliminar cuenta»", sent["messages"][0]["content"])
            with self.wiki(("Boaco", "Boaco es un municipio.")):
                d = self.ask("a cuanto queda boaco?").json()
            self.assertEqual(d, {"mode": "ai", "message": "A 88 km de Managua.", "source": "https://es.wikipedia.org/wiki/Boaco", "source_label": "Wikipedia"})
        limit = mock.Mock(**{"raise_for_status.side_effect": assistant.requests.HTTPError("429")})
        with mock.patch.object(assistant.requests, "post", return_value=limit), self.assertLogs("applications.core.views_assistant", "WARNING"):
            self.assertEqual(self.ask("sofá").json()["mode"], "basic")

    def test_entiende_faltas_de_ortografia(self):
        d = self.ask("celualres baratos").json()
        self.assertEqual(self.shown(d["url"]), [self.cheap.id, self.dear.id])

    def test_busca_desde_el_inicio_de_palabra(self):
        self.assertFalse(search_any(Listing.objects.all(), ["fono"]).exists())  # no está dentro de «Teléfono»
        self.assertTrue(search_any(Listing.objects.all(), ["telefono"]).exists())

    def test_sin_resultados_ofrece_ampliar(self):
        d = self.ask("celular hasta 100").json()
        self.assertNotIn("url", d)
        self.assertCountEqual(self.shown(d["url_alt"]), [self.cheap.id, self.dear.id])

    def test_entrada_invalida(self):
        self.assertEqual(self.ask("  ").status_code, 400)
        self.assertEqual(self.ask("x" * 301).status_code, 400)
        r = self.client.post(reverse("assistant"), "[1]", content_type="application/json")
        self.assertEqual(r.status_code, 400)

    @override_settings(ANTHROPIC_API_KEY="x")
    def test_ia_aplica_filtros_e_ignora_valores_inventados(self):
        reply = self.filters(terminos=["celular", "sofá"], categoria="no-existe", departamento="Narnia", precio_max=9000, orden="price_asc")
        with self.fake_api(api_reply(reply)):
            d = self.ask("algo barato", history=["hola", 3]).json()
        self.assertEqual(d["mode"], "ai")
        self.assertEqual(self.shown(d["url"]), [self.sofa.id, self.cheap.id])
        sent = self.sent[0]
        self.assertEqual(sent["output_config"]["effort"], "low")
        self.assertEqual(sent["output_config"]["format"]["type"], "json_schema")
        self.assertEqual(sent["fallbacks"], "default")

    @override_settings(ANTHROPIC_API_KEY="x")
    def test_ia_conversa_y_recuerda(self):
        history = [{"role": "assistant", "text": "¡Hola!"}, {"role": "user", "text": "hola"}, {"role": "assistant", "text": "¿Qué tal?"}, {"role": "x"}]
        with self.fake_api(api_reply(self.filters(tipo="charla", terminos=["boaco"], respuesta="Boaco está en el centro del país."))):
            d = self.ask("donde esta boaco?", history=history).json()
        self.assertEqual(d, {"mode": "ai", "message": "Boaco está en el centro del país."})  # charla: no toca los filtros
        self.assertEqual([(m["role"], m["content"]) for m in self.sent[0]["messages"]],
                         [("user", "hola"), ("assistant", "¿Qué tal?"), ("user", "donde esta boaco?")])

    @override_settings(ANTHROPIC_API_KEY="x")
    def test_si_la_ia_falla_interpreta_por_reglas(self):
        for bad in (httpx2.Response(500, json={}), httpx2.Response(401, json={}), api_reply({}, "refusal"),
                    api_reply(self.filters(), "schema_enforcement_failed")):
            with self.fake_api(bad), self.assertLogs("applications.core.views_assistant", "WARNING"):
                d = self.ask("sofá").json()
            self.assertEqual((d["mode"], self.shown(d["url"])), ("basic", [self.sofa.id]))

    @override_settings(ANTHROPIC_API_KEY="x", ASSISTANT_DAILY_ANON=1)
    def test_cupo_diario(self):
        with self.fake_api(api_reply(self.filters())):
            self.assertEqual(self.ask("celular").json()["mode"], "ai")
            self.assertEqual(self.ask("celular").json()["mode"], "basic")

    def test_portada_manda_anuncios_para_rotar(self):
        Listing.objects.exclude(pk=self.sofa.pk).update(image="listings/x.webp")
        data = self.client.get(reverse("home")).context["hero_rotation"]
        self.assertCountEqual([c["id"] for c in data["cards"]], [self.cheap.id, self.dear.id])  # ni vendidos ni sin foto

    def test_boton_en_portada_y_explorar(self):
        self.assertContains(self.client.get(reverse("home")), "data-ia-open")
        self.assertContains(self.client.get(reverse("explore")), 'class="ia-box"')
