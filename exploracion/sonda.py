"""Sonda temporal (4): lectores del BOCM y del BOIB sobre una copia del registro real."""
import json, os, shutil, sqlite3, sys, datetime
sys.path.insert(0, ".")
from motor.fuentes import bases, bocm, boib, cido

OUT = "exploracion/muestras4"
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
for b in (bocm, boib):
    try:
        cuenta = bases.enriquecer(c, b, get=get)
    except Exception as e:  # noqa: BLE001
        cuenta = {"error": repr(e)}
    c.commit()
    salida[b.NOMBRE] = {"cuenta": cuenta, "fichas": bases.informe(c, b.NOMBRE)}
    print(b.NOMBRE, json.dumps({k: v for k, v in cuenta.items() if k != "motivos"}, ensure_ascii=False))
salida["descargas"] = vistos
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
# Una muestra de anuncio del BOIB y otra del BOCM, tal cual llegan, para los tests.
for nombre, patron in (("boib_anuncio.html", "caib.es/eboibfront/es/2026/"), ("bocm_anuncio.xml", "CM_Orden_BOCM")):
    u = next((v["url"] for v in reversed(vistos) if patron in v["url"] and v.get("bytes") and v["url"].count("/") > 7), None)
    if u:
        open(f"{OUT}/{nombre}", "wb").write(cido.descargar(u))
for r in c.execute("SELECT fuente, referencia, substr(texto,1,6000) t FROM documento WHERE fuente IN ('BOCM','BOIB')"):
    open(f"{OUT}/texto_{r['referencia']}.txt", "w", encoding="utf-8").write(r["t"])
# v3
