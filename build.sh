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

echo "==> Construcción terminada"
