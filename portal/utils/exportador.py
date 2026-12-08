"""Modulo de ejemplo para comprobar que el gate de seguridad bloquea.

Este archivo se agrega a proposito con una practica insegura: ejecuta un
comando del sistema con shell=True a partir de una entrada del usuario.
Bandit lo marca como B602 (severidad alta) y la solicitud de cambio debe
quedar bloqueada sin poder fusionarse.
"""

import subprocess


def exportar(destino):
    """Exporta el catalogo usando una herramienta del sistema."""
    return subprocess.call("tar -czf " + destino + " media/", shell=True)
