"""Sonda temporal (5): portadas de los BOP de Sevilla, Huelva, A Coruña y Granada."""
import json, os, re, urllib.request, urllib.parse

OUT = "exploracion/m6"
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
    "sev_dia.html": "https://bopsevilla.dipusevilla.es/publica/consulta-de-bops/buscador/BOP-23-10-2026/",
    "gra_dia.html": "https://bop.dipgra.es/publica/consulta-de-bops/buscador/BOP-16-11-2026/",
    "hue_jsp.html": "https://sede.diphuelva.es/opencms/system/modules/gsede/elements/contenido/BOP.jsp",
    "cor_dia2.html": "https://bop.dacoruna.gal/bopportal/cambioBoletin?fechaInput=15/10/2026",
}
for n, u in URLS.items():
    get(n, u)
json.dump(info, open(f"{OUT}/info.json", "w"), indent=1, ensure_ascii=False)

import html as _h
t = open(f"{OUT}/cor_dia2.html", encoding="utf-8", errors="replace").read() if os.path.exists(f"{OUT}/cor_dia2.html") else ""
i = t.find("Oleiros")
m = re.findall(r'href = "(\d{4}_\d+\.html)"', t[i:i + 6000] if i > 0 else t)
if m:
    get("cor_anuncio.html", "https://bop.dacoruna.gal/bopportal/publicado/2026/10/15/" + m[0])
json.dump(info, open(f"{OUT}/info.json", "w"), indent=1, ensure_ascii=False)
