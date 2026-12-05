"""Pruebas del Portal del Cliente."""

from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.test import Client, TestCase

from .models import Cliente, Producto


class PortalTests(TestCase):
    def setUp(self):
        self.producto = Producto.objects.create(
            codigo="TST-001",
            nombre="Producto de prueba",
            categoria="Pruebas",
            marca="Marca",
            precio=1000,
            stock=10,
        )
        self.cliente = Cliente.objects.create(
            rut="11111111-1",
            nombre="Cliente Prueba",
            correo="prueba@example.com",
            password=make_password("clave-prueba"),
        )

    def test_catalogo_responde(self):
        respuesta = self.client.get("/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Catálogo")

    def test_busqueda_filtra_por_nombre(self):
        respuesta = self.client.get("/", {"q": "prueba"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["total"], 1)

    def test_login_con_credenciales_correctas(self):
        respuesta = self.client.post(
            "/login/", {"rut": "11111111-1", "password": "clave-prueba"}
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(self.client.session.get("cliente_id"), self.cliente.id)

    def test_login_con_credenciales_incorrectas(self):
        respuesta = self.client.post(
            "/login/", {"rut": "11111111-1", "password": "mala"}
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertIsNone(self.client.session.get("cliente_id"))

    def test_carrito_suma_cantidades(self):
        self.client.post(
            "/producto/%s/agregar/" % self.producto.id, {"cantidad": "3"}
        )
        respuesta = self.client.get("/carrito/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["total"], Decimal("3000.00"))

    def test_sugerencias_devuelve_json(self):
        respuesta = self.client.get("/sugerencias/", {"termino": "produc"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["resultados"], ["Producto de prueba"])

    def test_catalogo_y_sugerencias_aceptan_apostrofe_habitual(self):
        producto = Producto.objects.create(
            codigo="TST-002",
            nombre="O\u2019Connor especial",
            categoria="Pruebas",
            marca="Marca",
            precio=1200,
            stock=4,
        )

        catalogo = self.client.get("/", {"q": "O\u2019Connor"})
        self.assertEqual(catalogo.status_code, 200)
        self.assertEqual(catalogo.context["total"], 1)
        self.assertContains(catalogo, producto.nombre)

        sugerencias = self.client.get("/sugerencias/", {"termino": "O\u2019Connor"})
        self.assertEqual(sugerencias.status_code, 200)
        self.assertEqual(sugerencias.json()["resultados"], [producto.nombre])

    def test_catalogo_escapa_html_en_termino_y_producto(self):
        producto = Producto.objects.create(
            codigo="TST-003",
            nombre="<b>texto</b>",
            categoria="Pruebas",
            marca="Marca",
            precio=1300,
            stock=2,
        )

        respuesta = self.client.get("/", {"q": "<b>texto</b>"})
        self.assertEqual(respuesta.status_code, 200)
        texto_escapado = "&lt;b&gt;texto&lt;/b&gt;"
        self.assertContains(
            respuesta,
            f'<p class="resultados">Resultados para: {texto_escapado}</p>',
            html=True,
        )
        self.assertContains(respuesta, f"<h2>{texto_escapado}</h2>", html=True)
        self.assertNotContains(respuesta, "<h2><b>texto</b></h2>")
        self.assertNotContains(respuesta, producto.nombre, html=False)

    def test_login_sin_csrf_es_rechazado(self):
        cliente = Client(enforce_csrf_checks=True)
        respuesta = cliente.post(
            "/login/", {"rut": "11111111-1", "password": "clave-prueba"}
        )
        self.assertEqual(respuesta.status_code, 403)

    def test_login_correcto_renueva_sesion_y_conserva_carrito(self):
        cliente = Client(enforce_csrf_checks=True)
        session = cliente.session
        session["carrito"] = {str(self.producto.id): 2}
        session.save()
        old_session_key = cliente.session.session_key

        login = cliente.get("/login/")
        csrf_token = login.cookies["csrftoken"].value
        respuesta = cliente.post(
            "/login/",
            {
                "rut": "11111111-1",
                "password": "clave-prueba",
                "csrfmiddlewaretoken": csrf_token,
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertNotEqual(cliente.session.session_key, old_session_key)
        self.assertEqual(cliente.session.get("carrito"), {str(self.producto.id): 2})
