"""Sonda temporal (33): lectores de Ciudad Real y Alicante sobre una copia del registro; Albacete otra vez."""
import datetime, json, os, re, shutil, sqlite3, sys, time, traceback, urllib.request
sys.path.insert(0, ".")
from motor.fuentes import bases, bop, cido
from motor import vigilante

OUT = "exploracion/m34"
os.makedirs(OUT, exist_ok=True)
shutil.copy("datos/registro.sqlite", "/tmp/copia.sqlite")
c = sqlite3.connect("/tmp/copia.sqlite")
c.row_factory = sqlite3.Row
salida = {}
get = cido.descargar


def guarda():
    json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


try:
    salida["vigilante Alicante"] = vigilante.comprobar(bop.alicante, datetime.date.today(), get)
except Exception:  # noqa: BLE001
    salida["vigilante Alicante"] = traceback.format_exc()[-800:]
guarda()
bases.enriquecer(c, bop.alicante, get=get)
c.commit()
import motor.diario as diario
vistos = []
for f in bases.informe(c, bop.alicante.NOMBRE):
    if f["tasa"] and f["tasa"]["valor"]:
        vistos.append([f["organismo"], f["tasa"]["valor"], f["tasa"]["cita"][:600], f["bases"]])
salida["citas"] = vistos
salida["columnas"] = [r[1] for r in c.execute("pragma table_info(documento)")]
for r in c.execute("select referencia, url, texto from documento where fuente like '%Alicante%' and texto like '%150%'"):
    t = r["texto"]
    salida["relleu " + str(r["referencia"])] = [r["url"], [re.sub(r"\s+", " ", t[max(0, m.start() - 500):m.start() + 300]) for m in re.finditer(r"150", t)][:3]]
guarda()
