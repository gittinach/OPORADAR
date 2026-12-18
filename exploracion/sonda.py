"""Sonda temporal (12): Toledo sobre una copia del registro; tamaño del PDF entero de Las Palmas."""
import json, os, shutil, sqlite3, sys, time, urllib.request
sys.path.insert(0, ".")
from motor.fuentes import bases, bop, cido

OUT = "exploracion/m12"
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
for b in (bop.toledo,):
    try:
        cuenta = bases.enriquecer(c, b, get=get)
    except Exception as e:  # noqa: BLE001
        cuenta = {"error": repr(e)}
    c.commit()
    salida[b.NOMBRE] = {"cuenta": cuenta, "fichas": bases.informe(c, b.NOMBRE)}
    print(b.NOMBRE, json.dumps({k: v for k, v in cuenta.items() if k != "motivos"}, ensure_ascii=False))
t0 = time.time()
try:
    req = urllib.request.Request("https://www.boplaspalmas.net/boletines/2026/02-11-26/02-11-26.pdf", headers=cido.UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        pdf = r.read(60_000_000)
    txt = cido.texto_pdf(pdf)
    i = txt.find("Médico de empresa")
    j = txt.find("Médico de empresa", i + 2000)
    salida["laspalmas"] = {"bytes": len(pdf), "seg": round(time.time() - t0, 1), "texto": len(txt), "pos": [i, j]}
    open(f"{OUT}/pal_trozo.txt", "w", encoding="utf-8").write(txt[:6000] + "\n=====\n" + txt[max(0, j - 1500):j + 5000])
except Exception as e:  # noqa: BLE001
    salida["laspalmas"] = {"error": repr(e)}
print(salida["laspalmas"])
salida["descargas"] = vistos
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
