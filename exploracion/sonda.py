"""Sonda temporal (15): Gipuzkoa sobre el registro; JSON de Cáceres; PDF entero de Canarias."""
import json, os, re, shutil, sqlite3, sys, time, urllib.request
sys.path.insert(0, ".")
from motor.fuentes import bases, bop, cido

OUT = "exploracion/m15"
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


for b in (bop.gipuzkoa,):
    try:
        cuenta = bases.enriquecer(c, b, get=get)
    except Exception as e:  # noqa: BLE001
        cuenta = {"error": repr(e)}
    c.commit()
    salida[b.NOMBRE] = {"cuenta": cuenta, "fichas": bases.informe(c, b.NOMBRE)}
    print(b.NOMBRE, json.dumps({k: v for k, v in cuenta.items() if k != "motivos"}, ensure_ascii=False))

try:
    j = get("https://bop.dip-caceres.es/bop/services/anuncios/fechaPublicacion?fechaPublic=11/17/2026")
    open(f"{OUT}/cac_dia.json", "wb").write(j)
    datos = json.loads(j)["data"]
    csv = next((x for x in datos if "orrejoncillo" in json.dumps(x)), datos[0])
    open(f"{OUT}/cac_item.json", "w").write(json.dumps(csv, ensure_ascii=False, indent=1))
    clave = csv.get("csv") or csv.get("tituloAnuncio", "")[:12]
    open(f"{OUT}/cac_anuncio.json", "wb").write(get("https://bop.dip-caceres.es/bop/services/anuncios/contenidoHtmlIdAnuncio?csv=" + str(clave)))
except Exception as e:  # noqa: BLE001
    salida["caceres"] = repr(e)

for nombre, url, busca in (("pal", "https://www.boplaspalmas.net/boletines/2026/2-11-26/2-11-26.pdf", "dico de empresa"),
                           ("tfe", "https://www.bopsantacruzdetenerife.es/boletines/2026/18-11-26/18-11-26.pdf", "Valle Gran Rey")):
    t0 = time.time()
    try:
        pdf = get(url, 80_000_000)
        txt = cido.texto_pdf(pdf)
        pos = [m.start() for m in re.finditer(busca, txt)]
        salida[nombre] = {"bytes": len(pdf), "seg": round(time.time() - t0, 1), "texto": len(txt), "pos": pos[:10]}
        k = pos[1] if len(pos) > 1 else (pos[0] if pos else 0)
        open(f"{OUT}/{nombre}_trozo.txt", "w", encoding="utf-8").write(txt[:5000] + "\n=====\n" + txt[max(0, k - 2500):k + 4000])
    except Exception as e:  # noqa: BLE001
        salida[nombre] = {"error": repr(e)}
    print(nombre, salida[nombre])
salida["descargas"] = vistos
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
