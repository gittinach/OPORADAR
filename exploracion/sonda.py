"""Sonda temporal (18): estructura de los PDF de Canarias y vigilante."""
import datetime, json, os, subprocess, sys, tempfile
sys.path.insert(0, ".")
from motor.fuentes import bop, cido
from motor import vigilante

OUT = "exploracion/m18"
os.makedirs(OUT, exist_ok=True)
salida = {}


def get(url, limite=60_000_000):
    return cido.descargar(url, limite)


def raw(pdf, *args):
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(pdf); f.flush()
        return subprocess.run(["pdftotext", *args, f.name, "-"], capture_output=True, timeout=180).stdout.decode("utf-8", "replace")


def corta(t, n=4500):
    return t[:n]

for nombre, url in (("tf-18-11", "https://www.bopsantacruzdetenerife.es/boletines/2026/18-11-26/18-11-26.pdf"),
                    ("tf-16-11", "https://www.bopsantacruzdetenerife.es/boletines/2026/16-11-26/16-11-26.pdf"),
                    ("lp-4-12", "https://www.boplaspalmas.net/boletines/2026/4-12-26/4-12-26.pdf"),
                    ("lp-26-10", "https://www.boplaspalmas.net/boletines/2026/26-10-26/26-10-26.pdf")):
    try:
        pdf = get(url)
        for modo, args in (("layout", ["-layout"]), ("raw", [])):
            if modo == "raw" and nombre.startswith("lp"):
                continue
            pags = raw(pdf, *args).split("\f")
            salida[f"{nombre} {modo} paginas"] = len(pags)
            with open(f"{OUT}/{nombre}-{modo}.txt", "w", encoding="utf-8") as f:
                for i in list(range(0, 5)) + list(range(max(5, len(pags) - 5), len(pags))):
                    f.write(f"\n=====PAG {i}=====\n" + corta(pags[i]))
            if nombre.startswith("lp"):
                e = bop.las_palmas.sumario(pags)
                d = bop.Canarias.numeros_de_pagina(pags)
                salida[nombre + " sumario"] = [[x["organismo"], x["registro"], x["titulo"][:90], x["pagina"], d.get(x["pagina"])] for x in e]
                with open(f"{OUT}/{nombre}-layout.txt", "a", encoding="utf-8") as f:
                    for i in range(5, 9):
                        f.write(f"\n=====PAG {i}=====\n" + corta(pags[i]))
            else:
                # dónde hay «ANUNCIO» + números en el modo raw
                import re
                marcas = []
                for i, p in enumerate(pags):
                    for m in re.finditer(r"\n\s*ANUNCIO[^\n]*\n\s*(\d{3,5})\s+(\d{5,8})\s*\n([^\n]*\n[^\n]*)", p):
                        marcas.append([i, m.group(1), m.group(2), m.group(3)[:120]])
                salida[f"{nombre} {modo} marcas"] = [len(marcas)] + marcas[:25]
    except Exception as e:  # noqa: BLE001
        salida[nombre] = repr(e)

try:
    salida["vigilante"] = vigilante.vigilar(datetime.date.today(), None, get)
except Exception as e:  # noqa: BLE001
    salida["vigilante"] = repr(e)
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
