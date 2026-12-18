"""Boletines provinciales con una página por día: Sevilla y Granada (misma aplicación web) y
A Coruña, Toledo, Gipuzkoa y Cáceres. Cada lector da los anuncios de un día (organismo, título, enlace) y el texto de uno."""
from __future__ import annotations

import datetime
import html
import json
import re
import urllib.request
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


class Huelva:
    """Huelva: la página del boletín pide los anuncios del día a un servicio que responde en JSON."""

    NOMBRE = "BOP Huelva"
    VERSION = "bop@1"
    BOLETIN_RX = r"Bolet[ií]n\s+Oficial\s+de\s+la\s+Provincia\s+de\s+Huelva"
    BASE = "https://s2.diphuelva.es"

    def anuncios(self, fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
        # tipo 2 = «búsqueda por calendario».
        datos = json.loads(self.enviar(f"{self.BASE}/lib/bope/anuncios_bop/ajaxAnuncios.php", f"tipo=2&fecha={fecha:%Y-%m-%d}", get))
        if not datos.get("TieneAnuncios") or (datos.get("fecha_publicacion") or "")[:10] != fecha.isoformat():
            return []                                  # sin boletín ese día
        out = []
        for a in datos.get("Anuncios") or []:
            doc = a.get("documento") or ""
            if doc and (a.get("fecha_publicacion") or fecha.isoformat())[:10] == fecha.isoformat():
                out.append({"organismo": _limpio(a.get("entidad_anunciante") or ""), "titulo": _limpio(a.get("titulo") or ""),
                            "id": f"BOPH-{a.get('id_anuncio')}", "url": f"{self.BASE}/portalweb/bope/anuncios/{doc}"})
        return out

    @staticmethod
    def enviar(url: str, cuerpo: str, get: Callable[[str], bytes]) -> bytes:
        """El servicio solo atiende formularios (POST). Con otro `get` (pruebas), se le pasa todo en la dirección."""
        if get is not cido.descargar:
            return get(f"{url}?{cuerpo}")
        req = urllib.request.Request(url, data=cuerpo.encode(), headers={**cido.UA, "Referer": f"{Huelva.BASE}/servicios/bope_web/UltimoBop"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read(8_000_000)

    def texto(self, d: dict, get: Callable[[str], bytes]) -> str:
        # Algunos PDF traen «fi» y «fl» como un carácter chino (dos letras leídas como una): se deshace.
        t = re.sub(r"[\u2000-\u7f00]", lambda m: chr(ord(m.group(0)) >> 8) if ord(m.group(0)) & 0xFF == 0 else m.group(0),
                   cido.texto_pdf(get(d["url"])))
        return _sin_margenes(t)


class Canarias:
    """Las Palmas y Santa Cruz de Tenerife: solo publican el boletín entero en un PDF. Su sumario da
    el organismo, el título y la página de cada anuncio; con eso se recorta el texto de cada uno."""

    VERSION = "bop@1"
    ENTRADA_RX = re.compile(r"^\s{0,5}(\d{4,8}[A-Z]?)\s+(\S.*)$")
    FIN_RX = re.compile(r"^(.*?)\s*\.{3,}\s*(\d{3,6})?\s*$")

    def __init__(self, nombre: str, provincia_rx: str, base: str):
        self.NOMBRE = f"BOP {nombre}"
        self.BOLETIN_RX = rf"Bolet[ií]n\s+Oficial\s+de\s+la\s+Provincia\s+de\s+{provincia_rx}"
        self.base = base

    def sumario(self, paginas: list[str]) -> list[dict]:
        """Entradas del sumario del PDF (texto con maquetación): organismo, registro, título y página.
        El sumario ocupa las primeras páginas; se acaba en la primera que no trae ninguna entrada."""
        out, organismo = [], ""
        for pagina in paginas[:12]:
            antes, abierta = len(out), None
            for linea in pagina.split("\n"):
                t = linea.strip()
                if not t:
                    continue
                m = self.ENTRADA_RX.match(linea)
                if m:              # el registro va pegado al margen; las líneas de continuación, sangradas
                    abierta = {"organismo": organismo, "registro": m.group(1), "titulo": m.group(2).strip()}
                elif abierta:
                    abierta["titulo"] += " " + t
                else:
                    if (t == t.upper() and len(t) > 8 and not re.match(r"[IVX]+\.\s", t)
                            and re.search(r"[A-ZÁÉÍÓÚÑ]{4}", t) and not re.search(r"\.{3}|BOLET[ÍI]N|SUMARIO", t)):
                        organismo = t
                    continue
                fin = self.FIN_RX.match(abierta["titulo"])
                if fin:
                    if fin.group(2):
                        abierta["titulo"], abierta["pagina"] = fin.group(1).strip(), int(fin.group(2))
                        out.append(abierta)
                    abierta = None
                elif len(abierta["titulo"]) > 900:
                    abierta = None
            if len(out) == antes:
                break
        return out

    @staticmethod
    def numeros_de_pagina(paginas: list[str]) -> dict[int, int]:
        """Número impreso en la cabecera de cada página → posición en el PDF."""
        out = {}
        for i, p in enumerate(paginas):
            cabecera = next((l for l in p.split("\n") if l.strip()), "")
            if "Bolet" not in cabecera:
                continue
            m = re.match(r"\s*(\d{3,6})\s", cabecera) or re.search(r"\s(\d{3,6})\s*$", cabecera)
            if m:
                out.setdefault(int(m.group(1)), i)
        return out

    def anuncios(self, fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
        indice = get(f"{self.base}/sumario.php?codigopub=1&fecha_mas_reciente={fecha:%Y-%m-%d}").decode("utf-8", "replace")
        m = re.search(r'href="\.\./(boletines/(\d{4})/(\d{1,2})-(\d{1,2})-(\d{2})/[^"]+\.pdf)"', indice)
        if not m or (int(m.group(3)), int(m.group(4)), 2000 + int(m.group(5))) != (fecha.day, fecha.month, fecha.year):
            return []
        url = self.base.rsplit("/", 1)[0] + "/" + m.group(1)
        try:
            pdf = get(url, 60_000_000)
        except TypeError:
            pdf = get(url)
        maquetadas = cido.texto_pdf(pdf).split("\f")
        entradas = self.sumario(maquetadas)
        donde = self.numeros_de_pagina(maquetadas)
        # El cuerpo, en orden de lectura: hay páginas a dos columnas que con maquetación salen mezcladas.
        paginas = cido.texto_pdf(pdf, layout=False).split("\f")
        if len(paginas) != len(maquetadas):
            return []
        out = []
        for k, e in enumerate(entradas):
            ini = donde.get(e["pagina"])
            if ini is None:
                continue
            sig = entradas[k + 1] if k + 1 < len(entradas) else None
            fin = donde.get(sig["pagina"], ini) if sig else min(ini + 40, len(paginas) - 1)
            if not ini <= fin <= ini + 150:
                continue
            texto = self.recorte(paginas[ini:fin + 1], e, entradas[k - 1] if k else None, sig)
            out.append({"organismo": e["organismo"], "titulo": e["titulo"], "id": f"{self.NOMBRE.replace(' ', '-')}-{e['registro']}",
                        "url": f"{url}#page={ini + 1}", "texto": _sin_margenes(texto)})
        return out

    @staticmethod
    def _marca(registro: str, con_puntos: bool) -> re.Pattern:
        n = f"{int(registro):,}".replace(",", r"\.") if con_puntos and registro.isdigit() else re.escape(registro)
        return re.compile(rf"(?<![\d.]){n}(?![\d.])")

    @classmethod
    def recorte(cls, paginas: list[str], e: dict, anterior: dict | None, siguiente: dict | None) -> str:
        """El anuncio dentro de sus páginas. Las páginas se comparten con los anuncios vecinos, y cada
        boletín marca el suyo con el número de registro: Santa Cruz de Tenerife al empezar («ANUNCIO
        4727 2311576») y Las Palmas al terminar («2.454.475»)."""
        texto = "\n".join(paginas)
        primera = len(paginas[0])
        m = cls._marca(e["registro"], False).search(texto, 0, primera)
        if m:                                           # marca al empezar
            fin = cls._marca(siguiente["registro"], False).search(texto, m.end()) if siguiente else None
            return texto[m.start():fin.start() if fin else len(texto)]
        m = cls._marca(e["registro"], True).search(texto)
        if m:                                           # marca al terminar
            antes = cls._marca(anterior["registro"], True).search(texto, 0, min(primera, m.start())) if anterior else None
            return texto[antes.end() if antes else 0:m.end()]
        # Sin marcas: las páginas enteras, y de la última solo hasta el organismo siguiente.
        if siguiente and len(paginas) > 1 and siguiente["organismo"] != e["organismo"]:
            i = paginas[-1].find(siguiente["organismo"])
            if i > 0:
                return "\n".join(paginas[:-1] + [paginas[-1][:i]])
        return texto

    def texto(self, d: dict, get: Callable[[str], bytes]) -> str:
        return d.get("texto", "")


sevilla = Saga("Sevilla", "Sevilla", "https://bopsevilla.dipusevilla.es")
granada = Saga("Granada", "Granada", "https://bop.dipgra.es")
coruna = Coruna()
toledo = Toledo()
gipuzkoa = Gipuzkoa()
caceres = Caceres()
huelva = Huelva()
las_palmas = Canarias("Las Palmas", "Las\\s+Palmas", "https://www.boplaspalmas.net/nbop2")
tenerife = Canarias("Santa Cruz de Tenerife", "Santa\\s+Cruz\\s+de\\s+Tenerife", "https://www.bopsantacruzdetenerife.es/bopsc2")
TODOS = (sevilla, granada, coruna, toledo, gipuzkoa, caceres, huelva, las_palmas, tenerife)
