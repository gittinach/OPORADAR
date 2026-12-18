"""Sonda temporal (5): portadas de los BOP de Sevilla, Huelva, A Coruña y Granada."""
import json, os, re, urllib.request, urllib.parse

OUT = "exploracion/m5"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (compatible; oporadar/1.0; +https://github.com/gittinach/oporadar)"}
info = {}


def get(nombre, url, limite=2_000_000):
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
        if b"<html" in data[:3000].lower() or b"<!doctype" in data[:200].lower():
            t = data.decode("utf-8", "replace")
            enl = sorted(set(re.findall(r'(?:href|action|src)="([^"]+)"', t)))
            json.dump(enl, open(f"{OUT}/{nombre}.enlaces.json", "w"), indent=1)
    print(json.dumps(info[nombre], ensure_ascii=False))
    return data


URLS = {
    "sev_home.html": "https://bopsevilla.dipusevilla.es/",
    "sev_dipu.html": "https://www.dipusevilla.es/bop",
    "hue_sede.html": "https://sede.diphuelva.es/servicios/bop",
    "hue_www.html": "https://www.diphuelva.es/bop",
    "hue_s2.html": "https://s2.diphuelva.es/portalweb/bop/",
    "cor_home.html": "https://bop.dacoruna.gal/bopportal/",
    "cor_dia.html": "https://bop.dacoruna.gal/bopportal/cambioBoletin.do?fechaInput=28/10/2026",
    "cor_ult.html": "https://bop.dacoruna.gal/bopportal/ultimoBoletin.do",
    "gra_home.html": "https://bop.dipgra.es/",
    "gra_www.html": "https://www.dipgra.es/bop",
    "gra_bop.html": "https://bop.dipgra.es/bop/",
}
for n, u in URLS.items():
    get(n, u)
json.dump(info, open(f"{OUT}/info.json", "w"), indent=1, ensure_ascii=False)
