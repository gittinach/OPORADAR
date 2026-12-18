"""Sonda temporal (21): ¿abre un navegador automático Valencia, Castellón, Huelva y Alicante?"""
import json, os, re
from playwright.sync_api import sync_playwright

OUT = "exploracion/m21"
os.makedirs(OUT, exist_ok=True)
SITIOS = {
    "valencia": ["https://bop.dival.es/", "https://bop.dival.es/bop/"],
    "castellon": ["https://bop.dipcas.es/PortalBOP/", "https://bop.dipcas.es/PortalBOP/boletin.do"],
    "huelva": ["https://sede.diphuelva.es/", "https://sede.diphuelva.es/portalweb/bop/", "https://www.diphuelva.es/bop/", "https://s2.diphuelva.es/portalweb/bop/"],
    "alicante": ["https://www.dip-alicante.es/bop2/"],
}
salida = {}
with sync_playwright() as p:
    nav = p.chromium.launch()
    for nombre, urls in SITIOS.items():
        for n, url in enumerate(urls):
            ctx = nav.new_context(locale="es-ES", accept_downloads=False)
            pag = ctx.new_page()
            red = []
            pag.on("response", lambda r, red=red: red.append([r.status, r.request.method, r.request.resource_type, r.url[:300]])
                   if r.request.resource_type in ("xhr", "fetch", "document") else None)
            info = {"url": url}
            try:
                r = pag.goto(url, wait_until="networkidle", timeout=45000)
                info["estado"] = r.status if r else None
            except Exception as e:  # noqa: BLE001
                info["error"] = repr(e)[:300]
            try:
                pag.wait_for_timeout(3000)
                info["final"] = pag.url
                info["titulo"] = pag.title()
                info["texto"] = pag.inner_text("body")[:6000]
                info["enlaces"] = pag.eval_on_selector_all("a", "els => els.slice(0,400).map(a => [a.innerText.trim().slice(0,90), a.getAttribute('href'), a.getAttribute('onclick')])")
                info["campos"] = pag.eval_on_selector_all("input,select,button,form", "els => els.slice(0,150).map(e => [e.tagName, e.id, e.name, e.type, (e.value||'').slice(0,60), (e.innerText||'').slice(0,60), e.getAttribute('action'), e.getAttribute('onclick')])")
                open(f"{OUT}/{nombre}-{n}.html", "w", encoding="utf-8").write(pag.content()[:400000])
            except Exception as e:  # noqa: BLE001
                info["error2"] = repr(e)[:300]
            info["red"] = red[:120]
            salida[f"{nombre}-{n}"] = info
            ctx.close()
    nav.close()
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
