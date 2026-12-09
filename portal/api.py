"""Servicio web (API REST) del Portal del Cliente.

Todas las rutas /api/v1/ exigen autenticacion por token en la cabecera
`Authorization: Token <clave>`, validan los parametros de entrada y aplican un
limite de peticiones por minuto. Las respuestas son JSON y los errores no
exponen trazas internas.
"""

import hashlib
import hmac
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from .models import ApiToken, Pedido, Producto

CABECERA_AUTORIZACION = "HTTP_AUTHORIZATION"
LARGO_MAXIMO_TEXTO = 80

# Ordenes permitidos: el parametro se resuelve contra esta lista y nunca se
# concatena en el order_by.
ORDENES = {
    "nombre": "nombre",
    "-nombre": "-nombre",
    "precio": "precio",
    "-precio": "-precio",
}


# ------------------------------------------------------------------ utilidades
def _error(codigo, mensaje, estado):
    return JsonResponse({"error": mensaje, "codigo": codigo}, status=estado)


def _permite_peticion(token):
    """Limite simple por token y minuto, guardado en el cache."""
    ventana = timezone.now().strftime("%Y%m%d%H%M")
    clave = f"api:limite:{token.pk}:{ventana}"
    usadas = cache.get(clave, 0)
    if usadas >= settings.API_MAX_POR_MINUTO:
        return False
    cache.set(clave, usadas + 1, timeout=90)
    return True


def _autenticar(request):
    """Devuelve (token, None) o (None, respuesta_de_error)."""
    cabecera = request.META.get(CABECERA_AUTORIZACION, "")
    partes = cabecera.split()

    if len(partes) != 2 or partes[0].lower() != "token":
        return None, _error("no_autenticado",
                            "Falta la cabecera Authorization con el esquema Token.", 401)

    clave = partes[1]
    if len(clave) < 20:
        return None, _error("credencial_invalida", "Token invalido.", 401)

    resumen = hashlib.sha256(clave.encode("utf-8")).hexdigest()
    token = ApiToken.objects.filter(prefijo=clave[:8], activo=True).first()

    if token is None or not hmac.compare_digest(token.hash_clave, resumen):
        return None, _error("credencial_invalida", "Token invalido.", 401)

    if not _permite_peticion(token):
        return None, _error("limite_excedido",
                            "Demasiadas peticiones. Intente mas tarde.", 429)

    ApiToken.objects.filter(pk=token.pk).update(ultimo_uso=timezone.now())
    return token, None


def _entero(valor, por_defecto, minimo, maximo):
    """Convierte a entero dentro de un rango, o devuelve el valor por defecto."""
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return por_defecto
    return max(minimo, min(maximo, numero))


def _texto(valor, largo_maximo=LARGO_MAXIMO_TEXTO):
    """Recorta y normaliza un texto recibido por query string."""
    if valor is None:
        return ""
    return str(valor).strip()[:largo_maximo]


def _decimal_param(valor, nombre):
    """Convierte un parametro monetario; lanza ValueError si no es valido."""
    if valor is None or str(valor).strip() == "":
        return None
    try:
        numero = Decimal(str(valor).strip()[:20])
    except (InvalidOperation, ValueError):
        raise ValueError(nombre)
    if numero < 0:
        raise ValueError(nombre)
    return numero


# ------------------------------------------------------------------ endpoints
@require_GET
def health(request):
    """Sonda de disponibilidad usada por el proveedor de nube."""
    return JsonResponse({"estado": "ok"})


# El catalogo de la API es token-only: el navegador no adjunta esa cabecera
# por si solo. El endpoint de pedidos, ademas, valida la sesion del cliente
# para limitar cada pedido a su propietario.


def _sin_cache(respuesta):
    respuesta["Cache-Control"] = "no-store"
    return respuesta


@csrf_exempt
@require_GET
def productos(request):
    """Catalogo paginado con filtros por texto, categoria y marca."""
    token, error = _autenticar(request)
    if error:
        return error

    busqueda = _texto(request.GET.get("q"))
    categoria = _texto(request.GET.get("categoria"), 60)
    marca = _texto(request.GET.get("marca"), 60)
    limite = _entero(request.GET.get("limit"), 10, 1, settings.API_MAX_RESULTADOS)
    desplazamiento = _entero(request.GET.get("offset"), 0, 0, 10000)

    try:
        precio_min = _decimal_param(request.GET.get("precio_min"), "precio_min")
        precio_max = _decimal_param(request.GET.get("precio_max"), "precio_max")
    except ValueError as exc:
        return _error("parametro_invalido",
                      f"El parametro {exc} debe ser un numero positivo.", 400)

    if precio_min is not None and precio_max is not None and precio_min > precio_max:
        return _error("parametro_invalido",
                      "precio_min no puede ser mayor que precio_max.", 400)

    orden = request.GET.get("orden", "nombre")
    if orden not in ORDENES:
        return _error("parametro_invalido",
                      "El parametro orden admite: " + ", ".join(sorted(ORDENES)) + ".", 400)

    consulta = Producto.objects.filter(activo=True)
    if busqueda:
        consulta = consulta.filter(nombre__icontains=busqueda) | consulta.filter(
            codigo__icontains=busqueda
        )
    if categoria:
        consulta = consulta.filter(categoria__iexact=categoria)
    if marca:
        consulta = consulta.filter(marca__iexact=marca)
    if precio_min is not None:
        consulta = consulta.filter(precio__gte=precio_min)
    if precio_max is not None:
        consulta = consulta.filter(precio__lte=precio_max)

    consulta = consulta.distinct().order_by(ORDENES[orden])
    total = consulta.count()
    pagina = consulta[desplazamiento:desplazamiento + limite]

    return JsonResponse({
        "total": total,
        "limit": limite,
        "offset": desplazamiento,
        "resultados": [
            {
                "id": p.id,
                "codigo": p.codigo,
                "nombre": p.nombre,
                "categoria": p.categoria,
                "marca": p.marca,
                "precio": str(p.precio),
                "disponible": p.stock > 0,
            }
            for p in pagina
        ],
    })


@csrf_exempt
@require_GET
def producto(request, pk):
    """Detalle de un producto del catalogo."""
    token, error = _autenticar(request)
    if error:
        return error

    articulo = Producto.objects.filter(pk=pk, activo=True).first()
    if articulo is None:
        return _error("no_encontrado", "Producto no encontrado.", 404)

    return JsonResponse({
        "id": articulo.id,
        "codigo": articulo.codigo,
        "nombre": articulo.nombre,
        "categoria": articulo.categoria,
        "marca": articulo.marca,
        "precio": str(articulo.precio),
        "stock": articulo.stock,
        "descripcion": articulo.descripcion,
    })


@csrf_exempt
@require_GET
def pedido_estado(request, pk):
    """Estado de un pedido, sin datos personales del cliente."""
    token, error = _autenticar(request)
    if error:
        return _sin_cache(error)

    cliente_id = request.session.get("cliente_id")
    if not cliente_id:
        return _sin_cache(
            _error("no_autenticado", "Se requiere una sesion de cliente.", 401)
        )

    pedido = Pedido.objects.filter(pk=pk, cliente_id=cliente_id).first()
    if pedido is None:
        return _sin_cache(_error("no_encontrado", "Pedido no encontrado.", 404))

    respuesta = JsonResponse({
        "pedido": pedido.id,
        "estado": pedido.estado,
        "fecha": pedido.fecha.isoformat(),
        "total": str(pedido.total),
        "lineas": pedido.detalles.count(),
    })
    return _sin_cache(respuesta)
