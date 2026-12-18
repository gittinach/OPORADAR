"""Illes Balears: Boletín Oficial de las Illes Balears (BOIB). Las convocatorias salen en la
sección II, «Oposiciones y concursos», con el organismo y un título que describe la plaza."""
from __future__ import annotations

import datetime
import html
import re
from typing import Callable

NOMBRE = "BOIB"
VERSION = "boib@1"
CCAA = "Illes Balears"
BOLETIN_RX = (r"(?:Bolet[ií]n\s+Oficial\s+de\s+(?:las\s+)?(?:Illes\s+Balears|Islas\s+Baleares)"
              r"|Butllet[ií]\s+Oficial\s+de\s+les\s+Illes\s+Balears)")
BASE = "https://www.caib.es"
ITEM_RX = re.compile(r'<h3 class="organisme">(?P<organismo>.*?)</h3>|<ul class="resolucions">\s*<li>\s*<p>(?P<titulo>.*?)</p>'
                     r'|rel="bookmark"\s+href="(?P<url>[^"]+)"', re.S)


def _limpio(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def urls_del_dia(fecha: datetime.date, get: Callable[[str], bytes]) -> list[str]:
    """Páginas de los boletines publicados ese día (ordinario primero). En la web los meses van de 0 a 11."""
    mes = get(f"{BASE}/eboibfront/es/{fecha.year}/mes/{fecha.month - 1}").decode("utf-8", "replace")
    enlaces = re.findall(r'<a class="(\w+)" href="(/eboibfront/es/\d{4}/\d+/?)" title="[^"]*del dia (\d+)"', mes)
    del_dia = [(clase != "ordinario", BASE + href) for clase, href, dia in enlaces if int(dia) == fecha.day]
    return [u for _, u in sorted(del_dia)]


def seccion_personal(fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> str:
    """HTML de la sección II del boletín de ese día (del número citado, si ese día hubo varios)."""
    for url in urls_del_dia(fecha, get):
        pagina = get(url).decode("utf-8", "replace")
        m = re.search(r"<title>\s*BOIB\s+N[uú]m\.\s*(\d+)", pagina)
        if numero and m and int(m.group(1)) != numero:
            continue
        s = re.search(r'href="(/eboibfront/es/\d{4}/\d+/seccion-ii-[^"]+)"', pagina)
        return get(BASE + s.group(1)).decode("utf-8", "replace") if s else ""
    return ""


def resoluciones(pagina: str) -> list[dict]:
    """Anuncios de «Oposiciones y concursos» de la sección II: organismo, título y enlace."""
    i = pagina.find("Oposiciones y concursos")
    if i < 0:
        return []
    out, organismo, padre, titulo = [], "", "", ""
    for m in ITEM_RX.finditer(pagina, i):
        if m.group("organismo") is not None:
            # «ADMINISTRACIÓN DE LA COMUNIDAD AUTÓNOMA<strong>SERVICIO DE SALUD</strong>»: vale lo destacado.
            fuerte = re.search(r"<strong>(.*?)</strong>", m.group("organismo"), re.S)
            organismo = _limpio(fuerte.group(1) if fuerte else m.group("organismo"))
            padre = _limpio(m.group("organismo")[:fuerte.start()]) if fuerte else ""
        elif m.group("titulo") is not None:
            titulo = _limpio(m.group("titulo"))
        elif titulo:
            url = m.group("url")
            ident = re.search(r"/(\d+)/(\d+)/[^/]*$", url)
            out.append({"organismo": organismo, "padre": padre, "titulo": titulo, "url": url,
                        "id": f"BOIB-{ident.group(1)}-{ident.group(2)}" if ident else url[-80:]})
            titulo = ""
    return out


def anuncios(fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
    return resoluciones(seccion_personal(fecha, numero, get))


def texto(d: dict, get: Callable[[str], bytes]) -> str:
    pagina = get(d["url"]).decode("utf-8", "replace")
    i = pagina.find(">", pagina.find('id="info"')) + 1
    j = pagina.find("<footer", i)
    cuerpo = re.sub(r"<(script|style)\b.*?</\1>", " ", pagina[i if i > 0 else 0:j if j > 0 else len(pagina)], flags=re.S)
    cuerpo = re.sub(r"<(?:br|/p|/div|/li|/tr|/h\d)\b[^>]*>", "\n", cuerpo)
    lineas = [re.sub(r"[ \t\xa0]+", " ", l).strip() for l in html.unescape(re.sub(r"<[^>]+>", " ", cuerpo)).split("\n")]
    return "\n".join(l for l in lineas if l)
