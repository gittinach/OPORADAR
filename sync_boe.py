#!/usr/bin/env python3
"""Recolector de convocatorias de empleo público del BOE (sección II.B).

Flujo:
1. Descarga los sumarios diarios del BOE y toma los anuncios de la sección 2B.
2. Descarga el XML de cada anuncio y lee sus campos estructurados:
   <analisis><notas> (turnos, plazas, boletín de las bases), <alertas>
   («Oposiciones» frente a «Concursos de personal público») y
   <referencias><anteriores> (correcciones, ampliaciones, listas...).
3. Clasifica: solo se publican convocatorias abiertas con plazas de acceso libre.
4. Extrae los puestos (denominación, plazas, turno, escala, grupo) del texto
   del anuncio y, si no hay texto estructurado, de las notas.
5. Escribe data/convocatorias.json solo si los datos pasan la validación.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

SCHEMA_VERSION = 3
DAYS_BACK = 45
MAX_WORKERS = 6
OUTPUT_PATH = os.path.join("data", "convocatorias.json")
DISCARDED_PATH = os.path.join("data", "descartadas.json")
HEADERS = {"Accept": "application/xml, text/xml, */*", "User-Agent": "OpoRadarBot/3.0"}
FETCH_ATTEMPTS = 3
# Si fallan más de esta fracción de descargas, el script termina en error sin escribir nada.
MAX_FAILURE_RATIO = 0.10
# Si el total cae por debajo de esta fracción del anterior (mismo esquema), no se publica.
MIN_COUNT_RATIO = 0.70
# Ignacio quiere solo acceso libre. Si algún día se quiere ver promoción interna, poner True.
INCLUIR_SOLO_PROMOCION_INTERNA = False

FIXED_HOLIDAYS = {"01-01", "01-06", "05-01", "08-15", "10-12", "11-01", "12-06", "12-08", "12-25"}

# Red de seguridad sobre el título: se usa cuando el XML no trae alertas ni referencias.
EXCLUDE_TITLE_RX = re.compile(
    r"lista\s+(?:provisional\s+|definitiva\s+)?de\s+(?:personas\s+)?(?:admitid|excluid)|"
    r"relaci[oó]n\s+(?:provisional\s+|definitiva\s+)?de\s+(?:personas\s+|aspirantes\s+)?(?:admitid|aprobad|excluid|que\s+han\s+superado)|"
    r"se\s+(?:hace\s+p[uú]blica|publica)\s+la\s+relaci[oó]n|"
    r"tribunal\s+calificador|nombramiento\s+de\s+funcionari|nombra\s+personal|adjudicaci[oó]n\s+de\s+puestos?|"
    r"emplazamiento|recurso\s+contencioso|fecha\s+(?:y\s+lugar\s+)?del\s+(?:primer\s+|segundo\s+)?ejercicio|"
    r"libre\s+designaci[oó]n|provisi[oó]n\s+de\s+puestos?|proveer\s+puestos?\s+de\s+trabajo|comisi[oó]n\s+de\s+servicios|"
    r"concurso\s+(?:espec[ií]fico|general|de\s+traslados?|unitario|de\s+m[eé]ritos\s+para\s+la\s+provisi[oó]n)|"
    r"catedr[aá]tic[oa]s?(?:/as)?\s+de\s+universidad|profesor(?:a|es)?\s+titular(?:es)?\s+de\s+universidad|cuerpos\s+docentes\s+universitarios|"
    r"profesor(?:a)?\s+(?:permanente\s+laboral|contratad[oa]\s+doctor|ayudante\s+doctor)|"
    r"correcci[oó]n\s+de\s+(?:errores|erratas)|se\s+corrigen\s+errores|rectificaci[oó]n|modificaci[oó]n\s+de\s+(?:las\s+)?bases|"
    r"se\s+declara\s+desiert|se\s+deja\s+sin\s+efecto|anulaci[oó]n|desistimiento|renovaci[oó]n|"
    r"resultado\s+del\s+sorteo|baremaci[oó]n|ampliaci[oó]n\s+de\s+plazo|convoca\s+vacante",
    re.I,
)

INCLUDE_TITLE_RX = re.compile(
    r"\bconvoca(?:toria|n|da|s)?\b|proceso\s+selectivo|pruebas?\s+selectivas?|"
    r"acceso\s+libre|ingreso\s+en\s+(?:el\s+cuerpo|la\s+escala)|"
    r"para\s+proveer\s+(?:una|varias|\d+)|plazas?\s+de\b|oposici[oó]n|bolsa\s+de\s+empleo",
    re.I,
)

ALERTA_OPOSICIONES = "140"
ALERTA_CONCURSOS = "141"

# --------------------------------------------------------------------------------------
# Territorio
# --------------------------------------------------------------------------------------

PROVINCIA_CCAA = {
    "Álava": "País Vasco", "Albacete": "Castilla-La Mancha", "Alicante": "Comunitat Valenciana",
    "Almería": "Andalucía", "Asturias": "Principado de Asturias", "Ávila": "Castilla y León",
    "Badajoz": "Extremadura", "Barcelona": "Cataluña", "Burgos": "Castilla y León",
    "Cáceres": "Extremadura", "Cádiz": "Andalucía", "Cantabria": "Cantabria",
    "Castellón": "Comunitat Valenciana", "Ceuta": "Ceuta", "Ciudad Real": "Castilla-La Mancha",
    "Córdoba": "Andalucía", "Cuenca": "Castilla-La Mancha", "Girona": "Cataluña",
    "Granada": "Andalucía", "Guadalajara": "Castilla-La Mancha", "Gipuzkoa": "País Vasco",
    "Huelva": "Andalucía", "Huesca": "Aragón", "Illes Balears": "Illes Balears",
    "Jaén": "Andalucía", "A Coruña": "Galicia", "La Rioja": "La Rioja",
    "Las Palmas": "Canarias", "León": "Castilla y León", "Lleida": "Cataluña",
    "Lugo": "Galicia", "Madrid": "Comunidad de Madrid", "Málaga": "Andalucía",
    "Melilla": "Melilla", "Murcia": "Región de Murcia", "Navarra": "Comunidad Foral de Navarra",
    "Ourense": "Galicia", "Palencia": "Castilla y León", "Pontevedra": "Galicia",
    "Salamanca": "Castilla y León", "Santa Cruz de Tenerife": "Canarias", "Segovia": "Castilla y León",
    "Sevilla": "Andalucía", "Soria": "Castilla y León", "Tarragona": "Cataluña",
    "Teruel": "Aragón", "Toledo": "Castilla-La Mancha", "Valencia": "Comunitat Valenciana",
    "Valladolid": "Castilla y León", "Bizkaia": "País Vasco", "Zamora": "Castilla y León",
    "Zaragoza": "Aragón",
}

PROVINCIA_ALIAS = {
    "araba": "Álava", "alava": "Álava", "alacant": "Alicante", "castello": "Castellón",
    "castello de la plana": "Castellón", "valencia": "Valencia", "baleares": "Illes Balears",
    "islas baleares": "Illes Balears", "balears": "Illes Balears", "gerona": "Girona",
    "lerida": "Lleida", "la coruna": "A Coruña", "coruna": "A Coruña", "orense": "Ourense",
    "guipuzcoa": "Gipuzkoa", "vizcaya": "Bizkaia", "biscay": "Bizkaia", "nafarroa": "Navarra",
    "principado de asturias": "Asturias", "region de murcia": "Murcia", "rioja": "La Rioja",
    "comunidad de madrid": "Madrid", "tenerife": "Santa Cruz de Tenerife",
    "gran canaria": "Las Palmas", "lanzarote": "Las Palmas", "fuerteventura": "Las Palmas",
    "la palma": "Santa Cruz de Tenerife", "la gomera": "Santa Cruz de Tenerife",
    "el hierro": "Santa Cruz de Tenerife", "mallorca": "Illes Balears", "menorca": "Illes Balears",
    "eivissa": "Illes Balears", "ibiza": "Illes Balears", "formentera": "Illes Balears",
}

CCAA_NOMBRES = [
    ("Andalucía", r"Andaluc[ií]a"),
    ("Aragón", r"Arag[oó]n"),
    ("Principado de Asturias", r"Asturias"),
    ("Illes Balears", r"Balears|Baleares"),
    ("Canarias", r"Canarias"),
    ("Cantabria", r"Cantabria"),
    ("Castilla-La Mancha", r"Castilla[-\s]+La\s+Mancha"),
    ("Castilla y León", r"Castilla\s+y\s+Le[oó]n"),
    ("Cataluña", r"Catalu[ñn]a|Catalunya|Generalitat\s+de\s+Catalunya"),
    ("Comunitat Valenciana", r"Valenciana|Generalitat\s+Valenciana"),
    ("Extremadura", r"Extremadura"),
    ("Galicia", r"Galicia|Xunta"),
    ("Comunidad de Madrid", r"Comunidad\s+de\s+Madrid"),
    ("Región de Murcia", r"Regi[oó]n\s+de\s+Murcia"),
    ("Comunidad Foral de Navarra", r"Navarra"),
    ("País Vasco", r"Pa[ií]s\s+Vasco|Euskadi"),
    ("La Rioja", r"La\s+Rioja"),
    ("Ceuta", r"\bCeuta\b"),
    ("Melilla", r"\bMelilla\b"),
]


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(text or "").lower()).strip()


_PROV_LOOKUP = {norm(p): p for p in PROVINCIA_CCAA}
_PROV_LOOKUP.update({norm(k): v for k, v in PROVINCIA_ALIAS.items()})


def lookup_provincia(text: str) -> str:
    """Devuelve la provincia canónica para un nombre como «Alicante/Alacant» o «Las Palmas»."""
    if not text:
        return ""
    for part in re.split(r"\s*/\s*", text):
        key = norm(part)
        if key in _PROV_LOOKUP:
            return _PROV_LOOKUP[key]
    return ""


def ccaa_from_text(text: str) -> str:
    for name, rx in CCAA_NOMBRES:
        if re.search(rx, text or "", re.I):
            return name
    return ""


# --------------------------------------------------------------------------------------
# Números en castellano
# --------------------------------------------------------------------------------------

_NUM_WORDS = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
    "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13,
    "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18,
    "diecinueve": 19, "veinte": 20, "veintiun": 21, "veintiuno": 21, "veintiuna": 21,
    "veintidos": 22, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25, "veintiseis": 26,
    "veintisiete": 27, "veintiocho": 28, "veintinueve": 29, "treinta": 30, "cuarenta": 40,
    "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100,
    "ciento": 100, "doscientos": 200, "doscientas": 200, "trescientos": 300, "trescientas": 300,
    "cuatrocientos": 400, "cuatrocientas": 400, "quinientos": 500, "quinientas": 500,
    "seiscientos": 600, "seiscientas": 600, "setecientos": 700, "setecientas": 700,
    "ochocientos": 800, "ochocientas": 800, "novecientos": 900, "novecientas": 900,
}

WORDS_NUM_RX = "|".join(sorted({strip_accents(k) for k in _NUM_WORDS} | {"veintidós", "veintitrés", "veintiséis", "dieciséis", "veintiún"}, key=len, reverse=True))


def parse_number(text: str) -> int | None:
    """«93», «1.140», «Noventa y tres», «Cuarenta y siete», «una» → entero."""
    tok = norm(text).replace(".", "")
    if not tok:
        return None
    if tok.isdigit():
        val = int(tok)
        return val if 0 < val <= 100000 else None
    total, cur = 0, 0
    for word in tok.split():
        if word == "y":
            continue
        if word == "mil":
            total += (cur or 1) * 1000
            cur = 0
            continue
        if word not in _NUM_WORDS:
            return None
        cur += _NUM_WORDS[word]
    total += cur
    return total or None


# --------------------------------------------------------------------------------------
# Calendario
# --------------------------------------------------------------------------------------


def easter_sunday(year: int) -> datetime.date:
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return datetime.date(year, month, day + 1)


_MOVABLE_CACHE: dict[int, set] = {}


def is_holiday(day: datetime.date) -> bool:
    if day.strftime("%m-%d") in FIXED_HOLIDAYS:
        return True
    if day.year not in _MOVABLE_CACHE:
        easter = easter_sunday(day.year)
        # Viernes Santo es festivo nacional; Jueves Santo lo es en casi todas las comunidades.
        _MOVABLE_CACHE[day.year] = {easter - datetime.timedelta(days=3), easter - datetime.timedelta(days=2)}
    return day in _MOVABLE_CACHE[day.year]


def is_business_day(day: datetime.date) -> bool:
    return day.weekday() < 5 and not is_holiday(day)


def add_business_days(pub_date: datetime.date, days: int = 20) -> datetime.date:
    cur = pub_date
    count = 0
    while count < days:
        cur += datetime.timedelta(days=1)
        if is_business_day(cur):
            count += 1
    return cur


def next_business_day(day: datetime.date) -> datetime.date:
    """Art. 30.5 Ley 39/2015: si el último día es inhábil, el plazo pasa al primer hábil siguiente."""
    while not is_business_day(day):
        day += datetime.timedelta(days=1)
    return day


def business_days_left(today: datetime.date, end_date: datetime.date) -> int:
    if end_date < today:
        return -1
    cur = today
    left = 0
    while cur < end_date:
        cur += datetime.timedelta(days=1)
        if is_business_day(cur):
            left += 1
    return left


# --------------------------------------------------------------------------------------
# Descarga
# --------------------------------------------------------------------------------------


class NotFound(Exception):
    pass


def fetch_url(url: str, timeout: int = 20, attempts: int = FETCH_ATTEMPTS) -> str:
    """Descarga con reintentos y espera creciente. Lanza la última excepción si todo falla."""
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace").strip()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise NotFound(url) from exc
            last_exc = exc
        except Exception as exc:  # noqa: BLE001 - red, timeouts, etc.
            last_exc = exc
        if attempt < attempts - 1:
            time.sleep(2 * (attempt + 1))
    raise last_exc if last_exc else RuntimeError(url)


def detail_url(ident: str, url_xml: str = "") -> str:
    url = url_xml or f"https://www.boe.es/diario_boe/xml.php?id={ident}"
    return f"https://www.boe.es{url}" if url.startswith("/") else url


# --------------------------------------------------------------------------------------
# Lectura del XML de una disposición
# --------------------------------------------------------------------------------------


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def parse_detail_xml(raw: str) -> dict:
    """Extrae del XML de la disposición los campos que usa el clasificador y el extractor."""
    root = ET.fromstring(raw)
    meta = root.find("metadatos")

    def m(tag: str) -> str:
        return _clean(meta.findtext(tag)) if meta is not None else ""

    analisis = root.find("analisis")
    notas, alertas, anteriores = [], [], []
    if analisis is not None:
        notas = [_clean(n.text) for n in analisis.findall("./notas/nota") if _clean(n.text)]
        alertas = [(a.attrib.get("codigo", ""), _clean(a.text)) for a in analisis.findall("./alertas/alerta")]
        for ant in analisis.findall("./referencias/anteriores/anterior"):
            anteriores.append({
                "referencia": ant.attrib.get("referencia", ""),
                "palabra": _clean(ant.findtext("palabra")),
                "texto": _clean(ant.findtext("texto")),
            })
    texto = root.find("texto")
    parrafos = [_clean(" ".join(p.itertext())) for p in texto.iter("p")] if texto is not None else []
    parrafos = [p for p in parrafos if p]
    body = _clean(" ".join(texto.itertext())) if texto is not None else ""
    return {
        "id": m("identificador"),
        "origen": m("origen_legislativo"),
        "departamento": m("departamento"),
        "titulo": m("titulo"),
        "fecha_publicacion": m("fecha_publicacion"),
        "notas": notas,
        "alertas": alertas,
        "anteriores": anteriores,
        "parrafos": parrafos,
        "body": body,
    }


# --------------------------------------------------------------------------------------
# Clasificación
# --------------------------------------------------------------------------------------


def classify(doc: dict, title: str) -> tuple[bool, str]:
    """¿Es una convocatoria abierta? Devuelve (incluir, motivo)."""
    if doc.get("anteriores"):
        palabras = ", ".join(sorted({a["palabra"] for a in doc["anteriores"] if a["palabra"]})) or "referencia anterior"
        return False, f"acto posterior ({palabras})"
    codes = {code for code, _ in doc.get("alertas", [])}
    if ALERTA_CONCURSOS in codes and ALERTA_OPOSICIONES not in codes:
        return False, "provisión de puestos (concurso de personal público)"
    if re.search(r"proveer\s+puestos?\s+de\s+trabajo|libre\s+designaci[oó]n|provisi[oó]n\s+de\s+puestos?", title, re.I):
        return False, "provisión de puestos"
    if EXCLUDE_TITLE_RX.search(title):
        return False, "excluida por título"
    if not codes and not INCLUDE_TITLE_RX.search(title):
        return False, "no parece convocatoria"
    return True, "convocatoria"


# --------------------------------------------------------------------------------------
# Extracción de puestos
# --------------------------------------------------------------------------------------

TURNO_LIBRE = "libre"
TURNO_DISCAPACIDAD = "discapacidad"
TURNO_PROMOCION = "promocion_interna"
TURNO_MOVILIDAD = "movilidad"
TURNO_RESTRINGIDO = "restringido"
TURNOS_ACCESO_LIBRE = {TURNO_LIBRE, TURNO_DISCAPACIDAD}


def normalize_turno(text: str) -> str:
    t = norm(text)
    if "discapacidad" in t:
        return TURNO_DISCAPACIDAD
    if "promocion" in t:
        return TURNO_PROMOCION
    if "movilidad" in t:
        return TURNO_MOVILIDAD
    if "restringid" in t:
        return TURNO_RESTRINGIDO
    if "libre" in t:
        return TURNO_LIBRE
    return ""


# «Noventa y tres plazas de Bombero/a, pertenecientes a la escala de Administración Especial,
#  subescala Servicios especiales y clase Servicio de extinción de incendios, por el sistema de
#  concurso-oposición, en turno libre.»  /  «Una plaza de X de la plantilla de personal laboral fijo, ...»
PARRAFO_PLAZA_RX = re.compile(
    r"^(?P<num>[\wáéíóúñü.]+(?:\s+(?:y\s+)?[\wáéíóúñü.]+){0,4}?)\s+plazas?\s+de\s+(?P<denom>.+?)"
    r"(?:,\s+pertenecientes?\s+a\s+(?:la\s+)?(?P<escala>.+?))?,?\s+"
    r"(?:de\s+la\s+plantilla\s+de\s+(?P<laboral>personal\s+laboral[^,]*)\s*,\s*)?"
    r"por\s+el\s+sistema\s+de\s+(?P<sistema>[^,]+),\s+en\s+(?:el\s+)?turno\s+(?P<turno>.+?)\.?$",
    re.I,
)

GRUPO_EXPLICITO_RX = re.compile(r"\b(?:sub)?grupo\s+(?:profesional\s+)?(A1|A2|B|C1|C2|AP|E|M3|M2|M1|E2|E1)\b", re.I)


def parse_escala(text: str) -> dict:
    out = {"escala": "", "subescala": "", "clase": ""}
    if not text:
        return out
    m = re.search(r"escala\s+de\s+administraci[oó]n\s+([\w/áéíóú]+)", text, re.I)
    if m:
        out["escala"] = "Administración " + m.group(1).strip().capitalize()
    m = re.search(r"subescala\s+(.+?)(?:\s+y\s+clase\b|,|$)", text, re.I)
    if m:
        out["subescala"] = m.group(1).strip()
    m = re.search(r"\bclase\s+(.+)$", text, re.I)
    if m:
        out["clase"] = m.group(1).strip()
    return out


A1_DENOM_RX = re.compile(
    r"t[eé]cnic[oa]/?a?\s+superior|arquitect[oa](?:/a)?$|arquitect[oa]/a\b(?!\s+t[eé]cnic)|m[eé]dic[oa]|licenciad|"
    r"ingenier[oa](?:/a)?\b(?!\s+t[eé]cnic)|psic[oó]log|economista|letrad|abogad|veterinari|farmac[eé]utic",
    re.I,
)
A2_DENOM_RX = re.compile(
    r"t[eé]cnic[oa]/?a?\s+medi[oa]|arquitect[oa]/?a?\s+t[eé]cnic|ingenier[oa]/?a?\s+t[eé]cnic|trabajador[a]?/?a?\s+social|"
    r"educador[a]?/?a?\s+social|graduad[oa]/?a?\s+social|enfermer|fisioterap|diplomad|t[eé]cnic[oa]/?a?\s+de\s+gesti[oó]n",
    re.I,
)


def grupo_por_escala(escala: str, subescala: str, clase: str, denom: str) -> tuple[str, str]:
    """Tabla del RDL 781/1986 para Administración Local. Devuelve (grupo, origen)."""
    sub, cla, esc = norm(subescala), norm(clase), norm(escala)
    if not sub:
        return "", ""
    if "/" in sub:
        return "", ""
    if sub.startswith("tecnica"):
        if "superior" in cla:
            return "A1", "tabla"
        if "media" in cla:
            return "A2", "tabla"
        if "auxiliar" in cla:
            return "C1", "tabla"
        if "general" in esc and "especial" not in esc:
            return "A1", "tabla"  # Técnico/a de Administración General
        if A2_DENOM_RX.search(denom):
            return "A2", "estimado"
        if A1_DENOM_RX.search(denom):
            return "A1", "estimado"
        return "", ""
    if sub.startswith("gestion"):
        return "A2", "tabla"
    if sub.startswith("administrativa"):
        return "C1", "tabla"
    if sub.startswith("auxiliar"):
        return "C2", "tabla"
    if sub.startswith("subalterna"):
        return "AP", "tabla"
    if sub.startswith("servicios especiales"):
        d = norm(denom)
        if "policia" in cla or "policia" in d:
            # Depende de la ley autonómica de coordinación de policías locales.
            if re.search(r"intendente|comisari|superintendente", d):
                return "A1", "estimado"
            if re.search(r"inspector", d):
                return "A2", "estimado"
            return "C1", "estimado"
        if "oficios" in cla:
            if re.search(r"\bpeon|operari|ayudante|limpiador|conserje", d):
                return "AP", "estimado"
            if re.search(r"\boficial", d):
                return "C2", "estimado"
        return "", ""
    return "", ""


def parse_parrafos_plazas(parrafos: list[str]) -> list[dict]:
    puestos = []
    for p in parrafos:
        m = PARRAFO_PLAZA_RX.match(p)
        if not m:
            continue
        n = parse_number(m.group("num"))
        if not n:
            continue
        denom = m.group("denom").strip(" ,")
        esc = parse_escala(m.group("escala") or "")
        laboral = (m.group("laboral") or "").strip()
        explicit = GRUPO_EXPLICITO_RX.search(p)
        if explicit:
            grupo, origen = explicit.group(1).upper(), "texto"
        else:
            grupo, origen = grupo_por_escala(esc["escala"], esc["subescala"], esc["clase"], denom)
        puestos.append({
            "denominacion": denom,
            "plazas": n,
            "turno": normalize_turno(m.group("turno")),
            "sistema": m.group("sistema").strip().capitalize(),
            **esc,
            "regimen": "LABORAL" if laboral else "FUNCIONARIO",
            "vinculo": laboral.capitalize() if laboral else "Funcionario de carrera",
            "grupo": grupo,
            "grupoOrigen": origen,
            "fuente": "texto",
        })
    return puestos


NOTA_TURNO_RX = re.compile(
    r"^(?P<turno>(?:Estabilizaci[oó]n\.?\s+)?(?:Turno\s+libre|Turno\s+de\s+movilidad|Turno\s+(?:con\s+|de\s+)?discapacidad|"
    r"Turno\s+restringido|Promoci[oó]n\s+interna|Acceso\s+libre))\b\s*:?\s*(?P<resto>.*)$",
    re.I,
)
NOTA_ITEM_RX = re.compile(
    rf"^(?P<denom>.*?)\s*(?P<num>\d[\d.]*|{WORDS_NUM_RX}|varias)\s+plazas?\b(?P<extra>.*)$",
    re.I,
)


def parse_notas_plazas(notas: list[str]) -> list[dict]:
    """Interpreta notas como «Turno libre: Administrativo/a 6 plazas. Promoción interna: X 1 plaza»,
    «Bombero/a: Turno de movilidad 47 plazas. Turno libre 93 plazas» o «Convocatoria. Subgrupo A1 2 plazas»."""
    puestos = []
    for nota in notas:
        if re.match(r"^(?:Rectificaci[oó]n\s+de\s+las\s+)?Bases\b", nota, re.I):
            continue
        texto = re.sub(r"^Convocatorias?\s*\.?\s*", "", nota, flags=re.I).strip()
        if not texto:
            continue
        turno_actual = ""
        denom_actual = ""
        for frase in re.split(r"\.\s+|\.$", texto):
            frase = frase.strip(" .")
            if not frase or re.fullmatch(r"Estabilizaci[oó]n|Convocatorias?", frase, re.I):
                continue
            # «Denominación: Turno libre 3 plazas»
            m_den = re.match(r"^(?P<den>[^:]+?):\s*(?P<rest>(?:Turno|Promoci[oó]n|Acceso|Estabilizaci[oó]n).*)$", frase, re.I)
            if m_den and NOTA_TURNO_RX.match(m_den.group("rest")) and not NOTA_TURNO_RX.match(m_den.group("den")):
                denom_actual = m_den.group("den").strip()
                frase = m_den.group("rest")
            m_turno = NOTA_TURNO_RX.match(frase)
            if m_turno:
                turno_actual = normalize_turno(m_turno.group("turno"))
                frase = m_turno.group("resto").strip(" :")
                if not frase:
                    continue
            m_item = NOTA_ITEM_RX.match(frase)
            if m_item:
                denom = m_item.group("denom").strip(" :,") or denom_actual
                num_txt = m_item.group("num")
                plazas = None if num_txt.lower() == "varias" else parse_number(num_txt)
            else:
                denom, plazas = frase.strip(" :,"), None
            explicit = GRUPO_EXPLICITO_RX.search(denom)
            grupo = explicit.group(1).upper() if explicit else ""
            if explicit and re.fullmatch(r"(?:sub)?grupo\s+\w+", denom.strip(), re.I):
                denom = ""
            puestos.append({
                "denominacion": denom,
                "plazas": plazas,
                "turno": turno_actual,
                "sistema": "",
                "escala": "", "subescala": "", "clase": "",
                "regimen": "",
                "vinculo": "",
                "grupo": grupo,
                "grupoOrigen": "notas" if grupo else "",
                "fuente": "notas",
            })
    return puestos


def parse_bases(notas: list[str], parrafos: list[str]) -> dict:
    """«Bases de la convocatoria en: «Boletín Oficial de la Provincia de Granada» núm. 189, de 30 de septiembre de 2026»."""
    for nota in notas:
        m = re.match(r"^Bases\s+de\s+la\s+convocatoria(?:\s+en)?\s*:\s*(.+)$", nota, re.I)
        if m:
            return _bases_dict(m.group(1))
    for p in parrafos[:3]:
        m = re.search(r"En\s+(?:el|la|los)\s+(«[^»]+».*?),\s+se\s+han\s+publicado\s+(?:íntegramente\s+)?las\s+bases", p, re.I)
        if m:
            return _bases_dict(m.group(1))
    return {}


def _bases_dict(text: str) -> dict:
    text = _clean(text).rstrip(".")
    nombre = re.search(r"«([^»]+)»", text)
    numero = re.search(r"(?:núm\.|número)\s*(\d+)", text)
    fecha = re.search(r"de\s+(\d{1,2}\s+de\s+\w+\s+de\s+\d{4})", text)
    return {
        "texto": text,
        "boletin": nombre.group(1) if nombre else "",
        "numero": numero.group(1) if numero else "",
        "fecha": fecha.group(1) if fecha else "",
    }


# --------------------------------------------------------------------------------------
# Grupo para convocatorias estatales y autonómicas
# --------------------------------------------------------------------------------------

CUERPO_GRUPO = [
    (r"Cuerpo\s+Superior|Escala\s+Superior|Carrera\s+Judicial|Carreras\s+Judicial\s+y\s+Fiscal|Letrados|Abogados\s+del\s+Estado|"
     r"Registradores|Notarios|Inspectores\s+de\s+Hacienda|Ingenieros\s+(?!T[eé]cnicos)|Astr[oó]nomos|Meteor[oó]logos|"
     r"M[eé]dicos\s+Forenses|Facultativo|Profesores\s+de\s+Ense[ñn]anza\s+Secundaria|enseñanza\s+secundaria|"
     r"Catedr[aá]ticos\s+de\s+M[uú]sica|escuelas\s+oficiales\s+de\s+idiomas|Cient[ií]ficos\s+Superiores|"
     r"T[eé]cnicos\s+Superiores|Titulados?\s+Superiores|Inspectores\s+del\s+SOIVRE|Nacional\s+Veterinario|"
     r"Farmac[eé]uticos\s+Titulares|M[eé]dicos\s+Titulares", "A1"),
    (r"Cuerpo\s+de\s+Gesti[oó]n|Gesti[oó]n\s+Procesal|Ingenieros\s+T[eé]cnicos|Diplomados|Maestros(?!\s+de\s+Arsenales)|"
     r"Enfermeros|Subinspectores|Titulados?\s+de\s+Escuelas\s+T[eé]cnicas\s+de\s+Grado\s+Medio|Gesti[oó]n\s+de\s+Sistemas|"
     r"T[eé]cnicos\s+Especializados", "A2"),
    (r"Cuerpo\s+General\s+Administrativo|Cuerpo\s+Administrativo|Tramitaci[oó]n\s+Procesal|T[eé]cnicos\s+Auxiliares\s+de\s+Inform[aá]tica|"
     r"Polic[ií]a\s+Nacional|Guardia\s+Civil|Observadores\s+de\s+Meteorolog[ií]a|Agentes\s+de\s+la\s+Hacienda|"
     r"T[eé]cnicos\s+Especialistas|Ayudantes\s+de\s+Investigaci[oó]n", "C1"),
    (r"Cuerpo\s+General\s+Auxiliar|Auxilio\s+Judicial|Escala\s+Auxiliar|Auxiliares?\s+Administrativ", "C2"),
]


def grupo_por_cuerpo(text: str) -> str:
    for rx, grupo in CUERPO_GRUPO:
        if re.search(rx, text, re.I):
            return grupo
    return ""


def infer_group_fallback(text: str, is_laboral: bool) -> str:
    if re.search(r"Cuerpo\s+Superior|Facultativo|M[eé]dic[oa]\b|Arquitect[oa]\b|Ingenier[oa](?:/a)?\s+Superior|T[eé]cnic[oa](?:/a)?\s+Superior|T[eé]cnico\s+de\s+Administraci[oó]n\s+General", text, re.I):
        return "M3" if is_laboral else "A1"
    if re.search(r"Cuerpo\s+de\s+Gesti[oó]n|Diplomad[oa]|Enfermer|Trabajador(?:a)?\s+Social|Arquitect[oa]\s+T[eé]cnic|Ingenier[oa]\s+T[eé]cnic", text, re.I):
        return "M2" if is_laboral else "A2"
    if re.search(r"Subalterno|Ordenanza|Conserje|Pe[oó]n|Operario|Celador|Limpiador", text, re.I):
        return "E1" if is_laboral else "AP"
    if re.search(r"Auxiliar\s+Administrativo|Auxilio\s+Judicial", text, re.I):
        return "E2" if is_laboral else "C2"
    if re.search(r"Administrativo\b|Polic[ií]a\s+Local|Tramitaci[oó]n\s+Procesal", text, re.I):
        return "M1" if is_laboral else "C1"
    return ""


GROUP_TO_TITULACION = {
    "A1": ("Grado / Licenciatura", "Grado universitario, Licenciatura, Ingeniería o Arquitectura"),
    "M3": ("Grado / Licenciatura", "Grado universitario, Licenciatura o Máster (Grupo M3)"),
    "A2": ("Grado / Diplomatura", "Grado universitario, Diplomatura, Ing. Técnica o Arq. Técnica"),
    "M2": ("Grado / Diplomatura", "Grado universitario, Diplomatura o Técnico Superior (Grupo M2)"),
    "B": ("Técnico Superior FP", "Título de Técnico Superior de Formación Profesional (Grupo B)"),
    "C1": ("Bachillerato / Técnico FP", "Bachillerato, Técnico de FP o equivalente"),
    "M1": ("Bachillerato / Técnico FP", "Bachillerato, Técnico Superior/Medio FP (Grupo M1)"),
    "C2": ("ESO / FP Básico", "Graduado en ESO, FP Básico o equivalente"),
    "E2": ("ESO / FP Básico", "Graduado en ESO o Certificado de Profesionalidad (Grupo E2)"),
    "AP": ("Sin titulación / Escolaridad", "Sin requisito de titulación académica (Agrup. Profesionales)"),
    "E": ("Sin titulación / Escolaridad", "Sin requisito de titulación académica (Agrup. Profesionales)"),
    "E1": ("Sin titulación / Escolaridad", "Sin titulación académica o Certificado de Escolaridad (Grupo E1)"),
}

# --------------------------------------------------------------------------------------
# Área profesional
# --------------------------------------------------------------------------------------

AREA_RULES = [
    ("Seguridad y Emergencias", r"Polic[ií]a|Bomber|Extinci[oó]n|Salvamento|Guardia|Agente\s+Forestal|Protecci[oó]n\s+Civil|Vigilante|Emergencias"),
    ("Informática y TIC", r"Inform[aá]tic|Sistemas\s+y\s+Tecnolog[ií]as|\bTIC\b|Ciberseguridad|Programador|Analista|Sistemas\s+de\s+Informaci[oó]n"),
    ("Sanidad y Salud", r"Enfermer|M[eé]dic|Sanidad|Sanitari|Salud|Celador|Fisioterap|Farmac|Veterinari|Psic[oó]log|TCAE|Auxiliar\s+de\s+Cl[ií]nica|Forense"),
    ("Justicia", r"Justicia|Auxilio\s+Judicial|Tramitaci[oó]n\s+Procesal|Gesti[oó]n\s+Procesal|Letrad[oa]s?\s+de\s+la\s+Administraci[oó]n\s+de\s+Justicia|Carrera\s+Judicial|Fiscal"),
    ("Servicios Sociales", r"Trabajador(?:a)?(?:/a)?\s+[Ss]ocial|Educador(?:a)?(?:/a)?\s+[Ss]ocial|Servicios\s+Sociales|Animador|Integraci[oó]n\s+Social|Dependencia|Igualdad"),
    ("Ingeniería y Arquitectura", r"Ingenier|Arquitect|Obras\s+P[uú]blicas|Urbanismo|Top[oó]graf|Delineante|Aparejador|Edificaci[oó]n"),
    ("Educación, Ciencia y Cultura", r"Profesor|Maestr[oa]|Docente|Educaci[oó]n|Bibliotec|Archiv|Museo|Investigador|Educador|Monitor|Cultur|Dinamizador|Deport|M[uú]sica|Conservatorio|Juventud|Escuela"),
    ("Hacienda y Economía", r"Hacienda|Intervenci[oó]n|Interventor|Auditor|Economista|Contab|Tribut|Tesorer|Recaudaci[oó]n|Gesti[oó]n\s+Tributaria"),
    ("Oficios y Servicios", r"Subaltern|Ordenanza|Conserje|Operari|Pe[oó]n|Mantenimiento|Conductor|Jardiner|Limpieza|Limpiador|Oficial(?:/a)?\s+(?:de\s+)?(?:\d|primera|segunda|servicios|oficios|alba|electric|fontan|mec|carpint|pintor|cementerio|obras)|Alba[ñn]il|Electricista|Fontaner|Encargad|Servicios\s+M[uú]ltiples|Notificador|Ayudante|Oficios"),
    ("Administración General", r"Administrativ|Administraci[oó]n\s+General|Auxiliar\s+Administrativ|Secretari|Gesti[oó]n|T[eé]cnic[oa](?:/a)?\s+de\s+Administraci[oó]n|Habilitaci[oó]n\s+de\s+car[aá]cter\s+nacional|Registro"),
]


def detect_area(text: str) -> str:
    for label, rx in AREA_RULES:
        if re.search(rx, text, re.I):
            return label
    return "Otras"


# --------------------------------------------------------------------------------------
# Plazo
# --------------------------------------------------------------------------------------

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
         "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}


def infer_deadline(pub_date: datetime.date, body: str) -> tuple[datetime.date, str, bool]:
    """Devuelve (fecha fin, detalle, fecha_incierta)."""
    scope = body[:12000]
    desde_ultima = bool(re.search(r"(?:siguiente|partir)\s+(?:al|del)\s+de\s+la\s+[uú]ltima\s+publicaci[oó]n|[uú]ltima\s+de\s+las\s+publicaciones", scope, re.I))
    m_rng = re.search(
        r"plazo\s+(?:de|para\s+la)\s+presentaci[oó]n[^.]{0,120}?\bal\s+(\d{1,2})\s+de\s+(" + "|".join(MESES) + r")\s+de\s+(\d{4})",
        scope, re.I,
    )
    if m_rng:
        try:
            end = datetime.date(int(m_rng.group(3)), MESES[m_rng.group(2).lower()], int(m_rng.group(1)))
            if pub_date <= end <= pub_date + datetime.timedelta(days=120):
                return end, f"hasta el {end.strftime('%d/%m/%Y')} (según BOE)", False
        except ValueError:
            pass
    m_days = re.search(
        rf"plazo\s+(?:de\s+presentaci[oó]n[^.]{{0,120}}?(?:ser[aá]\s+de|de)|de)\s+(\d{{1,2}}|{WORDS_NUM_RX})\s+d[ií]as\s+(h[aá]biles|naturales)",
        strip_accents(scope), re.I,
    )
    sufijo = " desde la última publicación: puede ser posterior" if desde_ultima else ""
    if m_days:
        num = parse_number(m_days.group(1))
        kind = m_days.group(2).lower()
        if num and 5 <= num <= 60:
            if "natural" in kind:
                end = next_business_day(pub_date + datetime.timedelta(days=num))
                return end, f"{num} días naturales (según BOE{sufijo})", desde_ultima
            return add_business_days(pub_date, num), f"{num} días hábiles (según BOE{sufijo})", desde_ultima
    if re.search(r"plazo\s+(?:de\s+presentaci[oó]n[^.]{0,100}?)?(?:de\s+)?(?:un|1)\s+mes\b", scope, re.I):
        end = next_business_day(pub_date + datetime.timedelta(days=30))
        return end, f"1 mes (según BOE{sufijo})", desde_ultima
    return add_business_days(pub_date, 20), "20 días hábiles (estimado)", True


def infer_sistema_texto(text: str) -> str:
    if re.search(r"concurso[-\s]?oposici[oó]n", text, re.I):
        return "Concurso-oposición"
    if re.search(r"\boposici[oó]n\b", text, re.I):
        return "Oposición"
    if re.search(r"sistema\s+de\s+concurso\b|mediante\s+concurso\b|\bconcurso\s+de\s+m[eé]ritos\b", text, re.I):
        return "Concurso"
    return "Consultar bases"


# --------------------------------------------------------------------------------------
# Organismo y territorio
# --------------------------------------------------------------------------------------

ENTIDAD_RX = re.compile(
    r"^(?:Resoluci[oó]n|Anuncio|Acuerdo|Orden|Decreto)[^,]*,\s+(?:de\s+la|de\s+los|de\s+las|del|de\s+l'|de)\s+(?P<ent>.+?)"
    r",\s+(?:referente|por\s+(?:la|el)\s+que|de\s+correcci[oó]n|relativ[oa]|sobre)",
    re.I,
)


def parse_entidad(title: str) -> dict:
    m = ENTIDAD_RX.match(title)
    ent = m.group("ent").strip() if m else ""
    paren = ""
    m_par = re.search(r"\s*\(([^()]+)\)\s*(?=,|$)", ent)
    if m_par:
        paren = m_par.group(1)
        ent = (ent[: m_par.start()] + ent[m_par.end():]).strip(" ,")
    municipio = ""
    m_mun = re.match(r"(?:Ayuntamiento|Ajuntament|Concello|Udala)\s+(?:de\s+|d')?(.+?)(?:,|$)", ent, re.I)
    if m_mun:
        municipio = m_mun.group(1).strip()
    return {"entidad": ent, "parentesis": paren, "municipio": municipio}


def detect_geo_local(title: str, entidad: dict, bases: dict) -> tuple[str, str, str]:
    """Devuelve (provincia, ccaa, origen)."""
    prov = lookup_provincia(entidad["parentesis"])
    if prov:
        return prov, PROVINCIA_CCAA[prov], "titulo"
    ent = entidad["entidad"]
    m = re.search(r"(?:Diputaci[oó]n|Diputaci[oó]\s+de|Cabildo\s+Insular\s+de|Consell\s+Insular\s+de|Consell\s+de)\s*(?:Provincial\s+|Foral\s+)?(?:de\s+|d')?([^,]+)", ent, re.I)
    if m:
        prov = lookup_provincia(m.group(1).strip())
        if prov:
            return prov, PROVINCIA_CCAA[prov], "titulo"
    if entidad["municipio"]:
        prov = lookup_provincia(entidad["municipio"])
        if prov:
            return prov, PROVINCIA_CCAA[prov], "titulo"
    boletin = bases.get("boletin", "")
    m = re.search(r"Provincia\s+de\s+(.+)$", boletin, re.I)
    if m:
        prov = lookup_provincia(m.group(1))
        if prov:
            return prov, PROVINCIA_CCAA[prov], "bases"
    m = re.search(r"(?:Comunidad\s+de\s+Madrid|Principado\s+de\s+Asturias|Regi[oó]n\s+de\s+Murcia|Navarra|Cantabria|La\s+Rioja|Islas\s+Baleares|Illes\s+Balears)", boletin, re.I)
    if m:
        prov = lookup_provincia(m.group(0))
        if prov:
            return prov, PROVINCIA_CCAA[prov], "bases"
    ccaa = ccaa_from_text(boletin)
    return "", ccaa, "bases" if ccaa else ""


# --------------------------------------------------------------------------------------
# Construcción de la entrada
# --------------------------------------------------------------------------------------


EPIGRAFE_GENERICO_RX = re.compile(r"^(?:Personal\b|Pruebas\s+selectivas|Oferta\s+de\s+empleo|Procedimientos|Especialidades)|^$", re.I)


def puesto_desde_titulo(title: str) -> str:
    """«...de plazas de Oficial/Oficiala Tercera de Oficios Auxiliares en la Secretaría General.» → denominación."""
    pats = [
        r"(?:ingreso|acceso)\s+(?:en|al|a\s+la|a\s+los)\s+(?:el\s+|la\s+|los\s+)?((?:Cuerpos?|Escalas?|Carreras?)\s.+?)(?:,|\.$|\s+por\s+el\s+sistema|\s+mediante|\s+convocad)",
        r"plazas?\s+(?:vacantes?\s+)?de\s+(?:la\s+categor[ií]a\s+(?:profesional\s+)?de\s+)?(.+?)(?:,|\.$|\s+en\s+(?:la|el|los|las)\s+|\s+por\s+el\s+sistema|\s+de\s+las\s+Instituciones|\s+mediante|\s+convocad)",
        r"categor[ií]a\s+(?:profesional\s+)?de\s+(.+?)(?:,|\.$|\s+en\s+|\s+por\s+el\s+sistema|\s+de\s+las\s+Instituciones)",
    ]
    for pat in pats:
        m = re.search(pat, title, re.I)
        if m:
            cand = m.group(1).strip(" .,")
            if 3 <= len(cand) <= 140 and not re.match(r"(?:personal|funcionari|nuevo\s+ingreso)", cand, re.I):
                return cand[0].upper() + cand[1:]
    return ""


def _sum(puestos: list[dict], turnos: set) -> int:
    return sum(p["plazas"] or 0 for p in puestos if p["turno"] in turnos)


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def build_entry(raw_item: dict, today: datetime.date, doc: dict | None) -> tuple[dict | None, str]:
    """Devuelve (entrada, motivo). entrada es None si la disposición se descarta."""
    ident = raw_item["id"]
    title = (doc or {}).get("titulo") or raw_item["title"]
    pub_date = raw_item["pub_date"]
    detalle_ok = doc is not None
    doc = doc or {"notas": [], "alertas": [], "anteriores": [], "parrafos": [], "body": "",
                  "origen": "", "departamento": raw_item.get("dep_name", "")}

    incluir, motivo = classify(doc, title)
    if not incluir:
        return None, motivo

    body = doc["body"]
    origen = doc["origen"] or ("Local" if re.search(r"Administraci[oó]n\s+Local", raw_item.get("dep_name", ""), re.I) else "")
    departamento = doc["departamento"] or raw_item.get("dep_name", "")
    epigrafe = raw_item.get("epigrafe", "")

    puestos = parse_parrafos_plazas(doc["parrafos"])
    fuente_plazas = "texto"
    if not puestos:
        puestos = parse_notas_plazas(doc["notas"])
        fuente_plazas = "notas"

    head = f"{title} {body[:3000]}"
    titulo_libre = bool(re.search(r"acceso\s+libre|turno\s+libre|sistema\s+general\s+de\s+acceso\s+libre", head, re.I))
    titulo_promo = bool(re.search(r"promoci[oó]n\s+interna", head, re.I))
    # Notas sin turno: se deduce del título/cuerpo.
    for p in puestos:
        if not p["turno"]:
            if titulo_promo and not titulo_libre:
                p["turno"] = TURNO_PROMOCION
            elif titulo_libre and not titulo_promo:
                p["turno"] = TURNO_LIBRE
    turnos_conocidos = {p["turno"] for p in puestos if p["turno"]}

    if turnos_conocidos:
        tiene_libre = bool(turnos_conocidos & TURNOS_ACCESO_LIBRE)
    else:
        tiene_libre = not (titulo_promo and not titulo_libre)
    if not tiene_libre and not INCLUIR_SOLO_PROMOCION_INTERNA:
        return None, "solo promoción interna, movilidad o turno restringido"

    plazas_libres = _sum(puestos, {TURNO_LIBRE})
    plazas_discap = _sum(puestos, {TURNO_DISCAPACIDAD})
    plazas_promo = _sum(puestos, {TURNO_PROMOCION})
    plazas_movil = _sum(puestos, {TURNO_MOVILIDAD, TURNO_RESTRINGIDO})
    sin_turno = sum(p["plazas"] or 0 for p in puestos if not p["turno"])
    plazas_acceso_libre = plazas_libres + plazas_discap
    if not turnos_conocidos and sin_turno:
        plazas_acceso_libre = sin_turno  # convocatoria sin desglose: se asume acceso libre
    plazas_origen = fuente_plazas if plazas_acceso_libre else "sin dato"

    # Régimen
    puestos_libres = [p for p in puestos if p["turno"] in TURNOS_ACCESO_LIBRE or not p["turno"]] or puestos
    plazas_lab = sum(p["plazas"] or 0 for p in puestos_libres if p["regimen"] == "LABORAL")
    plazas_fun = sum(p["plazas"] or 0 for p in puestos_libres if p["regimen"] == "FUNCIONARIO")
    laboral_txt = bool(re.search(r"personal\s+laboral|convenio\s+[uú]nico|convenio\s+colectivo|contrato\s+laboral|laboral\s+fijo|grupo\s+profesional\s+[ME]\d", f"{title} {body[:1500]} {epigrafe}", re.I))
    estatutario = bool(re.search(r"personal\s+estatutario", f"{title} {epigrafe}", re.I))
    if plazas_lab or plazas_fun:
        is_laboral = plazas_lab > plazas_fun
    else:
        is_laboral = laboral_txt and not re.search(r"funcionari[oa]s?\s+de\s+carrera", title, re.I)
    vinculos = sorted({p["vinculo"] for p in puestos_libres if p["vinculo"]})
    if len(vinculos) == 1:
        tipo_vinculo = vinculos[0]
    elif vinculos:
        tipo_vinculo = " / ".join(vinculos)
    elif estatutario:
        tipo_vinculo = "Personal estatutario fijo"
    else:
        tipo_vinculo = "Personal laboral fijo" if is_laboral else "Funcionario de carrera"

    # Grupo
    for p in puestos_libres:
        if not p["grupo"]:
            g = grupo_por_cuerpo(f"{p['denominacion']} {epigrafe}") if origen != "Local" else ""
            if g:
                p["grupo"], p["grupoOrigen"] = g, "cuerpo"
    grupos = sorted({p["grupo"] for p in puestos_libres if p["grupo"]})
    grupo_origen = ""
    if len(grupos) == 1 and all(p["grupo"] for p in puestos_libres):
        grupo = grupos[0]
        origenes = {p["grupoOrigen"] for p in puestos_libres}
        grupo_origen = "estimado" if "estimado" in origenes else sorted(origenes)[0]
    elif grupos:
        # Varios puestos con grupos distintos, o algunos sin grupo conocido.
        grupo, grupo_origen = "Varios", "mixto"
    else:
        grupo = ""
    if not grupo:
        m_exp = GRUPO_EXPLICITO_RX.search(f"{title} {' '.join(doc['notas'])} {body[:4000]}")
        if m_exp:
            grupo, grupo_origen = m_exp.group(1).upper(), "texto"
        else:
            grupo = grupo_por_cuerpo(f"{title} {epigrafe}") if origen != "Local" else ""
            grupo_origen = "cuerpo" if grupo else ""
            if not grupo:
                grupo = infer_group_fallback(f"{title} {' '.join(p['denominacion'] for p in puestos)}", is_laboral)
                grupo_origen = "estimado" if grupo else ""
    if grupo == "Varios":
        nivel_tit, tit_desc = "Varias (según puesto)", "Depende del puesto: " + "; ".join(
            f"{p['denominacion'] or 'puesto'}: {GROUP_TO_TITULACION[p['grupo']][0] if p['grupo'] in GROUP_TO_TITULACION else 'ver bases'}"
            for p in puestos_libres)
    elif grupo in GROUP_TO_TITULACION:
        nivel_tit, tit_desc = GROUP_TO_TITULACION[grupo]
    else:
        nivel_tit, tit_desc = "Consultar bases oficiales", "Consultar requisitos de titulación en las bases"
    grupo = grupo or "Sin especificar"

    # Territorio y ámbito
    entidad = parse_entidad(title)
    bases = parse_bases(doc["notas"], doc["parrafos"])
    is_local = origen == "Local" or bool(re.search(r"Administraci[oó]n\s+Local", departamento, re.I))
    is_auto = origen == "Autonómico"
    is_justicia = bool(re.search(r"Justicia|Auxilio\s+Judicial|Tramitaci[oó]n\s+Procesal|Gesti[oó]n\s+Procesal|Carrera\s+Judicial", f"{title} {epigrafe}", re.I))
    provincia, ccaa, geo_origen = "", "", ""
    if is_local:
        provincia, ccaa, geo_origen = detect_geo_local(title, entidad, bases)
    elif is_auto:
        ccaa = ccaa_from_text(departamento)
        geo_origen = "departamento" if ccaa else ""
    elif re.search(r"Universidad", departamento, re.I) or re.search(r"Universi", entidad["entidad"], re.I):
        uni = entidad["entidad"]
        provincia = lookup_provincia(re.sub(r"^.*Universi(?:dad|tat)\s+(?:de\s+|d'|del\s+|Polit[eé]cnica\s+de\s+)?", "", uni))
        ccaa = PROVINCIA_CCAA.get(provincia, "") or ccaa_from_text(uni)
        geo_origen = "titulo" if ccaa else ""
    if is_local:
        ambito = "Local"
    elif is_auto:
        ambito = "Autonómica"
    elif is_justicia and not re.search(r"Penitenciari", title, re.I):
        ambito = "Justicia"
    else:
        ambito = "Estatal"
    if is_laboral:
        ambito = "Laboral CCAA/Local" if ambito in ("Local", "Autonómica") else ("AGE Laboral" if ambito == "Estatal" else ambito)

    if ccaa and provincia and ccaa != provincia:
        territorio = f"{provincia} ({ccaa})"
    elif ccaa:
        territorio = ccaa
    elif ambito in ("Estatal", "AGE Laboral", "Justicia"):
        territorio, ccaa, provincia = "Nacional / Todo el Estado", "Nacional", "Nacional"
    else:
        territorio = "Consultar bases"
    ccaa = ccaa or "Sin especificar"
    provincia = provincia or ccaa

    # Denominación visible
    denominaciones = []
    for p in puestos_libres:
        d = p["denominacion"]
        if d and d not in denominaciones:
            denominaciones.append(d)
    if denominaciones:
        puesto_txt = " · ".join(denominaciones[:3]) + (f" y {len(denominaciones) - 3} más" if len(denominaciones) > 3 else "")
    else:
        puesto_txt = puesto_desde_titulo(title) or (epigrafe if not EPIGRAFE_GENERICO_RX.search(epigrafe) else "")
    organismo = entidad["entidad"] if is_local and entidad["entidad"] else departamento
    if not is_local and entidad["entidad"] and entidad["entidad"].lower() != departamento.lower():
        organismo = f"{departamento} · {entidad['entidad']}" if departamento else entidad["entidad"]

    area_votos: dict[str, int] = {}
    for p in puestos_libres:
        if not p["denominacion"]:
            continue
        a = detect_area(p["denominacion"])
        if a == "Otras" and norm(p["escala"]).endswith("general"):
            a = "Administración General"
        area_votos[a] = area_votos.get(a, 0) + (p["plazas"] or 1)
    if area_votos:
        area = max(area_votos.items(), key=lambda kv: kv[1])[0]
    else:
        area = detect_area(puesto_txt) if puesto_txt else "Otras"
        if area == "Otras":
            area = detect_area(f"{title} {epigrafe}")

    sistemas = sorted({p["sistema"] for p in puestos_libres if p["sistema"]})
    sistema = sistemas[0] if len(sistemas) == 1 else ("Varios" if sistemas else infer_sistema_texto(head))

    end_date, plazo_detalle, plazo_incierto = infer_deadline(pub_date, body)
    dias_rest = business_days_left(today, end_date)
    dias_pub = (today - pub_date).days

    partes = []
    if plazas_libres:
        partes.append(_plural(plazas_libres, "libre", "libres"))
    if plazas_discap:
        partes.append(f"{plazas_discap} reserva discapacidad")
    if plazas_promo:
        partes.append(f"{plazas_promo} promoción interna")
    if plazas_movil:
        partes.append(f"{plazas_movil} movilidad")
    if not partes and plazas_acceso_libre:
        partes.append(_plural(plazas_acceso_libre, "plaza", "plazas"))
    desglose = (" · ".join(partes) if partes else "Plazas no indicadas en el BOE (ver bases)") + f" · Plazo: {plazo_detalle}"

    es_extracto_local = is_local and bool(bases or re.search(r"se\s+han\s+publicado\s+(?:íntegramente\s+)?las\s+bases", body, re.I))
    boe_url = raw_item.get("url_html") or f"https://www.boe.es/diario_boe/txt.php?id={ident}"
    if boe_url.startswith("/"):
        boe_url = f"https://www.boe.es{boe_url}"
    apply_url = "https://ips.redsara.es/IPSC/secure/buscarConvocatorias?form=L" if ambito in ("Estatal", "AGE Laboral", "Justicia") else boe_url

    entry = {
        "id": ident.lower(),
        "regimen": "LABORAL" if is_laboral else "FUNCIONARIO",
        "tipoVinculo": tipo_vinculo,
        "titulo": puesto_txt or title[:240],
        "tituloOficial": title,
        "puesto": puesto_txt,
        "organismo": organismo,
        "municipio": entidad["municipio"],
        "ambito": ambito,
        "territorio": territorio,
        "ccaa": ccaa,
        "provincia": provincia,
        "area": area,
        "grupo": grupo,
        "grupos": grupos,
        "nivelTitulacion": nivel_tit,
        "titulacion": tit_desc,
        "plazas": plazas_acceso_libre,
        "plazasLibres": plazas_libres if turnos_conocidos else plazas_acceso_libre,
        "plazasDiscapacidad": plazas_discap,
        "plazasInternas": plazas_promo,
        "plazasMovilidad": plazas_movil,
        "plazasTotales": plazas_acceso_libre + plazas_promo + plazas_movil,
        "plazasReservadas": plazas_discap,
        "desglosePlazas": desglose,
        "sistema": sistema,
        "esTurnoLibre": tiene_libre,
        "esExtractoLocal": es_extracto_local,
        "esDestacada": ambito in ("Estatal", "AGE Laboral", "Justicia", "Autonómica") or plazas_acceso_libre >= 5,
        "estadoManual": None,
        "puestos": [
            {k: p[k] for k in ("denominacion", "plazas", "turno", "sistema", "escala", "subescala", "clase", "regimen", "grupo", "grupoOrigen")}
            for p in puestos
        ],
        "basesEn": bases.get("texto", ""),
        "boletinBases": bases.get("boletin", ""),
        "fiabilidad": {
            "plazas": plazas_origen,
            "grupo": grupo_origen or "sin dato",
            "territorio": geo_origen or ("nacional" if ccaa == "Nacional" else "sin dato"),
            "plazo": "estimado" if plazo_incierto else "boe",
        },
        "detalleOk": detalle_ok,
        "fechaPublicacion": pub_date.strftime("%Y-%m-%d"),
        "fechaFin": end_date.strftime("%Y-%m-%d"),
        "plazoIncierto": plazo_incierto,
        "diasRestantes": dias_rest,
        "esNovedad7d": dias_pub <= 7,
        "urgente5d": 0 <= dias_rest <= 5,
        "fechaExamenEstimada": "Según calendario del tribunal",
        "tasa": "Consultar bases",
        "tasaDetalle": "Consultar importe exacto y exenciones en las bases",
        "salarioAnual": "Según escala/convenio",
        "numTemas": "Consultar programa en las bases",
        "boletin": f"{ident} ({pub_date.strftime('%d/%m/%Y')})",
        "urlBoletin": boe_url,
        "urlSolicitud": apply_url,
        "temario": "Consultar anexo de programa en las bases.",
        "ejercicios": ["Ver bases específicas en el boletín enlazado."],
        "requisitos": ["Ver requisitos específicos en el boletín enlazado."],
    }
    return entry, motivo


# --------------------------------------------------------------------------------------
# Sumarios
# --------------------------------------------------------------------------------------


def parse_summary(raw: str, pub_date: datetime.date) -> list[dict]:
    candidates = []
    root = ET.fromstring(raw)
    for sec in root.iter("seccion"):
        cod = (sec.attrib.get("codigo") or sec.attrib.get("num") or "").strip()
        nom = sec.attrib.get("nombre") or ""
        if cod != "2B" and "Oposiciones" not in nom:
            continue
        for dep in sec.iter("departamento"):
            dep_name = dep.attrib.get("nombre") or "Administración Pública"
            for epi in dep.iter("epigrafe"):
                epi_name = epi.attrib.get("nombre") or ""
                for it in epi.iter("item"):
                    _add_candidate(candidates, it, dep_name, epi_name, pub_date)
            for it in dep.findall("item"):  # ítems sin epígrafe
                _add_candidate(candidates, it, dep_name, "", pub_date)
    return candidates


def _add_candidate(candidates: list, it, dep_name: str, epi_name: str, pub_date: datetime.date) -> None:
    ident = (it.attrib.get("id") or it.findtext("identificador") or "").strip()
    title = _clean(it.findtext("titulo"))
    if not ident or not title:
        return
    candidates.append({
        "id": ident,
        "title": title,
        "dep_name": dep_name,
        "epigrafe": epi_name,
        "pub_date": pub_date,
        "url_html": (it.findtext("url_html") or it.findtext("urlHtm") or "").strip(),
        "url_xml": (it.findtext("url_xml") or it.findtext("urlXml") or "").strip(),
    })


def fetch_summary_day(pub_date: datetime.date) -> tuple[list[dict], bool]:
    """Devuelve (candidatas, ok). Un 404 (día sin BOE) cuenta como ok sin candidatas."""
    url = f"https://www.boe.es/datosabiertos/api/boe/sumario/{pub_date.strftime('%Y%m%d')}"
    try:
        raw = fetch_url(url, timeout=20)
    except NotFound:
        return [], True
    except Exception as exc:  # noqa: BLE001
        print(f"[{pub_date}] Sumario fallido: {exc}")
        return [], False
    if not raw.startswith("<"):
        print(f"[{pub_date}] Sumario no es XML")
        return [], False
    try:
        return parse_summary(raw, pub_date), True
    except ET.ParseError as exc:
        print(f"[{pub_date}] Sumario ilegible: {exc}")
        return [], False


def fetch_detail(c: dict) -> dict | None:
    try:
        raw = fetch_url(detail_url(c["id"], c.get("url_xml", "")), timeout=20)
        if not raw.startswith("<"):
            return None
        return parse_detail_xml(raw)
    except Exception as exc:  # noqa: BLE001
        print(f"[{c['id']}] XML fallido: {exc}")
        return None


# --------------------------------------------------------------------------------------
# Caché y validación
# --------------------------------------------------------------------------------------


def load_previous() -> tuple[dict[str, dict], int | None]:
    """Entradas válidas de la ejecución anterior (mismo esquema y detalle descargado) y su recuento."""
    if not os.path.exists(OUTPUT_PATH):
        return {}, None
    try:
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:  # noqa: BLE001
        return {}, None
    if data.get("schemaVersion") != SCHEMA_VERSION:
        return {}, None
    items = data.get("convocatorias", [])
    cache = {it["id"]: it for it in items if it.get("id") and it.get("detalleOk")}
    return cache, len(items)


def load_discarded() -> dict[str, str]:
    if not os.path.exists(DISCARDED_PATH):
        return {}
    try:
        with open(DISCARDED_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("schemaVersion") != SCHEMA_VERSION:
            return {}
        return dict(data.get("descartadas", {}))
    except Exception:  # noqa: BLE001
        return {}


def refresh_dates(item: dict, today: datetime.date) -> dict:
    pub_date = datetime.date.fromisoformat(item["fechaPublicacion"])
    end_date = datetime.date.fromisoformat(item["fechaFin"])
    dias_rest = business_days_left(today, end_date)
    item["diasRestantes"] = dias_rest
    item["esNovedad7d"] = (today - pub_date).days <= 7
    item["urgente5d"] = 0 <= dias_rest <= 5
    return item


def main() -> int:
    today = datetime.date.today()
    cache, prev_count = load_previous()
    discarded = load_discarded()
    dates = [today - datetime.timedelta(days=i) for i in range(DAYS_BACK)]
    dates = [d for d in dates if d.weekday() != 6]

    candidates_by_id: dict[str, dict] = {}
    failed_days = 0
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fetch_summary_day, d): d for d in dates}
        for fut in as_completed(futures):
            cands, ok = fut.result()
            failed_days += 0 if ok else 1
            for c in cands:
                candidates_by_id.setdefault(c["id"].lower(), c)
    if failed_days > len(dates) * MAX_FAILURE_RATIO:
        print(f"[ERROR] Fallaron {failed_days} de {len(dates)} sumarios. No se publica nada.")
        return 1

    items, to_fetch = [], []
    new_discarded: dict[str, str] = {}
    for cid, c in candidates_by_id.items():
        if cid in cache:
            items.append(refresh_dates(cache[cid], today))
        elif cid in discarded:
            new_discarded[cid] = discarded[cid]
        else:
            to_fetch.append(c)
    print(f"[INFO] Candidatas: {len(candidates_by_id)} | En caché: {len(items)} | Descartadas en caché: {len(new_discarded)} | XML a descargar: {len(to_fetch)}")

    failed_details = 0
    motivos: dict[str, int] = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fetch_detail, c): c for c in to_fetch}
        for fut in as_completed(futures):
            c = futures[fut]
            doc = fut.result()
            if doc is None:
                failed_details += 1
            entry, motivo = build_entry(c, today, doc)
            if entry:
                items.append(entry)
            else:
                motivos[motivo] = motivos.get(motivo, 0) + 1
                if doc is not None:  # solo se recuerdan descartes basados en el XML real
                    new_discarded[c["id"].lower()] = motivo
    if to_fetch and failed_details > len(to_fetch) * MAX_FAILURE_RATIO:
        print(f"[ERROR] Fallaron {failed_details} de {len(to_fetch)} XML. No se publica nada.")
        return 1
    for motivo, n in sorted(motivos.items(), key=lambda kv: -kv[1]):
        print(f"[INFO] Descartadas ({motivo}): {n}")

    if prev_count and len(items) < prev_count * MIN_COUNT_RATIO and os.environ.get("OPORADAR_FORCE") != "1":
        print(f"[ERROR] El total baja de {prev_count} a {len(items)} (más de un {int((1 - MIN_COUNT_RATIO) * 100)} %). "
              "No se publica. Usa OPORADAR_FORCE=1 si es correcto.")
        return 1

    items.sort(key=lambda x: (x["diasRestantes"] < 0, x["fechaFin"], -(x.get("plazas") or 0)))
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(
            {
                "schemaVersion": SCHEMA_VERSION,
                "updatedAt": now,
                "windowDays": DAYS_BACK,
                "count": len(items),
                "convocatorias": items,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    with open(DISCARDED_PATH, "w", encoding="utf-8") as f:
        json.dump({"schemaVersion": SCHEMA_VERSION, "updatedAt": now, "descartadas": dict(sorted(new_discarded.items()))},
                  f, ensure_ascii=False, indent=0)
    pendientes = sum(1 for it in items if not it.get("detalleOk"))
    print(f"[OK] Guardadas {len(items)} convocatorias ({pendientes} sin XML, se reintentarán) en {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
