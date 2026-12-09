"""Pruebas del Portal del Cliente."""

import hashlib
import os
import secrets
import tempfile
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings

from .models import ApiToken, Cliente, Pedido, Producto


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

    def test_login_rota_sesion_y_conserva_carrito(self):
        session = self.client.session
        session["carrito"] = {str(self.producto.id): 2}
        session.save()
        clave_anterior = session.session_key

        respuesta = self.client.post(
            "/login/", {"rut": "11111111-1", "password": "clave-prueba"}
        )

        self.assertEqual(respuesta.status_code, 302)
        self.assertNotEqual(self.client.session.session_key, clave_anterior)
        self.assertEqual(self.client.session["carrito"], {str(self.producto.id): 2})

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

    def test_logout_exige_post_csrf_y_revoca_acceso_a_pedido(self):
        self.client.post(
            "/login/", {"rut": "11111111-1", "password": "clave-prueba"}
        )
        cliente_csrf = Client(enforce_csrf_checks=True)
        cliente_csrf.cookies.update(self.client.cookies)

        respuesta_get = cliente_csrf.get("/logout/")
        self.assertEqual(respuesta_get.status_code, 405)
        respuesta_sin_csrf = cliente_csrf.post("/logout/")
        self.assertEqual(respuesta_sin_csrf.status_code, 403)

        cliente_csrf.get("/")
        respuesta_post = cliente_csrf.post(
            "/logout/",
            {"csrfmiddlewaretoken": cliente_csrf.cookies["csrftoken"].value},
        )
        self.assertEqual(respuesta_post.status_code, 302)
        self.assertIsNone(cliente_csrf.session.get("cliente_id"))
        pedido = Pedido.objects.create(cliente=self.cliente, total=1000)
        token = crear_token("prueba-logout")
        respuesta = cliente_csrf.get(
            f"/api/v1/pedidos/{pedido.pk}/", HTTP_AUTHORIZATION=f"Token {token}"
        )
        self.assertEqual(respuesta.status_code, 401)

    def test_sugerencias_devuelve_json(self):
        respuesta = self.client.get("/sugerencias/", {"termino": "produc"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["resultados"], ["Producto de prueba"])


def crear_token(nombre="cliente-pruebas"):
    """Crea un token de API y devuelve la clave en claro (solo para la prueba)."""
    clave = secrets.token_urlsafe(32)
    ApiToken.objects.create(
        nombre=nombre,
        prefijo=clave[:8],
        hash_clave=hashlib.sha256(clave.encode("utf-8")).hexdigest(),
    )
    return clave


class BaseApi(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.producto = Producto.objects.create(
            codigo="TST-001",
            nombre="Producto de prueba",
            categoria="Audio",
            marca="Nordica",
            precio=1000,
            stock=5,
            descripcion="Producto usado por las pruebas.",
        )
        cls.cliente = Cliente.objects.create(
            rut="11111111-1",
            nombre="Cliente Prueba",
            correo="prueba@example.com",
            password=make_password("clave-prueba"),
        )
        cls.pedido = Pedido.objects.create(cliente=cls.cliente, total=1000, estado="pendiente")

    def setUp(self):
        cache.clear()
        self.clave = crear_token(f"cliente-{self._testMethodName}"[:60])
        self.cabecera = {"HTTP_AUTHORIZATION": f"Token {self.clave}"}


class ApiTests(BaseApi):
    def test_sin_token_responde_401(self):
        respuesta = self.client.get("/api/v1/productos/")
        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(respuesta.json()["codigo"], "no_autenticado")

    def test_token_invalido_responde_401(self):
        respuesta = self.client.get(
            "/api/v1/productos/",
            HTTP_AUTHORIZATION="Token " + "x" * 40,
        )
        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(respuesta.json()["codigo"], "credencial_invalida")

    def test_catalogo_con_token(self):
        respuesta = self.client.get("/api/v1/productos/", **self.cabecera)
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("resultados", respuesta.json())

    def test_limit_se_recorta_al_maximo(self):
        respuesta = self.client.get("/api/v1/productos/?limit=9999", **self.cabecera)
        self.assertEqual(respuesta.status_code, 200)
        self.assertLessEqual(respuesta.json()["limit"], 20)

    def test_limit_no_numerico_usa_valor_por_defecto(self):
        respuesta = self.client.get("/api/v1/productos/?limit=abc", **self.cabecera)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["limit"], 10)

    def test_metodo_no_permitido(self):
        respuesta = self.client.post("/api/v1/productos/", **self.cabecera)
        self.assertEqual(respuesta.status_code, 405)

    def test_detalle_inexistente_responde_404(self):
        respuesta = self.client.get("/api/v1/productos/999999/", **self.cabecera)
        self.assertEqual(respuesta.status_code, 404)

    def test_pedido_no_expone_datos_personales(self):
        self.client.post(
            "/login/", {"rut": "11111111-1", "password": "clave-prueba"}
        )
        respuesta = self.client.get(f"/api/v1/pedidos/{self.pedido.pk}/", **self.cabecera)
        self.assertEqual(respuesta.status_code, 200)
        cuerpo = respuesta.content.decode("utf-8")
        self.assertNotIn("Cliente Prueba", cuerpo)
        self.assertNotIn("prueba@example.com", cuerpo)

    def test_pedido_de_otro_cliente_responde_404_generico(self):
        otro = Cliente.objects.create(
            rut="33333333-3",
            nombre="Otro Cliente",
            correo="otro@example.com",
            password=make_password("otra-clave"),
        )
        pedido_ajeno = Pedido.objects.create(cliente=otro, total=2000)
        self.client.post(
            "/login/", {"rut": "11111111-1", "password": "clave-prueba"}
        )

        respuesta_ajeno = self.client.get(
            f"/api/v1/pedidos/{pedido_ajeno.pk}/", **self.cabecera
        )
        respuesta_inexistente = self.client.get(
            "/api/v1/pedidos/999999/", **self.cabecera
        )

        self.assertEqual(respuesta_ajeno.status_code, 404)
        self.assertEqual(respuesta_ajeno.json(), respuesta_inexistente.json())


    def test_pedido_no_cachea_200_401_y_404(self):
        respuesta_401 = self.client.get(
            f"/api/v1/pedidos/{self.pedido.pk}/", **self.cabecera
        )
        self.client.post(
            "/login/", {"rut": "11111111-1", "password": "clave-prueba"}
        )
        respuesta_200 = self.client.get(
            f"/api/v1/pedidos/{self.pedido.pk}/", **self.cabecera
        )
        respuesta_404 = self.client.get(
            "/api/v1/pedidos/999999/", **self.cabecera
        )

        self.assertEqual(respuesta_401.status_code, 401)
        self.assertEqual(respuesta_200.status_code, 200)
        self.assertEqual(respuesta_404.status_code, 404)
        for respuesta in (respuesta_401, respuesta_200, respuesta_404):
            self.assertEqual(respuesta["Cache-Control"], "no-store")
        self.assertEqual(
            respuesta_404.json(),
            {"error": "Pedido no encontrado.", "codigo": "no_encontrado"},
        )

    @override_settings(API_MAX_POR_MINUTO=2)
    def test_limite_de_peticiones(self):
        for _ in range(2):
            self.assertEqual(
                self.client.get("/api/v1/productos/", **self.cabecera).status_code, 200
            )
        respuesta = self.client.get("/api/v1/productos/", **self.cabecera)
        self.assertEqual(respuesta.status_code, 429)

    def test_sonda_de_disponibilidad(self):
        respuesta = self.client.get("/healthz")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["estado"], "ok")


