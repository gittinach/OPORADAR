"""Sonda temporal (2): sumario de un número del BOIB y del BOCM y un anuncio de cada uno."""
import json, os, re, urllib.request

OUT = "exploracion/muestras2"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (compatible; oporadar/1.0; +https://github.com/gittinach/oporadar)"}
info = {}


def get(nombre, url, limite=3_000_000, guardar=True):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read(limite)
            info[nombre] = {"url": url, "final": r.geturl(), "status": r.status,
                            "tipo": r.headers.get("Content-Type"), "bytes": len(data)}
    except Exception as e:  # noqa: BLE001
        data, info[nombre] = b"", {"url": url, "error": repr(e)}
    if guardar and data:
        open(f"{OUT}/{nombre}", "wb").write(data)
    print(json.dumps(info[nombre], ensure_ascii=False))
    return data.decode("utf-8", "replace")


# BOIB: mes de noviembre → número 150 → sección de personal → un anuncio
mes = get("boib_mes10.html", "https://www.caib.es/eboibfront/es/2026/mes/10")
m = re.search(r'href="(/eboibfront/es/2026/(\d+)/?)"[^>]*>\s*(?:<[^>]+>\s*)*150\b', mes)
if not m:
    cands = re.findall(r'href="(/eboibfront/\w+/2026/(\d+)/?)"', mes)
    print("boib candidatos", cands[:40])
if m:
    num = get("boib_150.html", "https://www.caib.es" + m.group(1))
    enlaces = sorted(set(re.findall(r'href="(/eboibfront/[^"]+)"', num)))
    json.dump(enlaces, open(f"{OUT}/boib_150_enlaces.json", "w"), indent=1)
    sec = [e for e in enlaces if re.search(r"seccio|seccion", e)]
    for k, e in enumerate(sec[:6]):
        s = get(f"boib_150_sec{k}.html", "https://www.caib.es" + e)
get("boib_rss.xml", "https://www.caib.es/eboibfront/indexrss.do?lang=es")

# BOCM: calendario de la portada → nid del 16/11/2026 → sumario
home = get("bocm_home.html", "https://www.bocm.es/", 6_000_000, guardar=False)
m = re.search(r'"16_11_2026":\{"nid":"(\d+)"', home)
print("bocm nid", m and m.group(1))
open(f"{OUT}/bocm_home_cola.txt", "w").write(home[-3000:])
ej = re.findall(r'"\d+_1[12]_2026":\{[^}]+\}', home)[:5]
print(ej)
if m:
    dia = get("bocm_dia.html", f"https://www.bocm.es/node/{m.group(1)}")
    enlaces = sorted(set(re.findall(r'href="([^"]+)"', dia)))
    json.dump(enlaces, open(f"{OUT}/bocm_dia_enlaces.json", "w"), indent=1)
json.dump(info, open(f"{OUT}/info.json", "w"), ensure_ascii=False, indent=1)
