"""Sonda temporal (25): Valencia con esperas más seguras; comprobación de la tasa en Huelva."""
import datetime, json, os, re, shutil, sqlite3, sys, traceback
sys.path.insert(0, ".")
from motor.fuentes import bases, bop, bop_navegador, cido
from motor import vigilante, diario

OUT = "exploracion/m25"
os.makedirs(OUT, exist_ok=True)
shutil.copy("datos/registro.sqlite", "/tmp/copia.sqlite")
c = sqlite3.connect("/tmp/copia.sqlite")
c.row_factory = sqlite3.Row
salida = {}
get = cido.descargar


def guarda():
    json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


# Huelva: ¿de verdad no hablan de tasa?
try:
    hu = []
    for f in (datetime.date(2026, 10, 20), datetime.date(2026, 10, 9), datetime.date(2026, 11, 6)):
        for x in bop.huelva.anuncios(f, None, get):
            if re.search(r"(?i)bases", x["titulo"]) and len(hu) < 8:
                t = bop.huelva.texto(x, get)
                hu.append([x["organismo"], x["titulo"][:80], len(t), bool(diario.MENCIONA_TASA_RX.search(t)),
                           [re.sub(r"\s+", " ", t[max(0, m.start() - 90):m.start() + 130]) for m in list(re.finditer(r"(?i)euros|€|abon|tasa|derechos", t))[:4]]])
    salida["hue tasa"] = hu
except Exception:  # noqa: BLE001
    salida["hue tasa"] = traceback.format_exc()[-1200:]
guarda()

b = bop_navegador.valencia
for f in (datetime.date(2026, 10, 30), datetime.date(2026, 11, 1)):
    try:
        a = b.anuncios(f, None, get)
        salida[f"val {f}"] = [len(a)] + [[x["organismo"], x["titulo"][:110]] for x in a if bases.CONVOCA_RX.search(x["titulo"])][:8]
        n = 0
        for x in a:
            if re.search(r"(?i)bases", x["titulo"]) and n < 3:
                n += 1
                t = b.texto(x, get)
                open(f"{OUT}/{re.sub(r'[^A-Za-z0-9-]', '_', x['id'])}.txt", "w", encoding="utf-8").write(x["titulo"] + "\n=====\n" + t[:2500] + "\n.....\n" + t[-1500:])
    except Exception:  # noqa: BLE001
        salida[f"val {f}"] = traceback.format_exc()[-1500:]
    guarda()
try:
    cuenta = bases.enriquecer(c, b, get=get)
except Exception:  # noqa: BLE001
    cuenta = {"error": traceback.format_exc()[-1500:]}
c.commit()
salida[b.NOMBRE] = {"cuenta": cuenta, "fichas": bases.informe(c, b.NOMBRE)}
guarda()
try:
    salida["vigilante"] = vigilante.comprobar(b, datetime.date.today(), get)
except Exception:  # noqa: BLE001
    salida["vigilante"] = traceback.format_exc()[-800:]
for f in (datetime.date(2026, 7, 25), datetime.date(2026, 8, 29)):
    try:
        salida[f"cas {f}"] = len(bop_navegador.castellon.anuncios(f, None, get))
    except Exception:  # noqa: BLE001
        salida[f"cas {f}"] = traceback.format_exc()[-900:]
guarda()
bop_navegador.cerrar()
