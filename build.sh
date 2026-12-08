#!/usr/bin/env bash
# Comandos de construcción que ejecuta Render en cada despliegue.
set -euo pipefail

echo "==> Instalando dependencias"
python -m pip install --upgrade pip
pip install -r requirements.txt

echo "==> Recolectando archivos estáticos"
python manage.py collectstatic --noinput

echo "==> Aplicando migraciones"
python manage.py migrate --noinput

# Catálogo inicial del prototipo. El comando es idempotente (get_or_create),
# y con --solo-productos no crea clientes ni contraseñas.
echo "==> Cargando el catálogo de productos"
python manage.py crear_datos_prueba --solo-productos

# Token inicial del cliente móvil: la clave se toma de una variable de entorno
# y nunca se imprime. Si la variable no existe, este paso se omite.
if [ -n "${API_TOKEN_INICIAL:-}" ]; then
  echo "==> Registrando el token inicial de la API"
  python manage.py crear_token_api "cliente-movil" --desde-entorno
fi

echo "==> Construcción terminada"
