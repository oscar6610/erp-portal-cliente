"""Crea un token de acceso a la API del portal.

La clave se muestra una sola vez: en la base de datos solo queda su hash.

Uso:
    python manage.py crear_token_api "cliente-movil-ventas"
    python manage.py crear_token_api "cliente-movil-ventas" --revocar
    API_TOKEN_INICIAL=<clave> python manage.py crear_token_api "cliente-movil" --desde-entorno
"""

import hashlib
import os
import secrets

from django.core.management.base import BaseCommand, CommandError

from portal.models import ApiToken

LARGO_CLAVE = 40


class Command(BaseCommand):
    help = "Crea o revoca un token de acceso a la API del portal."

    def add_arguments(self, parser):
        parser.add_argument("nombre", type=str, help="Nombre del cliente que usara el token.")
        parser.add_argument(
            "--revocar",
            action="store_true",
            help="Desactiva el token existente en lugar de crear uno nuevo.",
        )
        parser.add_argument(
            "--desde-entorno",
            action="store_true",
            help="Toma la clave de la variable API_TOKEN_INICIAL y no la muestra.",
        )

    def handle(self, *args, **opciones):
        nombre = opciones["nombre"].strip()

        if opciones["revocar"]:
            actualizados = ApiToken.objects.filter(nombre=nombre).update(activo=False)
            if not actualizados:
                raise CommandError(f"No existe un token con el nombre {nombre!r}.")
            self.stdout.write(self.style.SUCCESS(f"Token {nombre!r} revocado."))
            return

        if opciones["desde_entorno"]:
            clave = os.environ.get("API_TOKEN_INICIAL", "").strip()
            if len(clave) < 20:
                raise CommandError(
                    "API_TOKEN_INICIAL no esta definida o tiene menos de 20 caracteres."
                )
            if ApiToken.objects.filter(nombre=nombre, activo=True).exists():
                self.stdout.write(f"El token {nombre!r} ya existe; no se modifica.")
                return
            ApiToken.objects.create(
                nombre=nombre,
                prefijo=clave[:8],
                hash_clave=hashlib.sha256(clave.encode("utf-8")).hexdigest(),
            )
            self.stdout.write(self.style.SUCCESS(
                f"Token {nombre!r} registrado desde la variable de entorno (sin mostrarlo)."
            ))
            return

        if ApiToken.objects.filter(nombre=nombre, activo=True).exists():
            raise CommandError(
                f"Ya existe un token activo con el nombre {nombre!r}. "
                "Revocalo con --revocar antes de crear otro."
            )

        clave = secrets.token_urlsafe(LARGO_CLAVE)
        ApiToken.objects.create(
            nombre=nombre,
            prefijo=clave[:8],
            hash_clave=hashlib.sha256(clave.encode("utf-8")).hexdigest(),
        )

        self.stdout.write(self.style.SUCCESS("Token creado. Guardalo ahora, no se vuelve a mostrar:"))
        self.stdout.write("")
        self.stdout.write(f"    {clave}")
        self.stdout.write("")
        self.stdout.write("Uso:")
        self.stdout.write(f'    curl -H "Authorization: Token {clave}" https://<host>/api/v1/productos/')
