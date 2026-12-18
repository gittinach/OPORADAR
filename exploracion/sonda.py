"""Sonda temporal (2): oposiciones abiertas del CIDO, sus documentos (¿enlazan el BOE?) y el texto
de las bases. Se borrará cuando haya lectores."""
import json, os, subprocess, urllib.request, urllib.parse

OUT = "exploracion/muestras2"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "oporadar-sonda/1.0 (+https://github.com/gittinach/oporadar)"}
API = "https://api.diba.cat/dadesobertes/cido/v1/"


def get(url, limite=3_000_000):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read(limite), {"url": url, "status": r.status, "tipo": r.headers.get("Content-Type")}
    except Exception as e:  # noqa: BLE001
        return b"", {"url": url, "error": repr(e)}


print("pdftotext:", subprocess.run(["which", "pdftotext"], capture_output=True, text=True).stdout.strip())
resumen = {}
for estat in ("2", "3", "4"):
    d, info = get(API + "oposicions?" + urllib.parse.urlencode({"page[limit]": "3", "filter[idEstat]": estat}))
    try:
        js = json.loads(d)
        resumen[estat] = [{"estat": x["attributes"]["estat"], "titol": x["attributes"]["titol"]} for x in js["data"]]
    except Exception as e:  # noqa: BLE001
        resumen[estat] = repr(e)
json.dump(resumen, open(f"{OUT}/estats.json", "w"), ensure_ascii=False, indent=1)

d, info = get(API + "oposicions?" + urllib.parse.urlencode({"sort": "-maxDataPublicacioDocument", "page[limit]": "60",
                                                         "filter[idEstat]": "2"}))
open(f"{OUT}/abiertas.json", "wb").write(d)
print(info)
try:
    data = json.loads(d)["data"]
except Exception:  # noqa: BLE001
    data = []
docs_todos = {}
n_pdf = 0
for x in data[:25]:
    i = x["id"]
    dd, _ = get(f"{API}oposicions/{i}/documents")
    try:
        docs = json.loads(dd)["data"]
    except Exception:  # noqa: BLE001
        continue
    docs_todos[i] = [d_["attributes"] for d_ in docs]
    for k, doc in enumerate(docs):
        a = doc["attributes"]
        if n_pdf < 8 and a.get("butlleti") in ("BOPB", "BOPG", "BOPT", "BOPL", "DOGC") and \
                ("bases" in (a.get("fase") or "").lower() or "bases" in (a.get("resum") or "").lower()):
            pdf, inf = get(a["urlPdf"])
            print(inf)
            if pdf[:4] == b"%PDF":
                p = f"{OUT}/bases_{i}_{k}.pdf"
                open(p, "wb").write(pdf)
                subprocess.run(["pdftotext", "-layout", p, p[:-4] + ".txt"])
                os.remove(p)
                n_pdf += 1
            elif pdf:
                open(f"{OUT}/bases_{i}_{k}.html", "wb").write(pdf)
                n_pdf += 1
json.dump(docs_todos, open(f"{OUT}/documentos.json", "w"), ensure_ascii=False, indent=1)
