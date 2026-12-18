"""Sonda temporal (5): portadas de los BOP de Sevilla, Huelva, A Coruña y Granada."""
import json, os, re, urllib.request, urllib.parse

OUT = "exploracion/m7"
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
    "sev_det.html": "https://bopsevilla.dipusevilla.es/publica/buscador-anuncios/anuncio/Bases-generales-y-especificas-de-la-convocatoria-para-la-provision-en-turno-libre-de-una-plaza-de-Asesor-Juridico-del-Centro-Municipal-de-Informacion-a-la-Mujer-vacante-en-la-plantilla-de-personal/",
    "gra_det.html": "https://bop.dipgra.es/publica/buscador-anuncios/anuncio/DELEGACION-DE-LA-ALCALDIA-PARA-CELEBRACION-DE-MATRIMONIO-CIVIL-EXPTE5835-2026/",
}
for n, u in URLS.items():
    get(n, u)
json.dump(info, open(f"{OUT}/info.json", "w"), indent=1, ensure_ascii=False)


for n in ("sev_det.html", "gra_det.html"):
    if os.path.exists(f"{OUT}/{n}"):
        t = open(f"{OUT}/{n}", encoding="utf-8", errors="replace").read()
        base = "https://bopsevilla.dipusevilla.es" if n.startswith("sev") else "https://bop.dipgra.es"
        for k, u in enumerate([x for x in sorted(set(re.findall(r'(?:href|src)="([^"]+\.(?:pdf|xml)[^"]*)"', t))) if "sumario" not in x.lower()][:3]):
            get(f"{n[:3]}_adj{k}", u if u.startswith("http") else base + u, 600_000)
json.dump(info, open(f"{OUT}/info.json", "w"), indent=1, ensure_ascii=False)
