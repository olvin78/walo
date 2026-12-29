import json
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from . import push
from .models import Notification, PushSubscription

KEY = push.new_private_key()
ENDPOINT = "https://fcm.googleapis.com/fcm/send/abc"
KEYS = {"p256dh": push._public(push.new_private_key()), "auth": "A" * 22}


@override_settings(VAPID_PRIVATE_KEY=KEY)
class PushTests(TestCase):
    def setUp(self):
        self.ana = User.objects.create_user("ana", password="x")
        self.leo = User.objects.create_user("leo", password="x")

    def on(self, user, endpoint=ENDPOINT, keys=KEYS):
        self.client.force_login(user)
        return self.client.post(reverse("push_subscribe"), json.dumps({"endpoint": endpoint, "keys": keys}),
                                content_type="application/json").status_code

    def test_alta_y_baja(self):
        self.assertEqual(self.on(self.ana), 200)
        self.client.post(reverse("push_unsubscribe"), json.dumps({"endpoint": ENDPOINT}), content_type="application/json")
        self.assertFalse(PushSubscription.objects.exists())

    def test_el_mismo_navegador_pasa_a_quien_entra(self):
        self.on(self.ana)
        self.on(self.leo)
        self.assertEqual(PushSubscription.objects.get().user, self.leo)

    def test_nadie_da_de_baja_un_aparato_ajeno(self):
        self.on(self.ana)
        self.client.force_login(self.leo)
        self.client.post(reverse("push_unsubscribe"), json.dumps({"endpoint": ENDPOINT}), content_type="application/json")
        self.assertTrue(PushSubscription.objects.exists())

    def test_rechaza_direcciones_y_claves_raras(self):
        for url in ("http://fcm.googleapis.com/x", "https://localhost/x", "https://fcm.googleapis.com.malo.com/x",
                    "https://a@fcm.googleapis.com/x", "https://fcm.googleapis.com:22/x", "https://evilnotify.windows.com/x", None):
            self.assertEqual(self.on(self.ana, endpoint=url), 400, url)
        self.assertEqual(self.on(self.ana, keys={"p256dh": "ñ", "auth": 3}), 400)

    def test_acepta_los_navegadores_conocidos(self):
        for host in ("fcm.googleapis.com", "jmt17.google.com", "updates.push.services.mozilla.com", "web.push.apple.com",
                     "db5p.notify.windows.com"):
            self.assertTrue(push.valid_endpoint(f"https://{host}/x"), host)

    def test_pide_sesion(self):
        self.assertEqual(self.client.post(reverse("push_subscribe")).status_code, 302)

    def test_maximo_de_aparatos(self):
        for i in range(push.MAX_DEVICES + 2):
            self.on(self.ana, f"{ENDPOINT}{i}")
        self.assertEqual(self.ana.push_subscriptions.count(), push.MAX_DEVICES)

    def test_el_aviso_se_envia_sin_texto_del_mensaje_ni_correos(self):
        self.on(self.ana)
        with patch.object(push._pool, "submit") as submit, self.captureOnCommitCallbacks(execute=True):
            Notification.objects.create(user=self.ana, notification_type="message", title="💬 leo@gmail.com", body="mi clave es 123")
        data = submit.call_args.args[-1]
        self.assertEqual((data["title"], data["body"]), ("💬 Alguien", "Te escribió un mensaje"))

    def test_borra_el_aparato_que_ya_no_existe(self):
        from pywebpush import WebPushException
        self.on(self.ana)
        sub = PushSubscription.objects.get()
        with patch("pywebpush.webpush", side_effect=WebPushException("x", response=Mock(status_code=410))):
            self.assertFalse(push._send(sub.pk, sub.info(), {}))
        self.assertFalse(PushSubscription.objects.exists())

    def test_cifra_y_firma_de_verdad(self):
        self.on(self.ana)
        sub = PushSubscription.objects.get()
        with patch("requests.post", return_value=Mock(status_code=201)) as post:
            self.assertTrue(push._send(sub.pk, sub.info(), {"title": "hola"}))
        self.assertNotIn(b"hola", post.call_args.kwargs["data"])

    @override_settings(VAPID_PRIVATE_KEY="")
    def test_sin_clave_queda_apagado(self):
        self.assertEqual(self.on(self.ana), 503)
        self.assertNotContains(self.client.get(reverse("explore")), "igualo-push")

    def test_worker_y_manifest(self):
        r = self.client.get(reverse("push_worker"))
        self.assertEqual((r["Service-Worker-Allowed"], r["Content-Type"]), ("/", "text/javascript; charset=utf-8"))
        self.assertEqual(self.client.get(reverse("web_manifest")).json()["short_name"], "IGUALO")

    def test_apple_proximamente(self):
        self.client.logout()
        self.assertContains(self.client.get(reverse("account_login")), "Próximamente")