class PedidoAutorizacionSinPedidosTests(TestCase):
    def setUp(self):
        self.clave = crear_token("cliente-sin-pedidos")
        Cliente.objects.create(
            rut="22222222-2",
            nombre="Cliente Sin Pedidos",
            correo="sin-pedidos@example.com",
            password=make_password("clave-sintetica"),
        )

    def test_pedido_sin_sesion_responde_401_con_db_sin_pedidos(self):
        respuesta = self.client.get(
            "/api/v1/pedidos/999999/",
            HTTP_AUTHORIZATION=f"Token {self.clave}",
        )
        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(respuesta.json()["codigo"], "no_autenticado")


class PedidoAutorizacionConjuntoVacioTests(TestCase):
    def setUp(self):
        self.clave = crear_token("cliente-conjunto-vacio")
        Cliente.objects.create(
            rut="44444444-4",
            nombre="Cliente Conjunto Vacio",
            correo="conjunto-vacio@example.com",
            password=make_password("clave-vacia"),
        )

    def test_pedido_fuera_del_conjunto_autorizado_responde_404_generico(self):
        self.client.post(
            "/login/", {"rut": "44444444-4", "password": "clave-vacia"}
        )
        respuesta = self.client.get(
            "/api/v1/pedidos/999999/",
            HTTP_AUTHORIZATION=f"Token {self.clave}",
        )
        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(
            respuesta.json(),
            {"error": "Pedido no encontrado.", "codigo": "no_encontrado"},
        )


