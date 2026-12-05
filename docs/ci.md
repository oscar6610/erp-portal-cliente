# CI defensivo

La CI se ejecuta en pull requests hacia `main`; `Security Gate` exige que `Tests` y `SAST` terminen correctamente. El checkout usa `persist-credentials: false` y los jobs tienen sólo `contents: read`.

`SAST` crea un único directorio temporal nuevo bajo `RUNNER_TEMP`, sin borrados, y un venv aislado. Semgrep se invoca por la ruta absoluta `${SEMGREP_WORK_DIR}/venv/bin/semgrep`; no se usa `python -m semgrep`. Los validadores usan Python aislado (`-I`) y se desactivan `PYTHONPATH` y `PYTHONHOME`.

Una sola enumeración explícita `git ls-files -z --` escribe el único manifiesto `tracked-manifest.json`. Rechaza separadores inválidos, controles y symlinks; las rutas del manifiesto usan prefijo `./` y se pasan con separador de opciones cuando aplica. El inventario de referencia contiene 19 archivos Python rastreados: se excluyen únicamente 4 `__init__.py` vacíos, por lo que quedan 15 elegibles. Los `__init__.py` no vacíos permanecen incluidos. El marcador inocuo `tests/semgrep-policy-marker.py`, si está rastreado, se incluye y se pasa explícitamente a Semgrep; no se depende de ignore.

Semgrep usa `--no-git-ignore` y `--disable-nosem`: el código aportado por el pull request no puede suprimir hallazgos de Semgrep en CI mediante comentarios `nosem`. La cobertura compara rutas canónicas relativas POSIX del manifiesto y `paths.scanned` con el mismo normalizador: acepta un prefijo `./` y separadores `\\` del reporte, pero rechaza absolutas, rutas con drive, controles, componentes vacíos, `.` o `..`, y duplicados tras normalizar. El fallo es cerrado: cualquier error, hallazgo, error del reporte, versión inesperada o discrepancia entre el manifiesto y `paths.scanned` impide que SAST sea exitoso; además, un código de salida no cero del scanner invalida el resultado aunque exista un reporte agregado. La cobertura sólo se considera válida después de comprobar esa igualdad durante la ejecución. El artefacto publica sólo versión, conteos y cobertura; no contiene rutas, rule IDs, líneas, snippets ni mensajes.

La policy cubre evaluación dinámica, `shell=True` y material de claves privadas en Python productivo bajo `config`, `portal` y `manage.py`. La regla inerte de prueba se limita al marcador exacto.

## Publicación y protección

La protección de workflow, policy y `CODEOWNERS` debe exigir revisión de sus dueños y el check `Security Gate` en `main`, sin bypass de administradores. No se modifica ni verifica remotamente en esta preparación.
