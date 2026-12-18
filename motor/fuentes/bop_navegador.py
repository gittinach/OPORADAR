"""Boletines provinciales que solo se dejan consultar desde un navegador: Valencia y Castellón.

Sus webs guardan en el servidor por dónde va cada visitante, así que el sumario de un día no tiene
una dirección que se pueda pedir sin más. Aquí lo abre un navegador automático (Playwright), igual
que lo haría una persona: escribe la fecha, pulsa «Buscar» y lee la lista. Los anuncios en sí son
PDF con dirección fija y se descargan como en el resto de boletines.

Playwright solo hace falta para estos dos boletines. Si no está instalado, `anuncios` falla, el
recolector sigue con los demás y el vigilante lo anota.
"""
from __future__ import annotations

import atexit
import datetime
import re
from typing import Callable

from . import cido
from .bop import _limpio, _sin_margenes

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]
ESPERA = 25_000      # milisegundos

_estado: dict = {}


def pagina():
    """Una pestaña nueva del navegador compartido (se abre la primera vez que hace falta)."""
    if "nav" not in _estado:
        from playwright.sync_api import sync_playwright
        _estado["pw"] = sync_playwright().start()
        _estado["nav"] = _estado["pw"].chromium.launch()
        atexit.register(cerrar)
    ctx = _estado["nav"].new_context(locale="es-ES")
    ctx.set_default_timeout(ESPERA)
    return ctx.new_page()


def cerrar() -> None:
    for k, metodo in (("nav", "close"), ("pw", "stop")):
        x = _estado.pop(k, None)
        if x is not None:
            try:
                getattr(x, metodo)()
            except Exception:  # noqa: BLE001 - al salir, da igual
                pass


def _pdf(d: dict, get: Callable[[str], bytes]) -> str:
    try:
        datos = get(d["url"], 30_000_000)
    except TypeError:
        datos = get(d["url"])
    return _sin_margenes(cido.texto_pdf(datos))


