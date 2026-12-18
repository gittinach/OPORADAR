"""Sonda temporal (20): Canarias (PDF entero recortado por el sumario) sobre una copia del registro."""
import re, datetime, json, os, shutil, sqlite3, sys
sys.path.insert(0, ".")
from motor.fuentes import bases, bop, cido

OUT = "exploracion/m20"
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


for b, f in ((bop.las_palmas, datetime.date(2026, 12, 4)), (bop.tenerife, datetime.date(2026, 11, 18))):
    try:
        a = b.anuncios(f, None, get)
        salida["diag " + b.NOMBRE] = [{k: (v if k != "texto" else [len(v), v[:160], v[-160:]]) for k, v in x.items()} for x in a]
        for x in a[:60]:
            if re.search("plaza|selectiv", x["titulo"]):
                open(f"{OUT}/{x['id']}.txt", "w", encoding="utf-8").write(x["texto"][:3000] + "\n.....\n" + x["texto"][-2500:])
    except Exception as e:  # noqa: BLE001
        salida["diag " + b.NOMBRE] = repr(e)
    try:
        cuenta = bases.enriquecer(c, b, get=get)
    except Exception as e:  # noqa: BLE001
        cuenta = {"error": repr(e)}
    c.commit()
    salida[b.NOMBRE] = {"cuenta": cuenta, "fichas": bases.informe(c, b.NOMBRE)}
    print(b.NOMBRE, json.dumps({k: v for k, v in cuenta.items() if k != "motivos"}, ensure_ascii=False))
salida["descargas"] = vistos
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
