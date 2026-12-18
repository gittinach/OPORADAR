"""Sonda temporal (23): llegar al boletín de un día concreto en Valencia, Castellón y Huelva."""
import json, os, re, sys, urllib.request
sys.path.insert(0, ".")
from motor.fuentes import cido
from playwright.sync_api import sync_playwright

OUT = "exploracion/m23"
os.makedirs(OUT, exist_ok=True)
salida = {}


def paso(nombre, f):
    try:
        salida[nombre] = f()
    except Exception as e:  # noqa: BLE001
        salida[nombre] = "ERROR " + repr(e)[:600]


LISTA_VAL = """() => { let ent = ''; const out = [];
  for (const e of document.querySelectorAll('.entidad, .anuncio')) {
    if (e.classList.contains('entidad')) { ent = e.innerText.trim(); continue; }
    const a = e.querySelector('.sumario a'); const k = e.querySelector('[data-a2a-url]');
    out.push([ent, a ? a.innerText.trim().slice(0,220) : '', k ? k.getAttribute('data-a2a-url') : '', ((e.querySelector('.info')||{}).innerText||'').slice(0,70)]);
  } return out; }"""

with sync_playwright() as p:
    nav = p.chromium.launch()
    # ---------- Valencia
    ctx = nav.new_context(locale="es-ES")
    pag = ctx.new_page()
    paso("val abrir", lambda: pag.goto("https://bop.dival.es/bop/", wait_until="networkidle", timeout=60000).status)

    def castellano():
        pag.click("a:text-is('CAS')")
        pag.wait_for_selector("button:has-text('Último boletín')", timeout=20000)
        pag.wait_for_load_state("networkidle")
    paso("val cas", castellano)

    def estado():
        return [pag.input_value("#filtroCalendarioIni_input"), pag.input_value("#filtroCalendarioFin_input"),
                pag.inner_text(".ui-paginator-current >> nth=0"), (pag.evaluate(LISTA_VAL) or [[None] * 4])[0][3]]

    def buscar(modo):
        for campo in ("#filtroCalendarioIni_input", "#filtroCalendarioFin_input"):
            if modo == "teclas":
                pag.click(campo, click_count=3)
                pag.keyboard.press("Control+A")
                pag.keyboard.press("Delete")
                pag.keyboard.type("30/10/2026", delay=40)
                pag.keyboard.press("Tab")
            else:
                pag.evaluate("""([sel, v]) => { const e = document.querySelector(sel); e.value = v;
                    e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); }""", [campo, "30/10/2026"])
            pag.wait_for_timeout(600)
        antes = estado()
        pag.click("#buscarBtn")
        try:
            pag.wait_for_function("() => { const i = document.querySelector('.anuncio .info'); return i && i.innerText.includes('30/10/2026'); }", timeout=20000)
        except Exception as e:  # noqa: BLE001
            return ["sin cambio", antes, estado(), repr(e)[:100]]
        return ["ok", antes, estado()]
    paso("val buscar teclas", lambda: buscar("teclas"))
    if not (isinstance(salida["val buscar teclas"], list) and salida["val buscar teclas"][0] == "ok"):
        paso("val buscar js", lambda: buscar("js"))

    def cien():
        pag.select_option("select[name='list_rppDD'] >> nth=0", "100")
        try:
            pag.wait_for_function("() => /al (\\d+) de \\1\\b|al 100 de/.test(document.querySelector('.ui-paginator-current').innerText)", timeout=20000)
        except Exception as e:  # noqa: BLE001
            salida["val cien espera"] = repr(e)[:150]
        l = pag.evaluate(LISTA_VAL)
        return [estado(), len(l), [x for x in l if re.search(r"(?i)bases|convocat|plaza|selecti", x[1])][:12]]
    paso("val lista", cien)
    ctx.close()

    # ---------- Castellón
    ctx = nav.new_context(locale="es-ES")
    pag = ctx.new_page()

    def cas():
        pag.goto("https://bop.dipcas.es/PortalBOP/boletinesAntiguos/", wait_until="networkidle", timeout=60000)
        pag.wait_for_timeout(1500)
        url0 = pag.url
        if "boletinesAntiguos" not in pag.url or "Nº Boletín" not in pag.inner_text("body"):
            pag.goto("https://bop.dipcas.es/PortalBOP/", wait_until="networkidle", timeout=60000)
            pag.click("button:has-text('Buscador de boletines')")
            pag.wait_for_load_state("networkidle")
            pag.wait_for_timeout(2000)
        formularios = pag.eval_on_selector_all("form", "fs => fs.map(f => [f.id, f.innerText.slice(0,80), Array.from(f.querySelectorAll('input:not([type=hidden]),button')).map(e => [e.tagName, e.id, e.name, e.type, e.className.slice(0,50), (e.innerText||'').slice(0,20)])])")
        return [url0, pag.url, [f for f in formularios if "Bolet" in f[1] or "Fecha" in f[1]]]
    paso("cas formularios", cas)

    def cas_buscar():
        f = pag.locator("form", has_text="Fecha Inicial").last
        campos = f.locator("input[type=text]:visible")
        n = campos.count()
        campos.nth(0).click()
        pag.keyboard.type("133", delay=40)
        f.locator("button:has-text('Buscar')").last.click()
        pag.wait_for_load_state("networkidle")
        pag.wait_for_timeout(3000)
        open(f"{OUT}/castellon-resultado.html", "w", encoding="utf-8").write(pag.content()[:500000])
        t = pag.inner_text("body")
        return [n, t[t.find("Búsqueda Boletines", 400):][:1200],
                pag.eval_on_selector_all("a[href*='descargar']", "els => els.map(a => a.href).slice(0,6)")]
    paso("cas buscar 133", cas_buscar)

    def cas_abrir():
        fila = pag.locator("tr:has-text('133')").first
        enlaces = fila.locator("a, button")
        info = [fila.inner_text()[:200], enlaces.count(), fila.inner_html()[:1500]]
        if enlaces.count():
            enlaces.first.click()
            pag.wait_for_load_state("networkidle")
            pag.wait_for_timeout(3000)
            t = pag.inner_text("body")
            i = t.find("Sumario")
            info += [pag.url, t[i:i + 1200], pag.eval_on_selector_all("a[href*='descargarAnuncio']", "els => els.length")]
        return info
    paso("cas abrir 133", cas_abrir)
    ctx.close()

    # ---------- Huelva
    ctx = nav.new_context(locale="es-ES")
    pag = ctx.new_page()
    ajax = []

    def al_responder(r):
        if "ajax" in r.url or "bope" in r.url:
            try:
                cuerpo = r.text()[:3000] if r.request.resource_type in ("xhr", "fetch") else ""
            except Exception:  # noqa: BLE001
                cuerpo = "?"
            ajax.append([r.status, r.request.method, r.url[:200], r.request.post_data, dict(r.request.headers).get("referer"), cuerpo])
    pag.on("response", al_responder)

    def huelva():
        pag.goto("https://sede.diphuelva.es/opencms/opencms/system/modules/gsede/elements/contenedores/BOP.html", wait_until="networkidle", timeout=60000)
        pag.wait_for_timeout(4000)
        m = next(f for f in pag.frames if "s2.diphuelva" in f.url)
        open(f"{OUT}/huelva-marco.html", "w", encoding="utf-8").write(m.content()[:500000])
        return [m.url, m.inner_text("body")[:3500],
                m.eval_on_selector_all("a", "els => els.slice(0,60).map(a => [a.innerText.trim().slice(0,90), a.getAttribute('href'), a.getAttribute('onclick')])"),
                m.eval_on_selector_all("input,select,button", "els => els.slice(0,40).map(e => [e.tagName, e.id, e.name, e.type, (e.value||'').slice(0,30)])")]
    paso("hue marco", huelva)

    def hue_busqueda():
        pag.click("text=Búsqueda")
        pag.wait_for_load_state("networkidle")
        pag.wait_for_timeout(4000)
        out = []
        for f in pag.frames:
            if f != pag.main_frame:
                out.append([f.url, f.inner_text("body")[:1200], f.eval_on_selector_all("input,select,button,form", "els => els.slice(0,40).map(e => [e.tagName, e.id, e.name, e.type, (e.value||'').slice(0,30), e.getAttribute('action')])")])
                open(f"{OUT}/huelva-busqueda.html", "w", encoding="utf-8").write(f.content()[:300000])
        return out
    paso("hue busqueda", hue_busqueda)
    salida["hue ajax"] = ajax[:12]
    ctx.close()
    nav.close()


def directo(url, datos=None, ref="https://sede.diphuelva.es/"):
    req = urllib.request.Request(url, data=datos, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
                                                              "Referer": ref, "Accept-Language": "es-ES,es;q=0.9"})
    with urllib.request.urlopen(req, timeout=40) as r:
        d = r.read()
    return [r.status, len(d), d[:400].decode("utf-8", "replace")]
paso("hue directo con referer", lambda: directo("https://s2.diphuelva.es/servicios/bope_web/UltimoBop"))
paso("hue directo sin referer", lambda: directo("https://s2.diphuelva.es/servicios/bope_web/UltimoBop", ref=""))
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
