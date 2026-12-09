"""Vistas del Portal del Cliente (prototipo EVS2 - Equipo 4)."""

from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db.models import Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from .models import Cliente, DetallePedido, Pedido, Producto


def catalogo(request):
    """Listado de productos con buscador y filtros por categoria y marca.

    Los filtros se aplican con el ORM, que parametriza la consulta: la entrada
    del usuario nunca se concatena en el SQL.
    """
    q = request.GET.get("q", "").strip()[:80]
    categoria = request.GET.get("categoria", "").strip()[:60]
    marca = request.GET.get("marca", "").strip()[:60]

    consulta = Producto.objects.filter(activo=True)
    if categoria:
        consulta = consulta.filter(categoria__iexact=categoria)
    if marca:
        consulta = consulta.filter(marca__iexact=marca)
    if q:
        consulta = consulta.filter(Q(nombre__icontains=q) | Q(codigo__icontains=q))
    consulta = consulta.order_by("nombre")

    productos = [
        {
            "id": fila.id,
            "codigo": fila.codigo,
            "nombre": fila.nombre,
            "categoria": fila.categoria,
            "marca": fila.marca,
            "precio": fila.precio,
            "stock": fila.stock,
        }
        for fila in consulta
    ]

    return render(
        request,
        "portal/catalogo.html",
        {
            "productos": productos,
            "total": len(productos),
            "q": q,
            "categoria": categoria,
            "marca": marca,
            "categorias": Producto.objects.values_list("categoria", flat=True)
            .distinct()
            .order_by("categoria"),
            "marcas": Producto.objects.values_list("marca", flat=True)
            .distinct()
            .order_by("marca"),
        },
    )


def ficha(request, pk):
    """Detalle de un producto."""
    producto = get_object_or_404(Producto, pk=pk)
    mensaje = None
    if request.GET.get("agregado"):
        mensaje = "Producto agregado al carrito."
    return render(
        request,
        "portal/ficha.html",
        {"producto": producto, "mensaje": mensaje},
    )


@require_POST
def agregar(request, pk):
    """Agrega un producto al carrito guardado en la sesion."""
    producto = get_object_or_404(Producto, pk=pk)
    cantidad = int(request.POST.get("cantidad", "1"))

    carrito = request.session.get("carrito", {})
    carrito[str(producto.id)] = cantidad
    request.session["carrito"] = carrito

    return redirect("portal:carrito")


def carrito(request):
    """Muestra el carrito y su total."""
    datos = request.session.get("carrito", {})
    items = []
    total = Decimal("0")

    for producto_id, cantidad in datos.items():
        producto = Producto.objects.filter(id=producto_id).first()
        if not producto:
            continue
        subtotal = producto.precio * cantidad
        items.append(
            {
                "nombre": producto.nombre,
                "cantidad": cantidad,
                "precio": producto.precio,
                "subtotal": subtotal,
            }
        )
        total += subtotal

    return render(request, "portal/carrito.html", {"items": items, "total": total})


@require_POST
def confirmar(request):
    """Genera el pedido a partir del carrito."""
    cliente_id = request.session.get("cliente_id")
    if not cliente_id:
        return redirect("portal:login")

    cliente = Cliente.objects.filter(id=cliente_id).first()
    datos = request.session.get("carrito", {})
    if not cliente or not datos:
        return redirect("portal:carrito")

    pedido = Pedido.objects.create(cliente=cliente, total=0)
    total = Decimal("0")

    for producto_id, cantidad in datos.items():
        producto = Producto.objects.filter(id=producto_id).first()
        if not producto:
            continue
        DetallePedido.objects.create(
            pedido=pedido,
            producto=producto,
            cantidad=cantidad,
            precio_unitario=producto.precio,
        )
        total += producto.precio * cantidad

    pedido.total = total
    pedido.save()

    request.session["carrito"] = {}
    return render(request, "portal/pedido_confirmado.html", {"pedido": pedido})


def registro(request):
    """Registro de un cliente nuevo."""
    error = None

    if request.method == "POST":
        rut = request.POST.get("rut", "")
        correo = request.POST.get("correo", "")
        clave = request.POST.get("password", "")

        if Cliente.objects.filter(rut=rut).exists():
            error = "Ya existe una cuenta con ese RUT."
        elif Cliente.objects.filter(correo=correo).exists():
            error = "Ya existe una cuenta con ese correo."
        else:
            Cliente.objects.create(
                rut=rut,
                nombre=request.POST.get("nombre", ""),
                correo=correo,
                telefono=request.POST.get("telefono", ""),
                direccion=request.POST.get("direccion", ""),
                password=make_password(clave),
            )
            return redirect("portal:login")

    return render(request, "portal/registro.html", {"error": error})


def login(request):
    """Inicio de sesion de un cliente."""
    error = None
    siguiente = request.GET.get("next", "") or request.POST.get("next", "")

    if request.method == "POST":
        rut = request.POST.get("rut", "")
        clave = request.POST.get("password", "")

        cliente = Cliente.objects.filter(rut=rut).first()
        if cliente and cliente.password and check_password(clave, cliente.password):
            # Renueva la clave de sesion sin perder el carrito anonimo.
            request.session.cycle_key()
            request.session["cliente_id"] = cliente.id
            request.session["cliente_nombre"] = cliente.nombre
            if siguiente:
                return redirect(siguiente)
            return redirect("portal:catalogo")
        error = "RUT o contrasena incorrectos."

    return render(request, "portal/login.html", {"error": error})


@require_POST
def logout(request):
    """Cierra la sesion del cliente."""
    request.session.flush()
    return redirect("portal:catalogo")


@require_GET
def descargar_ficha(request, pk):
    """Entrega la ficha tecnica del producto.

    El nombre del archivo no se toma del cliente: se deriva del codigo del
    producto y se comprueba que la ruta resuelta quede dentro de media/fichas.
    """
    producto = get_object_or_404(Producto, pk=pk)
    nombre_esperado = f"{producto.codigo}.txt"

    solicitado = request.GET.get("archivo")
    if solicitado is not None and solicitado != nombre_esperado:
        respuesta = HttpResponse("Solicitud invalida.", content_type="text/plain; charset=utf-8")
        respuesta.status_code = 400
        return respuesta

    base = (Path(settings.MEDIA_ROOT) / "fichas").resolve()
    ruta = (base / nombre_esperado).resolve()

    if base not in ruta.parents or ruta.suffix != ".txt":
        raise Http404("Ficha no disponible.")

    try:
        contenido = ruta.read_bytes()
    except FileNotFoundError:
        raise Http404("Ficha no disponible.")

    respuesta = HttpResponse(contenido, content_type="text/plain; charset=utf-8")
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Content-Disposition"] = f'inline; filename="{nombre_esperado}"'
    return respuesta


def sugerencias(request):
    """Sugerencias del buscador a partir del tercer caracter."""
    termino = request.GET.get("termino", "").strip()[:40]
    resultados = []

    if len(termino) >= 3:
        resultados = list(
            Producto.objects.filter(activo=True, nombre__icontains=termino)
            .order_by("nombre")
            .values_list("nombre", flat=True)[:5]
        )

    return JsonResponse({"termino": termino, "resultados": resultados})
