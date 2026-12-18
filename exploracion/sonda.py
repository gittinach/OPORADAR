"""Sonda temporal (24): lectores de Huelva, Valencia y Castellón sobre una copia del registro."""
import datetime, json, os, re, shutil, sqlite3, sys, traceback, urllib.request
sys.path.insert(0, ".")
from motor.fuentes import bases, bop, bop_navegador, cido
from motor import vigilante

OUT = "exploracion/m24"
os.makedirs(OUT, exist_ok=True)
shutil.copy("datos/registro.sqlite", "/tmp/copia.sqlite")
c = sqlite3.connect("/tmp/copia.sqlite")
c.row_factory = sqlite3.Row
salida = {}
get = cido.descargar

try:
    with urllib.request.urlopen(urllib.request.Request("https://s2.diphuelva.es/lib/bope/anuncios_bop/ajaxAnuncios.php?tipo=2&fecha=2026-10-20", headers=cido.UA), timeout=40) as r:
        salida["hue GET"] = r.read()[:300].decode("utf-8", "replace")
except Exception as e:  # noqa: BLE001
    salida["hue GET"] = repr(e)

for b, f in ((bop.huelva, datetime.date(2026, 10, 20)), (bop_navegador.valencia, datetime.date(2026, 10, 30)), (bop_navegador.castellon, datetime.date(2026, 11, 3))):
    try:
        a = b.anuncios(f, None, get)
        salida["diag " + b.NOMBRE] = [len(a)] + [[x["organismo"], x["titulo"][:110], x["url"][-45:]] for x in a if bases.CONVOCA_RX.search(x["titulo"])][:14]
        salida["orgs " + b.NOMBRE] = sorted({x["organismo"] for x in a})[:60]
        n = 0
        for x in a:
            if re.search(r"(?i)bases|plaza|selectiv", x["titulo"]) and n < 3:
                n += 1
                t = b.texto(x, get)
                open(f"{OUT}/{re.sub(r'[^A-Za-z0-9-]', '_', x['id'])}.txt", "w", encoding="utf-8").write(x["titulo"] + "\n=====\n" + t[:2500] + "\n.....\n" + t[-1500:])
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
    json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
bop_navegador.cerrar()
