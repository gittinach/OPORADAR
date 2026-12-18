"""Sonda temporal (13): portadas de los BOP de S. C. Tenerife, Gipuzkoa, Ciudad Real, Albacete y Cáceres."""
import json, os, re, urllib.request

OUT = "exploracion/m13"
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
    "tfe_home.html": "https://www.bopsantacruzdetenerife.es/",
    "tfe_bop.html": "https://www.bopsantacruzdetenerife.es/bopsc2/index.php",
    "gip_home.html": "https://egoitza.gipuzkoa.eus/es/bog",
    "gip_gao.html": "https://egoitza.gipuzkoa.eus/gao-bog/castell/index.htm",
    "cre_home.html": "https://bop.dipucr.es/",
    "alb_home.html": "https://www.dipualba.es/bop/",
    "alb_main.html": "https://www.dipualba.es/Main/boletin.aspx",
    "cac_home.html": "https://bop.dip-caceres.es/bop/",
    "cac_www.html": "https://bop.dip-caceres.es/",
}
for n, u in URLS.items():
    get(n, u)
json.dump(info, open(f"{OUT}/info.json", "w"), indent=1, ensure_ascii=False)
