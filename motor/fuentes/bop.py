"""Boletines provinciales con una página por día: Sevilla y Granada (misma aplicación web) y
A Coruña, Toledo, Gipuzkoa y Cáceres. Cada lector da los anuncios de un día (organismo, título, enlace) y el texto de uno."""
from __future__ import annotations

import datetime
import html
import json
import re
from typing import Callable

from . import cido


def _limpio(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _texto_html(pagina: str) -> str:
    cuerpo = re.sub(r"<(script|style)\b.*?</\1>", " ", pagina, flags=re.S)
    cuerpo = re.sub(r"<(?:br|/p|/div|/li|/tr|/h\d)\b[^>]*>", "\n", cuerpo)
    lineas = [re.sub(r"[ \t\xa0]+", " ", l).strip() for l in html.unescape(re.sub(r"<[^>]+>", " ", cuerpo)).split("\n")]
    return "\n".join(l for l in lineas if l)


def _sin_margenes(t: str) -> str:
    # pdftotext -layout deja márgenes anchos: sin ellos las frases quedan seguidas.
    return "\n".join(l for l in (re.sub(r"[ \t]{2,}", " ", x).strip() for x in t.split("\n")) if l)


class Saga:
    """Sevilla y Granada: listado del día en HTML y cada anuncio en un PDF firmado."""

    ITEM_RX = re.compile(
        r'<a href="(?P<url>/publica/buscador-anuncios/anuncio/[^"]+)"\s+title="(?P<titulo>[^"]*)".*?'
        r'campo_1">\s*<div class="container">(?P<organismo>.*?)</div>.*?campo_3">(?P<cve>.*?)</div>', re.S)

    def __init__(self, nombre: str, provincia: str, base: str):
        self.NOMBRE = f"BOP {nombre}"
        self.VERSION = "bop@1"
        self.BOLETIN_RX = rf"Bolet[ií]n\s+Oficial\s+de\s+la\s+Provincia\s+de\s+{provincia}"
        self.base = base

    def anuncios(self, fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
        pagina = get(f"{self.base}/publica/consulta-de-bops/buscador/BOP-{fecha:%d-%m-%Y}/").decode("utf-8", "replace")
        out = []
        for trozo in pagina.split('<li class="elementoListado')[1:]:
            m = self.ITEM_RX.search(trozo)
            if m:
                out.append({"organismo": _limpio(m.group("organismo")), "titulo": html.unescape(m.group("titulo")).strip(),
                            "url": self.base + m.group("url"), "id": _limpio(m.group("cve")) or m.group("url")[-80:]})
        return out

    def texto(self, d: dict, get: Callable[[str], bytes]) -> str:
        pagina = get(d["url"]).decode("utf-8", "replace")
        m = re.search(r'href="([^"]*/Documentos-Anuncios-en-PDF/[^"]+\.pdf)"', pagina)
        if not m:
            return ""
        return _sin_margenes(cido.texto_pdf(get(m.group(1) if m.group(1).startswith("http") else self.base + m.group(1))))


class Coruna:
    """A Coruña: sumario del día y cada anuncio en HTML, en gallego."""

    NOMBRE = "BOP A Coruña"
    VERSION = "bop@1"
    BOLETIN_RX = r"Bolet[ií]n\s+Oficial\s+de\s+la\s+Provincia\s+de\s+(?:A|La)\s+Coruña"
    BASE = "https://bop.dacoruna.gal/bopportal"
    BLOQUE_RX = re.compile(r'class\s*=\s*"bloqueAnuncio">(.*?)(?=<div id\s*=\s*"\d+"\s+class\s*=\s*"bloqueAnuncio"|<h1 |$)', re.S)

    def anuncios(self, fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
        pagina = get(f"{self.BASE}/cambioBoletin?fechaInput={fecha:%d/%m/%Y}").decode("utf-8", "replace")
        if f'value="/publicado/{fecha:%Y/%m/%d}"' not in pagina:
            return []          # ese día no hubo boletín y la web enseña otro
        out = []
        for b in self.BLOQUE_RX.findall(pagina):
            niveles = [_limpio(x) for x in re.findall(r'class\s*=\s*"tituloEdicto">(.*?)</h\d>', b, re.S)]
            m = re.search(r'href\s*=\s*"(\d{4}_\d+)\.pdf"[^>]*>\s*[\d/]+\s*</a>\s*<a[^>]*>(.*?)</a>', b, re.S)
            if niveles and m:
                out.append({"organismo": niveles[0], "padre": niveles[1] if len(niveles) > 1 else "",
                            "titulo": _limpio(m.group(2)), "id": f"BOP-C-{m.group(1)}",
                            "url": f"{self.BASE}/publicado/{fecha:%Y/%m/%d}/{m.group(1)}.html"})
        return out

    def texto(self, d: dict, get: Callable[[str], bytes]) -> str:
        pagina = get(d["url"]).decode("utf-8", "replace")
        i = pagina.find("</a>", pagina.find('id="enlaceTraductor"')) + 4
        cuerpo = re.sub(r"<(script|style)\b.*?</\1>", " ", pagina[max(i, 0):], flags=re.S)
        cuerpo = re.sub(r"<(?:br|/p|/div|/li|/tr|/h\d)\b[^>]*>", "\n", cuerpo)
        lineas = [re.sub(r"[ \t\xa0]+", " ", l).strip() for l in html.unescape(re.sub(r"<[^>]+>", " ", cuerpo)).split("\n")]
        return "\n".join(l for l in lineas if l)


class Toledo:
    """Toledo: resumen del día en HTML y cada anuncio en PDF."""

    NOMBRE = "BOP Toledo"
    VERSION = "bop@1"
    BOLETIN_RX = r"Bolet[ií]n\s+Oficial\s+de\s+la\s+Provincia\s+de\s+Toledo"
    BASE = "https://bop.diputoledo.es/webEbop/"
    ITEM_RX = re.compile(r'class="publisherBlock">\s*Anunciante\s*:(?P<organismo>.*?)</h3>|href="(?P<url>DocGet\?[^"]+)"'
                         r'|Resumen/Asunto\s*:\s*</strong>(?P<titulo>.*?)</li>', re.S)

    def anuncios(self, fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
        dia = f"{fecha:%d/%m/%Y}"
        pagina = get(f"{self.BASE}ebopResumen.jsp?publication_date={dia}&publication_date_to={dia}").decode("utf-8", "replace")
        out, organismo, url = [], "", ""
        for m in self.ITEM_RX.finditer(pagina):
            if m.group("organismo") is not None:
                organismo = _limpio(m.group("organismo"))
            elif m.group("url"):
                url = html.unescape(m.group("url"))
            elif url:
                n = re.search(r"insert_number=(\d+)&insert_year=(\d+)", url)
                out.append({"organismo": organismo, "titulo": _limpio(m.group("titulo")), "url": self.BASE + url,
                            "id": f"BOP-TO-{n.group(2)}-{n.group(1)}" if n else url[-60:]})
                url = ""
        return out

    def texto(self, d: dict, get: Callable[[str], bytes]) -> str:
        return _sin_margenes(cido.texto_pdf(get(d["url"])))


class Gipuzkoa:
    """Gipuzkoa: sumario del día y cada anuncio en HTML (versión en castellano)."""

    NOMBRE = "BOG"
    VERSION = "bop@1"
    BOLETIN_RX = r"Bolet[ií]n\s+Oficial\s+de\s+(?:la\s+Provincia\s+de\s+)?(?:Gipuzkoa|Guip[uú]zcoa)"
    BASE = "https://egoitza.gipuzkoa.eus/gao-bog/castell/bog"
    ITEM_RX = re.compile(r'<li class="organismo">\s*<a name="\d+">(?P<organismo>.*?)</a>|class="titulo_anuncio">(?P<titulo>.*?)</div>'
                         r'|class="descarga_html"\s+href="[^"]*/(?P<fichero>c\d+)\.htm"', re.S)

    def anuncios(self, fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
        carpeta = f"{self.BASE}/{fecha:%Y/%m/%d}"
        pagina = get(f"{carpeta}/bc{fecha:%y%m%d}.htm").decode("iso-8859-15", "replace")
        out, organismo, titulo = [], "", ""
        for m in self.ITEM_RX.finditer(pagina):
            if m.group("organismo") is not None:
                organismo = _limpio(m.group("organismo"))
            elif m.group("titulo") is not None:
                titulo = _limpio(m.group("titulo"))
            elif titulo:
                out.append({"organismo": organismo, "titulo": titulo, "id": f"BOG-{m.group('fichero')}",
                            "url": f"{carpeta}/{m.group('fichero')}.htm"})
                titulo = ""
        return out

    def texto(self, d: dict, get: Callable[[str], bytes]) -> str:
        return _texto_html(get(d["url"]).decode("iso-8859-15", "replace"))


class Caceres:
    """Cáceres: un servicio en JSON da todos los anuncios del día con su texto."""

    NOMBRE = "BOP Cáceres"
    VERSION = "bop@1"
    BOLETIN_RX = r"Bolet[ií]n\s+Oficial\s+de\s+la\s+Provincia\s+de\s+C[aá]ceres"
    BASE = "https://bop.dip-caceres.es/bop"

    def anuncios(self, fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
        # El servicio espera mes/día/año.
        datos = json.loads(get(f"{self.BASE}/services/anuncios/fechaPublicacion?fechaPublic={fecha:%m/%d/%Y}")).get("data") or []
        out = []
        for a in datos:
            csv = a.get("csv") or ""
            dia = datetime.datetime.fromtimestamp((a.get("fechaPublicacion") or 0) / 1000, datetime.timezone.utc) \
                + datetime.timedelta(hours=3)          # medianoche de Madrid, con margen
            if not csv or dia.date() != fecha:
                continue                               # sin boletín ese día, el servicio devuelve otro
            titulo = (a.get("tituloAnuncio") or "").replace(csv, "").strip()
            out.append({"organismo": a.get("nombreEntidad") or "", "titulo": titulo, "id": csv,
                        "url": f"{self.BASE}/anuncio.html?csv={csv}", "texto": _texto_html(a.get("contenidoHtml") or "")})
        return out

    def texto(self, d: dict, get: Callable[[str], bytes]) -> str:
        return d.get("texto", "")


sevilla = Saga("Sevilla", "Sevilla", "https://bopsevilla.dipusevilla.es")
granada = Saga("Granada", "Granada", "https://bop.dipgra.es")
coruna = Coruna()
toledo = Toledo()
gipuzkoa = Gipuzkoa()
caceres = Caceres()
TODOS = (sevilla, granada, coruna, toledo, gipuzkoa, caceres)
