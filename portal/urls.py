from django.urls import path

from . import api, views

app_name = "portal"

urlpatterns = [
    path("", views.catalogo, name="catalogo"),
    path("producto/<int:pk>/", views.ficha, name="ficha"),
    path("producto/<int:pk>/agregar/", views.agregar, name="agregar"),
    path("producto/<int:pk>/ficha-tecnica/", views.descargar_ficha, name="descargar_ficha"),
    path("sugerencias/", views.sugerencias, name="sugerencias"),
    path("carrito/", views.carrito, name="carrito"),
    path("carrito/confirmar/", views.confirmar, name="confirmar"),
    path("registro/", views.registro, name="registro"),
    path("login/", views.login, name="login"),
    path("logout/", views.logout, name="logout"),
    # Servicio web (API REST) para clientes externos
    path("api/v1/productos/", api.productos, name="api_productos"),
    path("api/v1/productos/<int:pk>/", api.producto, name="api_producto"),
    path("api/v1/pedidos/<int:pk>/", api.pedido_estado, name="api_pedido"),
]
