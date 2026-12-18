"""Sonda temporal (13): portadas de los BOP de S. C. Tenerife, Gipuzkoa, Ciudad Real, Albacete y Cáceres."""
import json, os, re, urllib.request

OUT = "exploracion/m14"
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
    "cac_consultas.js": "https://bop.dip-caceres.es/bop/js/consultas.js",
    "alb_webbop.html": "https://www.dipualba.es/WebBop",
    "gip_acceso.html": "https://egoitza.gipuzkoa.eus/es/bog/acceso-boletin",
    "gip_dia.html": "https://egoitza.gipuzkoa.eus/gao-bog/castell/bog/2026/11/17/bc261117.htm",
    "cre_http.html": "http://bop.dipucr.es/",
    "cre_www.html": "https://www.dipucr.es/bop",
    "tfe_main.html": "https://www.bopsantacruzdetenerife.es/bopsc2/main1.php",
    "tfe_sum.html": "https://www.bopsantacruzdetenerife.es/bopsc2/sumario.php?codigopub=1&fecha_mas_reciente=2026-11-18",
    "pal_sum.html": "https://www.boplaspalmas.net/nbop2/sumario.php?codigopub=1&fecha_mas_reciente=2026-11-02",
}
for n, u in URLS.items():
    get(n, u)
json.dump(info, open(f"{OUT}/info.json", "w"), indent=1, ensure_ascii=False)
