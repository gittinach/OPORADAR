"""Sonda temporal: cómo se llega al sumario de un número concreto del BOIB, BOCM y los BOP de
Alicante y Valencia. Se borrará cuando haya lectores."""
import json, os, re, urllib.request

OUT = "exploracion/muestras"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (compatible; oporadar/1.0; +https://github.com/gittinach/oporadar)"}
URLS = {
    "boib_150_es": "https://www.caib.es/eboibfront/es/2026/150",
    "boib_150_intranet": "https://intranet.caib.es/eboibfront/es/2026/150",
    "boib_home": "https://www.caib.es/eboibfront/",
    "bocm_315": "https://www.bocm.es/boletin/bocm-20261116-315",
    "bocm_home": "https://www.bocm.es/",
    "bocm_ultimo": "https://www.bocm.es/ultimo-boletin",
    "alicante_home": "https://www.dip-alicante.es/bop2/",
    "alicante_sede": "https://sede.diputacionalicante.es/bop/",
    "alicante_bop": "https://bop.diputacionalicante.es/",
    "valencia_home": "https://bop.dival.es/",
    "valencia_bop": "https://bop.dival.es/bop/drvisapi.dll",
    "valencia_sede": "https://www.dival.es/bop/",
}
info = {}
for nombre, url in URLS.items():
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=40) as r:
            data = r.read(600_000)
            info[nombre] = {"url": url, "final": r.geturl(), "status": r.status,
                            "tipo": r.headers.get("Content-Type"), "bytes": len(data)}
            open(f"{OUT}/{nombre}.html", "wb").write(data)
    except Exception as e:  # noqa: BLE001
        info[nombre] = {"url": url, "error": repr(e)}
    print(json.dumps(info[nombre], ensure_ascii=False))
json.dump(info, open(f"{OUT}/info.json", "w"), ensure_ascii=False, indent=1)
