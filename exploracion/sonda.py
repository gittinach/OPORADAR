"""Sonda temporal (33): lectores de Ciudad Real y Alicante sobre una copia del registro; Albacete otra vez."""
import datetime, json, os, re, shutil, sqlite3, sys, time, traceback, urllib.request
sys.path.insert(0, ".")
from motor.fuentes import bases, bop, cido
from motor import vigilante

OUT = "exploracion/m33"
os.makedirs(OUT, exist_ok=True)
shutil.copy("datos/registro.sqlite", "/tmp/copia.sqlite")
c = sqlite3.connect("/tmp/copia.sqlite")
c.row_factory = sqlite3.Row
salida = {}
get = cido.descargar


def guarda():
    json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


for b, f, n in ((bop.ciudad_real, datetime.date(2026, 11, 6), 215), (bop.alicante, datetime.date(2026, 10, 28), 205)):
    try:
        t0 = time.time()
        a = b.anuncios(f, n, get)
        salida["diag " + b.NOMBRE] = [len(a), round(time.time() - t0)] + [[x["organismo"], x["titulo"][:110], len(x.get("texto", ""))] for x in a if bases.CONVOCA_RX.search(x["titulo"])][:12]
        k = 0
        for x in a:
            if re.search(r"(?i)bases|plaza|selectiv", x["titulo"]) and k < 4:
                k += 1
                t = b.texto(x, get)
                open(f"{OUT}/{re.sub(r'[^A-Za-z0-9-]', '_', x['id'])}.txt", "w", encoding="utf-8").write(x["organismo"] + " | " + x["titulo"] + f" | {len(t)}\n=====\n" + t[:1800] + "\n.....\n" + t[-900:])
    except Exception:  # noqa: BLE001
        salida["diag " + b.NOMBRE] = traceback.format_exc()[-1500:]
    try:
        cuenta = bases.enriquecer(c, b, get=get)
    except Exception:  # noqa: BLE001
        cuenta = {"error": traceback.format_exc()[-1500:]}
    c.commit()
    salida[b.NOMBRE] = {"cuenta": cuenta, "fichas": bases.informe(c, b.NOMBRE)}
    try:
        salida["vigilante " + b.NOMBRE] = vigilante.comprobar(b, datetime.date.today(), get)
    except Exception:  # noqa: BLE001
        salida["vigilante " + b.NOMBRE] = traceback.format_exc()[-800:]
    guarda()

UA = {**cido.UA, "Accept-Language": "es-ES,es;q=0.9"}
for nombre, u in (("ali index", "https://www.dip-alicante.es/bop2/index.asp"), ("alb", "https://bop.dipualba.es/"), ("alb http", "http://bop.dipualba.es/")):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=120) as r:
            d = r.read(400000)
            salida[nombre] = [r.status, r.url, len(d), d[:3000].decode("latin-1")]
            open(f"{OUT}/{nombre.replace(' ', '-')}.html", "wb").write(d)
    except urllib.error.HTTPError as ex:
        salida[nombre] = [ex.code, dict(ex.headers), ex.read(400).decode("utf-8", "replace")]
    except Exception as ex:  # noqa: BLE001
        salida[nombre] = repr(ex)[:300]
    guarda()
