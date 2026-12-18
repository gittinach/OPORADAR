"""Sonda temporal: descarga muestras de fuentes de bases (BOP) desde GitHub Actions,
porque el entorno de desarrollo no llega a esos sitios. Se borrará cuando haya lectores."""
import json, os, urllib.request, urllib.parse

OUT = "exploracion/muestras"
os.makedirs(OUT, exist_ok=True)
UA = {"User-Agent": "oporadar-sonda/1.0 (+https://github.com/gittinach/oporadar)"}


def get(url, nombre, limite=400_000):
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=40) as r:
            data = r.read(limite)
            info = {"url": url, "status": r.status, "tipo": r.headers.get("Content-Type"), "bytes": len(data)}
    except Exception as e:  # noqa: BLE001
        data, info = b"", {"url": url, "error": repr(e)}
    with open(os.path.join(OUT, nombre), "wb") as f:
        f.write(data)
    print(json.dumps(info, ensure_ascii=False))
    return data, info


API = "https://api.diba.cat/dadesobertes/cido/v1/"
d, _ = get(API + "oposicions?" + urllib.parse.urlencode({"sort": "-maxDataPublicacioDocument", "page[limit]": "20",
                                                         "filter[idEstat]": "1"}), "cido_oposicions.json")
try:
    js = json.loads(d)
    ids = [x["id"] for x in js.get("data", [])][:4]
    for i in ids:
        dd, _ = get(f"{API}oposicions/{i}/documents", f"cido_docs_{i}.json")
        try:
            docs = json.loads(dd).get("data", [])
            for k, doc in enumerate(docs[:2]):
                a = doc.get("attributes", {})
                for campo in ("urlHtml", "urlPdf"):
                    if a.get(campo):
                        ext = "html" if campo == "urlHtml" else "pdf"
                        get(a[campo], f"cido_{i}_{k}.{ext}", 2_000_000)
                        break
        except Exception as e:  # noqa: BLE001
            print("docs", i, repr(e))
except Exception as e:  # noqa: BLE001
    print("cido", repr(e))

get("http://www.diba.cat/cido/rss/bopbdiari_alocal.xml", "bopb_rss_alocal.xml")