class FiltrosTests(BaseApi):
    """ERP-50: filtros de precio y orden del catalogo."""

    def setUp(self):
        super().setUp()
        for codigo, nombre, precio in (
            ("FLT-001", "Economico", 10000),
            ("FLT-002", "Intermedio", 150000),
            ("FLT-003", "Caro", 300000),
        ):
            Producto.objects.create(
                codigo=codigo,
                nombre=nombre,
                categoria="Hogar",
                marca="Tempo",
                precio=precio,
                stock=1,
            )

    def test_rango_de_precio(self):
        respuesta = self.client.get(
            "/api/v1/productos/?precio_min=100000&precio_max=260000", **self.cabecera
        )
        self.assertEqual(respuesta.status_code, 200)
        precios = [Decimal(fila["precio"]) for fila in respuesta.json()["resultados"]]
        self.assertEqual(precios, [Decimal("150000.00")])

    def test_orden_descendente_por_precio(self):
        respuesta = self.client.get("/api/v1/productos/?orden=-precio", **self.cabecera)
        self.assertEqual(respuesta.status_code, 200)
        precios = [Decimal(fila["precio"]) for fila in respuesta.json()["resultados"]]
        self.assertEqual(precios, sorted(precios, reverse=True))

    def test_precio_no_numerico_responde_400(self):
        respuesta = self.client.get("/api/v1/productos/?precio_min=abc", **self.cabecera)
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()["codigo"], "parametro_invalido")

    def test_rango_invertido_responde_400(self):
        respuesta = self.client.get(
            "/api/v1/productos/?precio_min=300000&precio_max=1000", **self.cabecera
        )
        self.assertEqual(respuesta.status_code, 400)

    def test_orden_no_permitido_responde_400(self):
        respuesta = self.client.get("/api/v1/productos/?orden=precio;DROP", **self.cabecera)
        self.assertEqual(respuesta.status_code, 400)


class SeguridadTests(BaseApi):
    def test_path_traversal_rechazado(self):
        respuesta = self.client.get(
            f"/producto/{self.producto.pk}/ficha-tecnica/?archivo=../../.env"
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertNotIn(b"DJANGO_SECRET_KEY", respuesta.content)

    def test_ficha_tecnica_legitima(self):
        with tempfile.TemporaryDirectory() as carpeta:
            fichas = Path(carpeta) / "fichas"
            fichas.mkdir()
            (fichas / f"{self.producto.codigo}.txt").write_text(
                "Ficha del producto", encoding="utf-8"
            )
            with override_settings(MEDIA_ROOT=Path(carpeta)):
                respuesta = self.client.get(f"/producto/{self.producto.pk}/ficha-tecnica/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(b"Ficha del producto", respuesta.content)

    def test_busqueda_con_comilla_no_rompe(self):
        respuesta = self.client.get("/", {"q": "x'"})
        self.assertEqual(respuesta.status_code, 200)

    def test_busqueda_no_inyecta_sql(self):
        respuesta = self.client.get("/", {"q": "x%' OR 1=1) -- "})
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn("Producto de prueba", respuesta.content.decode("utf-8"))

    def test_xss_reflejado_se_escapa(self):
        respuesta = self.client.get("/", {"q": "<script>alert(1)</script>"})
        cuerpo = respuesta.content.decode("utf-8")
        self.assertNotIn("<script>alert(1)</script>", cuerpo)
        self.assertIn("&lt;script&gt;", cuerpo)

    def test_login_exige_token_csrf(self):
        cliente = Client(enforce_csrf_checks=True)
        respuesta = cliente.post("/login/", {"rut": "11111111-1", "password": "x"})
        self.assertEqual(respuesta.status_code, 403)


class TokenEntornoTests(TestCase):
    """ERP-52: registro del token inicial desde una variable de entorno."""

    CLAVE = "clave-inicial-de-prueba-con-largo-suficiente"

    def _crear(self, salida=None):
        return call_command(
            "crear_token_api",
            "cliente-movil",
            desde_entorno=True,
            stdout=salida or StringIO(),
        )

    def test_crea_el_token_desde_la_variable(self):
        with patch.dict(os.environ, {"API_TOKEN_INICIAL": self.CLAVE}):
            self._crear()
        token = ApiToken.objects.get(nombre="cliente-movil")
        self.assertEqual(token.prefijo, self.CLAVE[:8])
        self.assertTrue(token.activo)

    def test_no_duplica_el_token(self):
        with patch.dict(os.environ, {"API_TOKEN_INICIAL": self.CLAVE}):
            self._crear()
            self._crear()
        self.assertEqual(ApiToken.objects.filter(nombre="cliente-movil").count(), 1)

    def test_no_muestra_la_clave(self):
        salida = StringIO()
        with patch.dict(os.environ, {"API_TOKEN_INICIAL": self.CLAVE}):
            self._crear(salida)
        self.assertNotIn(self.CLAVE, salida.getvalue())

    def test_sin_variable_falla(self):
        os.environ.pop("API_TOKEN_INICIAL", None)
        with self.assertRaises(CommandError):
            self._crear()
