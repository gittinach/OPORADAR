"""Sonda temporal (15): Gipuzkoa sobre el registro; JSON de Cáceres; PDF entero de Canarias."""
import json, os, re, shutil, sqlite3, sys, time, urllib.request
sys.path.insert(0, ".")
from motor.fuentes import bases, bop, cido

OUT = "exploracion/m16"
os.makedirs(OUT, exist_ok=True)
shutil.copy("datos/registro.sqlite", "/tmp/copia.sqlite")
c = sqlite3.connect("/tmp/copia.sqlite")
c.row_factory = sqlite3.Row
vistos, salida = [], {}


def get(url, limite=8_000_000):
    try:
        d = cido.descargar(url, limite)
        vistos.append({"url": url, "bytes": len(d)})
        return d
    except Exception as e:  # noqa: BLE001
        vistos.append({"url": url, "error": repr(e)})
        raise


for b in (bop.gipuzkoa, bop.caceres):
    try:
        cuenta = bases.enriquecer(c, b, get=get)
    except Exception as e:  # noqa: BLE001
        cuenta = {"error": repr(e)}
    c.commit()
    salida[b.NOMBRE] = {"cuenta": cuenta, "fichas": bases.informe(c, b.NOMBRE)}
    print(b.NOMBRE, json.dumps({k: v for k, v in cuenta.items() if k != "motivos"}, ensure_ascii=False))

salida["descargas"] = vistos
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
