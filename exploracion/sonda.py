"""Sonda temporal (28): qué pasa en Valencia al buscar el 20/11/2026."""
import json, os, re, sys, traceback
sys.path.insert(0, ".")
from motor.fuentes import bop_navegador

OUT = "exploracion/m28"
os.makedirs(OUT, exist_ok=True)
salida = {}
pag = bop_navegador.pagina()
campos = ("#filtroCalendarioIni_input", "#filtroCalendarioFin_input")


def quieta(ms=700):
    pag.wait_for_load_state("networkidle")
    pag.wait_for_selector("#dlgStatusPortal_modal", state="hidden", timeout=90_000)
    pag.wait_for_timeout(ms)


def estado():
    t = pag.inner_text("body")
    i = t.find("Limpiar")
    return {"campos": [pag.input_value(c) for c in campos], "pag": pag.locator(".ui-paginator-current").first.inner_text() if pag.locator(".ui-paginator-current").count() else None,
            "n": pag.locator(".anuncio .info").count(), "tras limpiar": t[i:i + 500],
            "mensajes": pag.eval_on_selector_all(".ui-messages, .ui-growl, .ui-message, .ui-state-error", "els => els.map(e => e.innerText.slice(0,200)).filter(x => x.trim())")[:6]}


try:
    pag.goto("https://bop.dival.es/bop/", wait_until="networkidle", timeout=60_000)
    pag.click("a:text-is('CAS')")
    pag.wait_for_selector("button:has-text('Último boletín')")
    quieta()
    salida["0 inicio"] = estado()
    cal = pag.eval_on_selector_all(".ui-datepicker-inline, .ui-datepicker", "els => els.map(e => [e.id, e.className.slice(0,80), e.innerText.slice(0,60)])")
    salida["calendarios"] = cal
    open(f"{OUT}/portal.html", "w", encoding="utf-8").write(pag.content()[:150000])
    for dia in ("20/11/2026", "09/11/2026"):
        for c in campos:
            pag.eval_on_selector(c, "(e, v) => { e.value = v; }", dia)
        pag.click("#buscarBtn")
        quieta(1500)
        pag.wait_for_timeout(5000)
        salida[f"js {dia}"] = estado()
        for c in campos:
            pag.click(c, click_count=3)
            pag.keyboard.press("Control+A")
            pag.keyboard.press("Delete")
            pag.keyboard.type(dia, delay=50)
            pag.keyboard.press("Tab")
            quieta()
            salida[f"teclas {dia} tras {c}"] = estado()
        pag.click("#buscarBtn")
        quieta(1500)
        pag.wait_for_timeout(5000)
        salida[f"teclas {dia}"] = estado()
    # Calendario de arriba: noviembre
    sel = pag.locator("select.ui-datepicker-month").first
    sel.select_option("10")
    quieta()
    salida["cal nov"] = pag.eval_on_selector_all(".ui-datepicker-calendar >> nth=0 >> td", "els => els.map(e => [e.innerText.trim(), e.className.slice(0,60), e.querySelector('a') ? 'a' : (e.querySelector('span') ? 'span' : '')])")
    pag.locator(".ui-datepicker-calendar").first.locator("a", has_text=re.compile(r"^20$")).first.click()
    quieta(2500)
    salida["cal clic 20"] = estado()
except Exception:  # noqa: BLE001
    salida["error"] = traceback.format_exc()[-1500:]
json.dump(salida, open(f"{OUT}/informe.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
bop_navegador.cerrar()
