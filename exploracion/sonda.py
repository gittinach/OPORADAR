"""Sonda temporal (32): estructura de los boletines de Alicante (PDF entero), Ciudad Real y Albacete."""
import json, os, re, ssl, subprocess, sys, urllib.request
sys.path.insert(0, ".")
from motor.fuentes import cido

OUT = "exploracion/m32"
os.makedirs(OUT, exist_ok=True)
salida = {}
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Accept-Language": "es-ES,es;q=0.9"}


def pide(u, ctx=None, n=40_000_000):
    with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=60, context=ctx) as r:
        return r.status, r.url, r.read(n)


def guarda():
    json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def texto(h):
    return re.sub(r"<[^>]+>|\s+", " ", re.sub(r"(?s)<(script|style)[^>]*>.*?</\1>", "", h))


def enlaces(h, n=80):
    vistos, out = set(), []
    for m in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', h, re.S | re.I):
        k = re.sub(r"\d+", "N", m.group(1))
        if k not in vistos:
            vistos.add(k)
            out.append([re.sub(r"<[^>]+>|\s+", " ", m.group(2)).strip()[:70], m.group(1)[:200]])
    return out[:n]


# Alicante
for u in ("https://www.dip-alicante.es/bop2/pdftotal/2026/10/28_205/bop.pdf", "https://www.dip-alicante.es/bop2/pdftotal/2026/09/25_183/bop.pdf"):
    try:
        e, final, d = pide(u)
        lay = cido.texto_pdf(d).split("\f")
        raw = cido.texto_pdf(d, layout=False).split("\f")
        salida["ali " + u[-20:]] = [e, len(d), len(lay), d[:5].decode("latin-1")]
        if "205" in u:
            with open(f"{OUT}/alicante-layout.txt", "w", encoding="utf-8") as f:
                for i in list(range(0, 6)) + [len(lay) // 2, len(lay) - 2]:
                    f.write(f"\n=====PAG {i}=====\n" + lay[i][:5000])
            with open(f"{OUT}/alicante-raw.txt", "w", encoding="utf-8") as f:
                for i in list(range(0, 6)) + [len(raw) // 2]:
                    f.write(f"\n=====PAG {i}=====\n" + raw[i][:4000])
            salida["ali cabeceras"] = [[i, next((l.strip() for l in p.split("\n") if l.strip()), "")[:110]] for i, p in enumerate(lay[:40])]
    except Exception as ex:  # noqa: BLE001
        salida["ali " + u[-20:]] = repr(ex)[:300]
    guarda()
for u in ("https://www.dip-alicante.es/bop2/pdftotal/2026/10/28_205/", "https://www.dip-alicante.es/bop2/default.asp", "https://www.dip-alicante.es/bop2/index.asp", "https://www.dip-alicante.es/bop2/bop.asp"):
    try:
        e, final, d = pide(u)
        h = d.decode("latin-1")
        salida["ali " + u[-18:]] = [e, final, texto(h)[:500], enlaces(h, 30)]
    except Exception as ex:  # noqa: BLE001
        salida["ali " + u[-18:]] = repr(ex)[:200]
guarda()

# Ciudad Real
try:
    ctx = ssl.create_default_context()
    der = urllib.request.urlopen("http://secure.globalsign.com/cacert/gsgccr46alphasslca2025.crt", timeout=30).read()
    ctx.load_verify_locations(cadata=der)
    e, final, d = pide("https://bop.dipucr.es/bop/2026/11/06", ctx)
    h = d.decode("iso-8859-15", "replace")
    open(f"{OUT}/ciudadreal-dia.html", "w", encoding="utf-8").write(h[:400000])
    i = h.find("Sumario")
    salida["cr dia"] = [e, final, len(d), re.search(r"charset=([\w-]+)", h) and re.search(r"charset=([\w-]+)", h).group(1), h[i:i + 2500]]
    pdfs = re.findall(r'href="(https://se1\.dipucr\.es:4443/[^"]+doc=\d+)"', h)
    salida["cr pdfs"] = [len(pdfs), pdfs[:3]]
    for nombre, c in (("con intermedio", ctx), ("normal", None)):
        try:
            e, final, d = pide(pdfs[1].replace("&amp;", "&"), c)
            salida["cr pdf " + nombre] = [e, len(d), d[:5].decode("latin-1"), cido.texto_pdf(d)[:900]]
        except Exception as ex:  # noqa: BLE001
            salida["cr pdf " + nombre] = repr(ex)[:300]
    e, final, d = pide("https://bop.dipucr.es/bop/2026/11/07", ctx)
    salida["cr dia sin boletin"] = [e, final, texto(d.decode("iso-8859-15", "replace"))[900:1400]]
except Exception as ex:  # noqa: BLE001
    salida["cr error"] = repr(ex)[:400]
guarda()

# Albacete
for u in ("https://bop.dipualba.es/",):
    try:
        e, final, d = pide(u)
        h = d.decode("utf-8", "replace")
        open(f"{OUT}/albacete.html", "w", encoding="utf-8").write(h[:400000])
        salida["alb"] = [e, final, len(d), texto(h)[:2500], enlaces(h, 70)]
    except urllib.error.HTTPError as ex:
        salida["alb"] = [ex.code, dict(ex.headers), ex.read(500).decode("utf-8", "replace")]
    except Exception as ex:  # noqa: BLE001
        salida["alb"] = repr(ex)[:300]
guarda()