class Valencia:
    """Valencia: buscador con fecha; cada anuncio tiene un PDF con dirección fija por nº de registro."""

    NOMBRE = "BOP Valencia"
    VERSION = "bop@1"
    BOLETIN_RX = r"Bolet[ií]n\s+Oficial\s+de\s+la\s+Provincia\s+de\s+Valencia"
    BASE = "https://bop.dival.es/bop"
    LISTA_JS = """() => { let ent = ''; const out = [];
      for (const e of document.querySelectorAll('.entidad, .anuncio')) {
        if (e.classList.contains('entidad')) { ent = e.innerText; continue; }
        const a = e.querySelector('.sumario a'); const i = e.querySelector('.info');
        out.push([ent, a ? a.innerText : '', i ? i.innerText : '']);
      } return out; }"""
    INFO_RX = re.compile(r"(\d{4}/\d+)\D+(\d{2}/\d{2}/\d{4})")

    def de_lista(self, filas: list[list[str]], fecha: datetime.date) -> list[dict]:
        """Filas [entidad, título, «Nº registro: 2026/13435 Fecha publicación: 30/10/2026…»] → anuncios."""
        out, vistos = [], set()
        for entidad, titulo, info in filas:
            m = self.INFO_RX.search(info or "")
            if not m or m.group(2) != f"{fecha:%d/%m/%Y}" or not _limpio(titulo) or m.group(1) in vistos:
                continue
            vistos.add(m.group(1))
            # «Diputación Provincial de Valencia / Gestión de Recursos Humanos»: el organismo va delante.
            out.append({"organismo": _limpio(entidad).split(" / ")[0], "titulo": _limpio(titulo), "id": f"BOPV-{m.group(1)}",
                        "url": f"{self.BASE}/downloads?anuncioNumReg={m.group(1)}&lang=es"})
        return out

    HAY_JS = "d => { const i = document.querySelector('.anuncio .info'); return !!i && i.innerText.includes(d); }"

    def filas(self, fecha: datetime.date) -> list[list[str]]:
        dia = f"{fecha:%d/%m/%Y}"
        campos = ("#filtroCalendarioIni_input", "#filtroCalendarioFin_input")
        pag = pagina()

        def quieta(ms: int = 500) -> None:
            # Mientras la web busca, un velo («Buscando...») tapa la página y no deja pulsar nada.
            pag.wait_for_load_state("networkidle")
            pag.wait_for_selector("#dlgStatusPortal_modal", state="hidden", timeout=90_000)
            pag.wait_for_timeout(ms)

        def buscar(tecleando: bool) -> bool:
            for campo in campos:
                if tecleando:                                   # cada fecha tecleada lanza ya una búsqueda
                    pag.click(campo, click_count=3)
                    pag.keyboard.press("Control+A")
                    pag.keyboard.press("Delete")
                    pag.keyboard.type(dia, delay=50)
                    pag.keyboard.press("Tab")
                    quieta()
                else:
                    pag.eval_on_selector(campo, "(e, v) => { e.value = v; }", dia)
            if any(pag.input_value(c) != dia for c in campos):
                return False
            pag.click("#buscarBtn")
            quieta(1200)
            try:
                pag.wait_for_function(self.HAY_JS, arg=dia, timeout=15_000)
                return True
            except Exception:  # noqa: BLE001
                return False

        try:
            pag.goto(self.BASE + "/", wait_until="networkidle", timeout=60_000)
            pag.click("a:text-is('CAS')")                       # títulos y organismos en castellano
            pag.wait_for_selector("button:has-text('Último boletín')")
            quieta()
            if not buscar(False) and not buscar(True):
                if all(pag.input_value(c) == dia for c in campos):
                    return []                                   # la búsqueda se hizo y ese día no hubo boletín
                raise RuntimeError("el buscador no aceptó la fecha")
            filas = pag.evaluate(self.LISTA_JS)
            total = re.search(r"de (\d+)\s*$", pag.inner_text(".ui-paginator-current >> nth=0").strip())
            if total and int(total.group(1)) > len(filas):
                pag.select_option("select[name='list_rppDD'] >> nth=0", "100")
                quieta(1200)
                pag.wait_for_function("n => document.querySelectorAll('.anuncio .info').length > n", arg=len(filas))
                filas = pag.evaluate(self.LISTA_JS)
            for _ in range(10):                                 # más de 100 anuncios: páginas siguientes
                marca = pag.inner_text(".ui-paginator-current >> nth=0")
                m = re.search(r"al (\d+) de (\d+)", marca)
                if not m or m.group(1) == m.group(2):
                    break
                pag.click(".ui-paginator-next >> nth=0")
                pag.wait_for_function("t => document.querySelector('.ui-paginator-current').innerText != t", arg=marca)
                quieta()
                filas += pag.evaluate(self.LISTA_JS)
            return filas
        finally:
            pag.context.close()

    def anuncios(self, fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
        try:
            filas = self.filas(fecha)
        except Exception:  # noqa: BLE001 - la web se atasca a ratos: un segundo intento desde cero
            filas = self.filas(fecha)
        return self.de_lista(filas, fecha)

    def texto(self, d: dict, get: Callable[[str], bytes]) -> str:
        return _pdf(d, get)


class Castellon:
    """Castellón: la portada trae un carrusel con los boletines anteriores; al pulsar uno, su sumario."""

    NOMBRE = "BOP Castellón"
    VERSION = "bop@1"
    BOLETIN_RX = r"Bolet[ií]n\s+Oficial\s+de\s+la\s+Provincia\s+de\s+Castell[oó]n?(?:\s+de\s+la\s+Plana)?"
    BASE = "https://bop.dipcas.es/PortalBOP"
    PASOS = 45           # el carrusel avanza de diez en diez boletines (tres por semana)
    # Del sumario abierto: cabeceras por nivel (titulo1..3), enlace al PDF y título (titulo4), en orden.
    SUMARIO_JS = """() => Array.from(document.querySelectorAll(
        "#busquedaBoletinesForm [class*='titulo'], #busquedaBoletinesForm a[href*='descargarAnuncio']")).map(e =>
        e.tagName == 'A' ? ['a', e.href] : [(e.className.match(/titulo(\\d)/) || [])[1] || '', e.innerText])"""
    BUSCAR_JS = """([dia, mes, anyo]) => { const rx = new RegExp('N[ºo]\\\\s*\\\\d+\\\\s+\\\\S+\\\\s+0?' + dia + '\\\\s+' + mes + '\\\\s+' + anyo, 'i');
        for (const a of document.querySelectorAll('#busquedaBoletinesForm a')) {
          if (rx.test(a.innerText.replace(/,/g, ' '))) { a.click(); return true; } }
        return false; }"""

    def de_sumario(self, piezas: list[list[str]]) -> list[dict]:
        """Piezas [nivel o 'a', texto o dirección] en el orden de la página → anuncios."""
        out, niveles, url = [], {}, ""
        for tipo, valor in piezas:
            if tipo == "a":
                url = valor
            elif tipo in ("1", "2", "3"):
                niveles = {k: v for k, v in niveles.items() if k < tipo}
                niveles[tipo] = _limpio(valor)
            elif tipo == "4" and url:
                # «Diputació Provincial de Castelló / Diputación Provincial de Castellón»: sirve el castellano.
                organismo = (niveles.get("3") or niveles.get("2") or "").split(" / ")[-1]
                out.append({"organismo": organismo, "titulo": _limpio(valor), "id": "BOPCS-" + url.rsplit("/", 1)[-1], "url": url})
                url = ""
        return out

    def piezas(self, fecha: datetime.date) -> list[list[str]]:
        pag = pagina()
        try:
            pag.goto(self.BASE + "/", wait_until="networkidle", timeout=60_000)
            clave = [str(fecha.day), MESES[fecha.month - 1], str(fecha.year)]
            for _ in range(self.PASOS):
                if pag.evaluate(self.BUSCAR_JS, clave):
                    pag.wait_for_function("d => document.querySelector('#busquedaBoletinesForm').innerText.includes(d)",
                                          arg=f"\t{fecha:%d/%m/%Y}")
                    pag.wait_for_load_state("networkidle")
                    return pag.evaluate(self.SUMARIO_JS)
                siguiente = pag.locator("#busquedaBoletinesForm .ui-carousel-next")
                if not siguiente.count() or "ui-state-disabled" in (siguiente.first.get_attribute("class") or ""):
                    break
                antes = pag.inner_text("#busquedaBoletinesForm .ui-carousel")
                siguiente.first.click()
                pag.wait_for_function("t => document.querySelector('#busquedaBoletinesForm .ui-carousel').innerText != t", arg=antes)
            return []
        finally:
            pag.context.close()

    def anuncios(self, fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
        return self.de_sumario(self.piezas(fecha))

    def texto(self, d: dict, get: Callable[[str], bytes]) -> str:
        return _pdf(d, get)


valencia = Valencia()
castellon = Castellon()
TODOS = (valencia, castellon)
