"""Sonda temporal (3): PDF de bases de oposiciones con plazo abierto en el CIDO, para medir cuántas
bases dicen la tasa. Se borrará cuando haya lectores."""
import json, os, re, urllib.request, urllib.parse

OUT = "exploracion/muestras3"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "oporadar-sonda/1.0 (+https://github.com/gittinach/oporadar)"}
API = "https://api.diba.cat/dadesobertes/cido/v1/"


def get(url, limite=4_000_000):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read(limite), {"url": url, "status": r.status}
    except Exception as e:  # noqa: BLE001
        return b"", {"url": url, "error": repr(e)}


d, info = get(API + "oposicions?" + urllib.parse.urlencode({"sort": "-maxDataPublicacioDocument", "page[limit]": "120",
                                                         "filter[idEstat]": "3"}))
open(f"{OUT}/termini_obert.json", "wb").write(d)
data = [x for x in json.loads(d)["data"] if not x["attributes"]["borsaTreball"]]
docs_todos, n = {}, 0
for x in data:
    if n >= 30:
        break
    i = x["id"]
    dd, _ = get(f"{API}oposicions/{i}/documents")
    try:
        docs = [y["attributes"] for y in json.loads(dd)["data"]]
    except Exception:  # noqa: BLE001
        continue
    docs_todos[i] = docs
    for k, a in enumerate(docs):
        if "bases" not in (a.get("fase") or "").lower():
            continue
        url = a.get("urlPdf") or ""
        m = re.search(r"bop\.diba\.cat/anunci/(\d+)", url)
        if m:
            url = f"https://bop.diba.cat/anunci/descarrega-pdf/{m.group(1)}"
        pdf, inf = get(url)
        print(json.dumps(inf))
        if pdf[:4] == b"%PDF":
            open(f"{OUT}/bases_{i}_{k}.pdf", "wb").write(pdf)
            n += 1
        break
json.dump(docs_todos, open(f"{OUT}/documentos.json", "w"), ensure_ascii=False, indent=1)
