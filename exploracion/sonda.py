"""Sonda temporal (22): segundo paso con navegador en Valencia, Castellón y Huelva."""
import json, os, re, sys, urllib.request
sys.path.insert(0, ".")
from motor.fuentes import cido
from playwright.sync_api import sync_playwright

OUT = "exploracion/m22"
os.makedirs(OUT, exist_ok=True)
salida = {}


def paso(nombre, f):
    try:
        salida[nombre] = f()
    except Exception as e:  # noqa: BLE001
        salida[nombre] = "ERROR " + repr(e)[:500]


def campos(pag):
    return pag.eval_on_selector_all("input,select,button", "els => els.filter(e => e.type != 'hidden').slice(0,80).map(e => [e.tagName, e.id, e.type, (e.value||'').slice(0,40), (e.innerText||'').slice(0,40)])")


with sync_playwright() as p:
    nav = p.chromium.launch()
    # ---------- Valencia
    ctx = nav.new_context(locale="es-ES")
    pag = ctx.new_page()
    red = []
    pag.on("response", lambda r: red.append([r.status, r.request.method, r.url[:200]]) if r.request.resource_type in ("xhr", "fetch", "document") else None)
    paso("val abrir", lambda: pag.goto("https://bop.dival.es/bop/", wait_until="networkidle", timeout=60000).status)

    def castellano():
        pag.click("a:text-is('CAS')")
        pag.wait_for_load_state("networkidle")
        pag.wait_for_timeout(1500)
        return pag.inner_text("body")[:200]
    paso("val cas", castellano)

    def buscar():
        for campo in ("#filtroCalendarioIni_input", "#filtroCalendarioFin_input"):
            pag.fill(campo, "30/10/2026")
            pag.press(campo, "Tab")
        pag.click("#buscarBtn")
        pag.wait_for_load_state("networkidle")
        pag.wait_for_timeout(2500)
        return pag.inner_text("body")[900:2600]
    paso("val buscar", buscar)

    def cien():
        pag.select_option("select[name='list_rppDD'] >> nth=0", "100")
        pag.wait_for_load_state("networkidle")
        pag.wait_for_timeout(2500)
        return pag.evaluate("""() => { let ent = ''; const out = [];
            for (const e of document.querySelectorAll('.entidad, .anuncio')) {
              if (e.classList.contains('entidad')) { ent = e.innerText.trim(); continue; }
              const a = e.querySelector('.sumario a'); const k = e.querySelector('[data-a2a-url]');
              out.push([ent, a ? a.innerText.trim().slice(0,200) : '', k ? k.getAttribute('data-a2a-url') : '', (e.querySelector('.info')||{}).innerText||'']);
            } return out; }""")
    paso("val lista", cien)
    paso("val paginas", lambda: pag.inner_text(".ui-paginator-current >> nth=0"))
    paso("val campos", lambda: campos(pag))
    salida["val red"] = red[-25:]
    lista = salida.get("val lista") if isinstance(salida.get("val lista"), list) else []
    conv = [x for x in lista if re.search(r"(?i)bases|convocat|plaza|plaça|places", x[1])][:3]

    def bajar(url, con):
        if con == "navegador":
            r = ctx.request.get(url, timeout=60000)
            d = r.body()
            cab = dict(r.headers)
        else:
            d = cido.descargar(url, 20_000_000)
            cab = {}
        return [len(d), d[:8].decode("latin-1"), cab.get("content-type"), cido.texto_pdf(d)[:700]]
    for k, x in enumerate(conv):
        u = x[2].replace("&amp;", "&")
        paso(f"val pdf{k} navegador", lambda: bajar(u, "navegador"))
        paso(f"val pdf{k} directo", lambda: bajar(u, "directo"))
        paso(f"val pdf{k} directo es", lambda: bajar(re.sub(r"lang=\w+", "lang=es", u), "directo"))
    ctx.close()

    # ---------- Castellón
    ctx = nav.new_context(locale="es-ES")
    pag = ctx.new_page()
    paso("cas abrir", lambda: pag.goto("https://bop.dipcas.es/PortalBOP/", wait_until="networkidle", timeout=60000).status)

    def sumario():
        return pag.evaluate("""() => { const f = document.querySelector('#busquedaBoletinesForm'); return f ? f.innerText.slice(0, 200000) : ''; }""")
    def anterior():
        pag.click("#busquedaBoletinesForm a:has-text('Nº 149')")
        pag.wait_for_load_state("networkidle")
        pag.wait_for_timeout(2500)
        t = sumario()
        open(f"{OUT}/castellon-149.html", "w", encoding="utf-8").write(pag.content()[:600000])
        return [t[:200], t[t.find("Sumario"):][:2500], pag.eval_on_selector_all("a[href*='descargar']", "els => els.map(a => a.href).slice(0,5)")]
    paso("cas anterior", anterior)

    def buscador():
        pag.goto("https://bop.dipcas.es/PortalBOP/buscador/", wait_until="networkidle", timeout=60000)
        pag.wait_for_timeout(1500)
        open(f"{OUT}/castellon-buscador.html", "w", encoding="utf-8").write(pag.content()[:400000])
        return [pag.inner_text("body")[:1500], campos(pag)]
    paso("cas buscador", buscador)

    def buscador_boletines():
        pag.goto("https://bop.dipcas.es/PortalBOP/", wait_until="networkidle", timeout=60000)
        pag.click("button:has-text('Buscador de boletines')")
        pag.wait_for_load_state("networkidle")
        pag.wait_for_timeout(2500)
        open(f"{OUT}/castellon-buscador-boletines.html", "w", encoding="utf-8").write(pag.content()[:400000])
        return [pag.url, pag.inner_text("body")[:1500], campos(pag)]
    paso("cas buscador boletines", buscador_boletines)
    paso("cas pdf directo", lambda: (lambda d: [len(d), cido.texto_pdf(d)[:500]])(cido.descargar("https://bop.dipcas.es/PortalBOP/api/descargarAnuncio/es/Hn0bZpIs49", 20_000_000)))
    ctx.close()

    # ---------- Huelva
    ctx = nav.new_context(locale="es-ES")
    pag = ctx.new_page()
    red = []
    pag.on("response", lambda r: red.append([r.status, r.request.method, r.request.resource_type, r.url[:250]]) if r.request.resource_type in ("xhr", "fetch", "document") else None)

    def huelva():
        r = pag.goto("https://sede.diphuelva.es/opencms/opencms/system/modules/gsede/elements/contenedores/BOP.html", wait_until="networkidle", timeout=60000)
        pag.wait_for_timeout(4000)
        open(f"{OUT}/huelva-bop.html", "w", encoding="utf-8").write(pag.content()[:400000])
        marcos = [[f.url, (f.inner_text("body")[:1500] if f != pag.main_frame else "")] for f in pag.frames]
        return [r.status, pag.url, pag.inner_text("body")[:2500], marcos,
                pag.eval_on_selector_all("a", "els => els.slice(0,200).map(a => [a.innerText.trim().slice(0,80), a.getAttribute('href')])"), campos(pag)]
    paso("hue bop", huelva)
    salida["hue red"] = red[:80]
    ctx.close()
    nav.close()
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
