"""Sonda temporal (8): lectores de BOP sobre una copia del registro real."""
import json, os, shutil, sqlite3, sys
sys.path.insert(0, ".")
from motor.fuentes import bases, bop, cido

OUT = "exploracion/m8"
os.makedirs(OUT, exist_ok=True)
shutil.copy("datos/registro.sqlite", "/tmp/copia.sqlite")
c = sqlite3.connect("/tmp/copia.sqlite")
c.row_factory = sqlite3.Row
vistos = []


def get(url):
    try:
        d = cido.descargar(url)
        vistos.append({"url": url, "bytes": len(d)})
        return d
    except Exception as e:  # noqa: BLE001
        vistos.append({"url": url, "error": repr(e)})
        raise


salida = {}
for b in bop.TODOS:
    try:
        cuenta = bases.enriquecer(c, b, get=get)
    except Exception as e:  # noqa: BLE001
        cuenta = {"error": repr(e)}
    c.commit()
    salida[b.NOMBRE] = {"cuenta": cuenta, "fichas": bases.informe(c, b.NOMBRE)}
    print(b.NOMBRE, json.dumps({k: v for k, v in cuenta.items() if k != "motivos"}, ensure_ascii=False))
salida["descargas"] = vistos
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for r in c.execute("SELECT fuente, referencia, texto t FROM documento WHERE fuente LIKE 'BOP %'"):
    open(f"{OUT}/texto_{r['referencia']}.txt", "w", encoding="utf-8").write(r["t"])
