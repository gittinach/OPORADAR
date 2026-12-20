"""Vigilante de los boletines: comprueba cada día que cada web se sigue leyendo.

Las webs de los boletines cambian sin avisar. Si un lector deja de funcionar no publica datos
malos (cada dato lleva su cita literal), pero las fichas nuevas de esa provincia se quedarían en
«Consultar bases» sin que nadie se enterase. El vigilante abre, con cada lector, un boletín
reciente y lee un anuncio. El resultado queda en datos/salud.json; si una fuente falla dos días
seguidos, `--avisar` termina con error para que GitHub mande un correo.

    python -m motor.vigilante            # comprueba y escribe datos/salud.json
    python -m motor.vigilante --avisar   # no comprueba: falla si hay fuentes caídas dos días
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from typing import Callable

from .fuentes import bases, bocm, boib, bop, bop_navegador, cido, pag

SALIDA = "datos/salud.json"
DIAS_ATRAS = 10
AVISO_TRAS = 2      # días seguidos de fallo antes de avisar


def comprobar(boletin, hoy: datetime.date, get: Callable[[str], bytes] = cido.descargar) -> dict:
    """Busca hacia atrás un día con boletín y lee un anuncio de convocatoria (o el primero)."""
    ultimo_error = "ningún boletín en los últimos días"
    for k in range(DIAS_ATRAS):
        dia = hoy - datetime.timedelta(days=k)
        try:
            anuncios = boletin.anuncios(dia, None, get)
        except Exception as e:  # noqa: BLE001 - cualquier fallo de la web cuenta
            ultimo_error = f"{dia}: {e!r}"[:200]
            continue
        if len(anuncios) < 3:
            continue
        elegido = next((a for a in anuncios if bases.CONVOCA_RX.search(a["titulo"])), anuncios[0])
        try:
            texto = boletin.texto(elegido, get)
        except Exception as e:  # noqa: BLE001
            return {"estado": "fallo", "detalle": f"{dia}: no se pudo leer un anuncio ({e!r})"[:200]}
        if len(texto) < 200:
            return {"estado": "fallo", "detalle": f"{dia}: el anuncio «{elegido['titulo'][:60]}» salió vacío"}
        return {"estado": "ok", "detalle": f"{dia}: {len(anuncios)} anuncios"}
    return {"estado": "fallo", "detalle": ultimo_error}


def comprobar_cido(get: Callable[[str], bytes] = cido.descargar) -> dict:
    try:
        datos = json.loads(get(cido.API + "oposicions?page[limit]=5&sort=-maxDataPublicacioDocument"))["data"]
    except Exception as e:  # noqa: BLE001
        return {"estado": "fallo", "detalle": repr(e)[:200]}
    ok = bool(datos) and "institucioDesenvolupat" in datos[0].get("attributes", {})
    return {"estado": "ok" if ok else "fallo", "detalle": f"{len(datos)} plazas" if ok else "respuesta sin plazas"}


def vigilar(hoy: datetime.date, anterior: dict | None = None, get: Callable[[str], bytes] = cido.descargar,
            get_pag: Callable[[], bytes] = pag.descargar) -> dict:
    antes = {f["fuente"]: f for f in (anterior or {}).get("fuentes", [])}
    fuentes = [dict(comprobar_cido(get), fuente="CIDO"), dict(pag.comprobar(get_pag), fuente=pag.NOMBRE)]
    for b in (bocm, boib) + bop.TODOS + bop_navegador.TODOS:
        fuentes.append(dict(comprobar(b, hoy, get), fuente=b.NOMBRE))
    for f in fuentes:
        previo = antes.get(f["fuente"], {})
        if f["estado"] == "ok":
            f["dias_fallando"] = 0
        elif previo.get("fecha") == hoy.isoformat():
            f["dias_fallando"] = max(1, previo.get("dias_fallando", 0))     # segunda ejecución del mismo día
        else:
            f["dias_fallando"] = previo.get("dias_fallando", 0) + 1
        f["fecha"] = hoy.isoformat()
    return {"fecha": hoy.isoformat(), "fuentes": fuentes}


def caidas(salud: dict) -> list[dict]:
    return [f for f in salud.get("fuentes", []) if f.get("dias_fallando", 0) >= AVISO_TRAS]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Comprueba que los boletines se siguen leyendo")
    ap.add_argument("--salida", default=SALIDA)
    ap.add_argument("--avisar", action="store_true", help="solo mira el último resultado; falla si hay fuentes caídas")
    a = ap.parse_args(argv)
    anterior = None
    if os.path.exists(a.salida):
        with open(a.salida, encoding="utf-8") as f:
            anterior = json.load(f)
    if a.avisar:
        malas = caidas(anterior or {})
        for f in malas:
            print(f"::error::{f['fuente']} lleva {f['dias_fallando']} días sin poder leerse: {f['detalle']}")
        return 1 if malas else 0
    salud = vigilar(datetime.date.today(), anterior)
    os.makedirs(os.path.dirname(a.salida) or ".", exist_ok=True)
    with open(a.salida, "w", encoding="utf-8") as f:
        json.dump(salud, f, ensure_ascii=False, indent=1)
    for x in salud["fuentes"]:
        marca = "ok   " if x["estado"] == "ok" else "FALLO"
        print(f"{marca} {x['fuente']}: {x['detalle']}")
        if x["estado"] != "ok":
            print(f"::warning::{x['fuente']} no se ha podido leer hoy: {x['detalle']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
