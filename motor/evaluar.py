"""Mide el acierto del extractor contra el conjunto de prueba revisado a mano.

    python -m motor.evaluar            # conjunto de desarrollo (23 docs, los que sirvieron para escribir las reglas)
    python -m motor.evaluar --muestra  # muestra nueva (100 docs elegidos al azar, sin usar al escribir las reglas)

Para cada campo cuenta:
- aciertos: el sistema da el mismo valor que la revisión manual (o ambos dicen «sin dato»);
- vacíos:   el sistema no da el dato y la revisión sí lo tiene (la ficha diría «Consultar bases»);
- errores:  el sistema muestra un valor distinto del real. Es el fallo grave: debe ser 0.

Sale con código 1 si hay algún error, para poder usarlo como control en GitHub Actions.
Con --muestra solo informa: la muestra mide el acierto real y sus errores son la lista de trabajo.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter

from .extractores import boe
from .textos import normalizar

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONJUNTO = os.path.join(RAIZ, "motor", "conjunto_prueba", "boe.jsonl")
DOCUMENTOS = os.path.join(RAIZ, "tests", "fixtures", "boe")
MUESTRA = os.path.join(RAIZ, "motor", "conjunto_prueba", "muestra.jsonl")
MUESTRA_DOCS = os.path.join(RAIZ, "motor", "conjunto_prueba", "docs")
CAMPOS = ("abierta", "plazas_libre", "puestos", "plazo", "fecha_limite")


def valor(campo):
    return None if campo is None or campo.confianza == "sin_dato" else campo.valor


def puestos_sistema(res: boe.Resultado):
    return sorted((normalizar(p.denominacion), valor(p.libre)) for p in res.puestos) or None


def puestos_revision(gold: dict):
    return sorted((normalizar(p["denominacion"]), p["libre"]) for p in gold.get("puestos", [])) or None


def comparar(sistema, real) -> str:
    if sistema == real:
        return "acierto"
    if sistema is None:
        return "vacío"
    return "error"


def evaluar(conjunto: str = CONJUNTO, documentos: str = DOCUMENTOS) -> tuple[dict, list]:
    cuenta = {c: Counter() for c in CAMPOS}
    detalle = []
    with open(conjunto, encoding="utf-8") as f:
        revisados = [json.loads(linea) for linea in f if linea.strip()]
    for gold in revisados:
        with open(os.path.join(documentos, f"{gold['id']}.xml"), encoding="utf-8") as f:
            res = boe.extraer(f.read())
        pares = {"abierta": (res.abierta, gold["abierta"])}
        if gold["abierta"] and res.abierta:
            # Si en un puesto no se conocen las plazas libres, la lista no es comparable valor a valor.
            pares["puestos"] = (puestos_sistema(res), puestos_revision(gold))
            pares["plazas_libre"] = (valor(res.plazas_libre), gold.get("plazas_libre"))
            pares["plazo"] = (valor(res.plazo), gold.get("plazo"))
            pares["fecha_limite"] = (valor(res.fecha_limite), gold.get("fecha_limite"))
        for campo, (sis, real) in pares.items():
            r = comparar(sis, real)
            cuenta[campo][r] += 1
            if r != "acierto":
                detalle.append((gold["id"], campo, r, sis, real))
    return cuenta, detalle


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    muestra = "--muestra" in argv
    cuenta, detalle = evaluar(MUESTRA, MUESTRA_DOCS) if muestra else evaluar()
    print(f"{'campo':<14}{'aciertos':>10}{'vacíos':>8}{'errores':>9}{'acierto':>9}")
    for campo in CAMPOS:
        c = cuenta[campo]
        total = sum(c.values())
        pct = f"{100 * c['acierto'] / total:.0f} %" if total else "-"
        print(f"{campo:<14}{c['acierto']:>10}{c['vacío']:>8}{c['error']:>9}{pct:>9}")
    if detalle:
        print("\nDiferencias:")
        for ident, campo, r, sis, real in detalle:
            print(f"  {ident}  {campo:<13} {r:<6} sistema={sis!r}  revisión={real!r}")
    if muestra:
        return 0
    return 1 if any(c["error"] for c in cuenta.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
