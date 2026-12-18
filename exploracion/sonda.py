"""Sonda temporal (3): XML del sumario del BOCM y sus anuncios de personal local; número del BOIB."""
import json, os, re, urllib.request

OUT = "exploracion/muestras3"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (compatible; oporadar/1.0; +https://github.com/gittinach/oporadar)"}
info = {}


def get(nombre, url, limite=3_000_000):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read(limite)
            info[nombre] = {"url": url, "final": r.geturl(), "status": r.status,
                            "tipo": r.headers.get("Content-Type"), "bytes": len(data)}
    except Exception as e:  # noqa: BLE001
        data, info[nombre] = b"", {"url": url, "error": repr(e)}
    if data:
        open(f"{OUT}/{nombre}", "wb").write(data)
    print(json.dumps(info[nombre], ensure_ascii=False))
    return data


x = get("bocm_sumario.xml", "https://www.bocm.es/boletin/CM_Boletin_BOCM/2026/11/16/BOCM-20261116275.xml").decode("utf-8", "replace")
loc = get("bocm_local.html", "https://www.bocm.es/boletin-completo/bocm-20261116/275/iii.-administraci%C3%B3n-local-ayuntamientos").decode("utf-8", "replace")
json.dump(sorted(set(re.findall(r'href="([^"]+)"', loc))), open(f"{OUT}/bocm_local_enlaces.json", "w"), indent=1)
urls = re.findall(r"https?://www\.bocm\.es/[^\s<\"]+", x)
json.dump(urls[:400], open(f"{OUT}/bocm_sumario_urls.json", "w"), indent=1)
n = 0
for u in urls:
    if n >= 4:
        break
    if re.search(r"\.(xml|XML)$", u) and "Orden" in u:
        get(f"bocm_anuncio_{n}.xml", u)
        n += 1
pdfs = [u for u in urls if u.lower().endswith(".pdf")]
if pdfs:
    get("bocm_anuncio_0.pdf", pdfs[len(pdfs) // 2])

mes = get("boib_mes10.html", "https://www.caib.es/eboibfront/es/2026/mes/10").decode("utf-8", "replace")
m = re.search(r'href="(/eboibfront/es/2026/\d+/)" title="BOIB ordinario del dia 21"', mes)
print("boib 21", m and m.group(1))
if m:
    num = get("boib_num.html", "https://www.caib.es" + m.group(1)).decode("utf-8", "replace")
    enlaces = sorted(set(re.findall(r'href="(/eboibfront/[^"]+)"', num)))
    json.dump(enlaces, open(f"{OUT}/boib_num_enlaces.json", "w"), indent=1)
    sec = [e for e in enlaces if re.search(r"secci", e)]
    for k, e in enumerate(sec[:6]):
        s = get(f"boib_sec{k}.html", "https://www.caib.es" + e).decode("utf-8", "replace")
        if k == 1 or "personal" in e:
            json.dump(sorted(set(re.findall(r'href="(/eboibfront/[^"]+)"', s))), open(f"{OUT}/boib_sec{k}_enlaces.json", "w"), indent=1)
json.dump(info, open(f"{OUT}/info.json", "w"), ensure_ascii=False, indent=1)
