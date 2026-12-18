"""Sonda temporal (9): portadas de los BOP de Toledo, Castellón, Las Palmas y Cuenca."""
import json, os, re, urllib.request

OUT = "exploracion/m11"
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
    "tol_dia.html": "https://bop.diputoledo.es/webEbop/ebopResumen.jsp?publication_date=26/10/2026&publication_date_to=26/10/2026",
    "pal_sum.html": "https://www.boplaspalmas.net/nbop2/sumario.php?codigopub=1&fecha_mas_reciente=2026-11-02",
}
for n, u in URLS.items():
    get(n, u)
json.dump(info, open(f"{OUT}/info.json", "w"), indent=1, ensure_ascii=False)
