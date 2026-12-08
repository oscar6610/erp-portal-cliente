# Pipeline de integración y despliegue continuo

Guía del flujo automatizado del Portal del Cliente: qué corre en cada solicitud
de cambio, cómo se bloquea una fusión insegura y cómo llega el código a la URL
pública.

- Repositorio: `oscar6610/erp-portal-cliente`
- Servicio en producción: Render, plan gratuito, región Oregón
- Análisis estático: Bandit (bloqueante) y SonarCloud (opcional)
- Pruebas: 22 casos de Django

---

## 1. Qué ocurre en cada solicitud de cambio

Al abrir o actualizar un *pull request* hacia `main`, el flujo
`.github/workflows/ci.yml` ejecuta dos etapas encadenadas.

### Etapa `calidad`

| Paso | Comando | Qué impide |
|---|---|---|
| Configuración de producción | `manage.py check --deploy` | Publicar con `DEBUG`, sin HTTPS, sin cookies seguras o sin HSTS |
| Migraciones | `manage.py makemigrations --check --dry-run` | Fusionar modelos sin su migración |
| Pruebas | `manage.py test portal` | Regresiones funcionales y de seguridad |
| Estáticos | `manage.py collectstatic --noinput` | Desplegar sin archivos estáticos |

### Etapa `seguridad`

| Paso | Comando | Qué impide |
|---|---|---|
| Análisis estático (**gate**) | `bandit -r portal config -x portal/tests.py -ll` | Fusionar código con un hallazgo de severidad media o superior |
| Reporte | `bandit ... -f sarif` | — (artefacto descargable) |
| Dependencias | `pip-audit -r requirements.txt` | Informativo: no bloquea |
| SonarCloud | `SonarSource/sonarqube-scan-action` | Solo si `SONAR_ACTIVO = true` y existe `SONAR_TOKEN` |

Si cualquiera de las dos etapas falla, la solicitud queda en rojo y la rama
protegida impide el merge.

## 2. Qué ocurre al fusionar en `main`

La etapa `despliegue` solo se ejecuta con `push` a `main`, nunca en un PR:

1. Envía una petición `POST` al *deploy hook* de Render (secreto `RENDER_DEPLOY_HOOK`).
2. Espera hasta 40 intentos de 10 segundos contra `https://<dominio>/healthz`.
3. Si la sonda no responde, el job falla y queda registrado en el historial.

`render.yaml` declara la infraestructura: servicio web Python, base de datos
PostgreSQL gratuita, `buildCommand: ./build.sh` y
`startCommand: gunicorn config.wsgi:application`.

`build.sh` instala dependencias, recolecta estáticos, aplica migraciones y carga
el catálogo con `--solo-productos` (sin crear clientes ni contraseñas).

### Token inicial de la API

El servicio público necesita una credencial para el cliente móvil, pero la clave
no puede viajar en el código ni en los registros de construcción. Se define
`API_TOKEN_INICIAL` en el panel del proveedor (Render → *Environment*) y
`build.sh` ejecuta:

```
python manage.py crear_token_api "cliente-movil" --desde-entorno
```

El comando guarda solo el hash y no imprime la clave; si el token ya existe, no
lo modifica. Sin la variable, el despliegue continúa sin crear nada.

## 3. Configuración inicial (una sola vez)

### 3.1 Crear el servicio en Render

1. Entrar a <https://dashboard.render.com> con la cuenta de GitHub.
2. **New → Blueprint**, elegir el repositorio `erp-portal-cliente`.
3. Render lee `render.yaml` y propone el servicio web y la base de datos.
4. Confirmar. El primer despliegue tarda unos minutos.
5. Copiar el dominio asignado, con la forma `https://erp-portal-cliente-xxxx.onrender.com`.

### 3.2 Conectar el despliegue automático

En Render, dentro del servicio → **Settings → Deploy Hook**: copiar la URL.

En GitHub → **Settings → Secrets and variables → Actions → New repository secret**:

| Nombre | Tipo | Valor |
|---|---|---|
| `RENDER_DEPLOY_HOOK` | secreto | URL del deploy hook de Render |

Y en **Variables**:

| Nombre | Valor |
|---|---|
| `URL_PRODUCCION` | dominio sin `https://`, por ejemplo `erp-portal-cliente-xxxx.onrender.com` |
| `SONAR_ACTIVO` | `true` solo si se configuró SonarCloud |

### 3.3 Proteger la rama

En GitHub → **Settings → Branches → Add branch protection rule** para `main`:

- *Require a pull request before merging*
- *Require approvals*: 1
- *Require status checks to pass before merging*: `Pruebas y verificación de Django` y `Análisis estático de seguridad`
- *Do not allow bypassing the above settings*

## 4. Cómo se comprueba que el gate bloquea

1. Crear una rama desde `main`, por ejemplo `prueba/gate-bloqueo`.
2. Introducir un cambio deliberadamente inseguro (por ejemplo, `subprocess` con
   `shell=True` sobre una entrada del usuario).
3. Abrir la solicitud de cambio: la etapa `seguridad` falla y el botón de fusión
   queda deshabilitado.
4. Capturar la evidencia y **cerrar la solicitud sin fusionar**.
5. Verificar que `main` no recibió ningún commit de esa rama.

## 5. Cómo se demuestra el ciclo completo

1. Crear la rama del avance (`feature/ERP-50-filtros-catalogo`).
2. Confirmar los cambios con la clave del ticket en el mensaje (`ERP-50 ...`).
3. Abrir la solicitud de cambio: `calidad` y `seguridad` en verde.
4. Aprobar y fusionar.
5. El job `despliegue` se dispara solo; al terminar, `/healthz` responde `{"estado": "ok"}`.
6. Comprobar el cambio funcional en la URL pública.

## 6. Reversión

| Situación | Acción |
|---|---|
| Un cambio rompe producción | **Revert** del merge desde GitHub; el pipeline vuelve a desplegar el estado anterior |
| Se necesita volver a una versión concreta | En Render → **Deploys** → elegir el despliegue anterior → **Redeploy** |
| El servicio no responde | `GET /healthz` debe devolver `{"estado": "ok"}`; revisar los logs en Render |

## 7. Límites conocidos del plan gratuito

- El servicio se suspende tras 15 minutos sin tráfico; la primera petición tarda
  alrededor de 50 segundos.
- La base de datos gratuita de Render caduca a los 30 días de creada. Para una
  entrega posterior hay que recrearla o migrar a un plan pagado; las migraciones
  y el catálogo se reconstruyen solos en el siguiente despliegue.
- El disco es efímero: los archivos subidos por usuarios no sobreviven a un
  despliegue. Las fichas técnicas del catálogo viajan en el repositorio.
