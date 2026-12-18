"""Sonda temporal (9): portadas de los BOP de Toledo, Castellón, Las Palmas y Cuenca."""
import json, os, re, urllib.request

OUT = "exploracion/m10"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (compatible; oporadar/1.0; +https://github.com/gittinach/oporadar)"}
info = {}


def get(nombre, url, limite=1_500_000):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=45) as r:
            data = r.read(limite)
            info[nombre] = {"url": url, "final": r.geturl(), "status": r.status,
                            "tipo": r.headers.get("Content-Type"), "bytes": len(data)}
    except Exception as e:  # noqa: BLE001
        data, info[nombre] = b"", {"url": url, "error": repr(e)}
    if data:
        open(f"{OUT}/{nombre}", "wb").write(data)
    print(json.dumps(info[nombre], ensure_ascii=False))
    return data


URLS = {
    "tol_ebop.html": "https://bop.diputoledo.es/webEbop/ebop.jsp",
    "tol_cal.html": "https://bop.diputoledo.es/webEbop/ebopCalendar.jsp",
    "pal_main.html": "https://www.boplaspalmas.net/nbop2/main1.php",
    "pal_cab.html": "https://www.boplaspalmas.net/nbop2/cab.php",
    "cue_sede.html": "https://sede.dipucuenca.es/bop",
    "cue_www2.html": "https://www.dipucuenca.es/boletin-oficial-de-la-provincia",
    "cas_busc.html": "https://bop.dipcas.es/PortalBOP/buscador/",
}
for n, u in URLS.items():
    get(n, u)
json.dump(info, open(f"{OUT}/info.json", "w"), indent=1, ensure_ascii=False)
