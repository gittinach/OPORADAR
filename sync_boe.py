#!/usr/bin/env python3
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

SCHEMA_VERSION = 2
DAYS_BACK = 45
MAX_WORKERS = 6
OUTPUT_PATH = os.path.join("data", "convocatorias.json")
HEADERS = {"Accept": "application/xml, text/xml, */*", "User-Agent": "OpoRadarBot/2.0"}
HOLIDAYS = {"01-01", "01-06", "05-01", "08-15", "10-12", "11-01", "12-06", "12-08", "12-25"}

EXCLUDE_TITLE_RX = re.compile(
    r"lista\s+(?:provisional\s+|definitiva\s+)?de\s+(?:personas\s+)?(?:admitid|excluid)|"
    r"relaci[oó]n\s+(?:provisional\s+|definitiva\s+)?de\s+(?:personas\s+)?(?:admitid|aprobad|excluid)|"
    r"se\s+(?:hace\s+p[uú]blica|publica)\s+la\s+relaci[oó]n|"
    r"tribunal\s+calificador|nombramiento\s+de\s+funcionari|adjudicaci[oó]n\s+de\s+puestos?|"
    r"emplazamiento|recurso\s+contencioso|fecha\s+(?:y\s+lugar\s+)?del\s+(?:primer\s+|segundo\s+)?ejercicio|"
    r"libre\s+designaci[oó]n|provisi[oó]n\s+de\s+puestos?|comisi[oó]n\s+de\s+servicios|"
    r"concurso\s+(?:espec[ií]fico|general|de\s+traslados?|unitario|de\s+m[eé]ritos\s+para\s+la\s+provisi[oó]n)|"
    r"catedr[aá]tic|profesor(?:a|es)?\s+titular(?:es)?\s+de\s+universidad|cuerpos\s+docentes\s+universitarios|"
    r"profesor(?:a)?\s+(?:permanente\s+laboral|contratad[oa]\s+doctor|ayudante\s+doctor)|"
    r"correcci[oó]n\s+de\s+(?:errores|erratas)|modificaci[oó]n\s+de\s+(?:las\s+)?bases|"
    r"se\s+declara\s+desiert|se\s+deja\s+sin\s+efecto|anulaci[oó]n|desistimiento|"
    r"resultado\s+del\s+sorteo|baremaci[oó]n|ampliaci[oó]n\s+de\s+plazo",
    re.I,
)

INCLUDE_TITLE_RX = re.compile(
    r"\bconvoca(?:toria|n|da|s)?\b|proceso\s+selectivo|pruebas?\s+selectivas?|"
    r"acceso\s+libre|ingreso\s+en\s+(?:el\s+cuerpo|la\s+escala)|"
    r"para\s+proveer\s+(?:una|varias|\d+)|plazas?\s+de\b|oposici[oó]n|bolsa\s+de\s+empleo",
    re.I,
)

EXCLUDE_BODY_RX = re.compile(
    r"sistema\s+de\s+libre\s+designaci[oó]n|provisi[oó]n\s+de\s+puestos?\s+de\s+trabajo|"
    r"concurso\s+de\s+traslados?|por\s+el\s+sistema\s+de\s+movilidad",
    re.I,
)

CCAA_MAP = [
    ("Andalucía", r"Andaluc[ií]a|Junta\s+de\s+Andaluc[ií]a|Sevilla|M[aá]laga|C[aá]diz|C[oó]rdoba|Granada|Almer[ií]a|Huelva|Ja[eé]n"),
    ("Aragón", r"Arag[oó]n|Zaragoza|Huesca|Teruel"),
    ("Principado de Asturias", r"Asturias|Oviedo|Gij[oó]n|Avil[eé]s"),
    ("Illes Balears", r"Balears|Baleares|Palma|Mallorca|Menorca|Ibiza|Eivissa"),
    ("Canarias", r"Canarias|Las\s+Palmas|Tenerife|Santa\s+Cruz\s+de\s+Tenerife|Gran\s+Canaria|Lanzarote|Fuerteventura"),
    ("Cantabria", r"Cantabria|Santander|Torrelavega"),
    ("Castilla-La Mancha", r"Castilla[-\s]+La\s+Mancha|Albacete|Ciudad\s+Real|Cuenca|Guadalajara|Toledo"),
    ("Castilla y León", r"Castilla\s+y\s+Le[oó]n|[ÁA]vila|Burgos|Le[oó]n|Palencia|Salamanca|Segovia|Soria|Valladolid|Zamora"),
    ("Cataluña", r"Catalu[ñn]a|Catalunya|Barcelona|Girona|Gerona|Lleida|L[eé]rida|Tarragona"),
    ("Comunitat Valenciana", r"Valenciana|Valencia|Val[eè]ncia|Alicante|Alacant|Castell[oó]n|Castell[oó]"),
    ("Extremadura", r"Extremadura|Badajoz|C[aá]ceres|M[eé]rida"),
    ("Galicia", r"Galicia|Xunta|Coru[ñn]a|Lugo|Ourense|Orense|Pontevedra|Vigo|Santiago\s+de\s+Compostela"),
    ("Comunidad de Madrid", r"Comunidad\s+de\s+Madrid|\bMadrid\b|M[oó]stoles|Alcal[aá]\s+de\s+Henares|Fuenlabrada|Getafe|Legan[eé]s|Alcorc[oó]n"),
    ("Región de Murcia", r"Murcia|Cartagena|Lorca"),
    ("Comunidad Foral de Navarra", r"Navarra|Pamplona|Iru[ñn]a"),
    ("País Vasco", r"Pa[ií]s\s+Vasco|Euskadi|[ÁA]lava|Araba|Bizkaia|Vizcaya|Gipuzkoa|Guip[uú]zcoa|Bilbao|Donostia|San\s+Sebasti[aá]n|Vitoria"),
    ("La Rioja", r"La\s+Rioja|Logro[ñn]o"),
    ("Ceuta", r"\bCeuta\b"),
    ("Melilla", r"\bMelilla\b"),
]

PROVINCIAS = [
    "Álava", "Albacete", "Alicante", "Almería", "Asturias", "Ávila", "Badajoz", "Barcelona",
    "Burgos", "Cáceres", "Cádiz", "Cantabria", "Castellón", "Ceuta", "Ciudad Real", "Córdoba",
    "Cuenca", "Girona", "Granada", "Guadalajara", "Gipuzkoa", "Huelva", "Huesca", "Illes Balears",
    "Jaén", "A Coruña", "La Rioja", "Las Palmas", "León", "Lleida", "Lugo", "Madrid", "Málaga",
    "Melilla", "Murcia", "Navarra", "Ourense", "Palencia", "Pontevedra", "Salamanca",
    "Santa Cruz de Tenerife", "Segovia", "Sevilla", "Soria", "Tarragona", "Teruel", "Toledo",
    "Valencia", "Valladolid", "Bizkaia", "Zamora", "Zaragoza",
]

WORDS_NUM = {
    "una": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
    "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
    "dieciseis": 16, "dieciséis": 16, "diecisiete": 17, "dieciocho": 18, "diecinueve": 19,
    "veinte": 20, "veinticinco": 25, "treinta": 30, "cuarenta": 40, "cincuenta": 50,
    "sesenta": 60, "setenta": 70, "ochenta": 80, "noventa": 90, "cien": 100,
}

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
    "E1": ("Sin titulación / Escolaridad", "Sin titulación académica o Certificado de Escolaridad (Grupo E1)"),
}


def add_business_days(pub_date: datetime.date, days: int = 20) -> datetime.date:
    cur = pub_date
    count = 0
    while count < days:
        cur += datetime.timedelta(days=1)
        if cur.weekday() < 5 and cur.strftime("%m-%d") not in HOLIDAYS:
            count += 1
    return cur


def business_days_left(today: datetime.date, end_date: datetime.date) -> int:
    if end_date < today:
        return -1
    cur = today
    left = 0
    while cur < end_date:
        cur += datetime.timedelta(days=1)
        if cur.weekday() < 5 and cur.strftime("%m-%d") not in HOLIDAYS:
            left += 1
    return left


def fetch_url(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace").strip()


def fetch_detail_text(ident: str, url_xml: str) -> str:
    xml_url = url_xml or f"https://www.boe.es/diario_boe/xml.php?id={ident}"
    if xml_url.startswith("/"):
        xml_url = f"https://www.boe.es{xml_url}"
    try:
        raw = fetch_url(xml_url, timeout=15)
        if not raw.startswith("<"):
            return ""
        root = ET.fromstring(raw)
        texto = root.find(".//texto")
        node = texto if texto is not None else root
        return re.sub(r"\s+", " ", " ".join(node.itertext())).strip()
    except Exception:
        return ""


def detect_geo(title: str, dep_name: str, ambito: str) -> tuple[str, str, str]:
    txt = f"{title} {dep_name}"
    ccaa = "Sin especificar"
    for ccaa_name, rx in CCAA_MAP:
        if re.search(rx, txt, re.I):
            ccaa = ccaa_name
            break

    provincia = ""
    m_paren = re.search(r"\(([^()]{3,35})\)", title)
    if m_paren:
        cand = m_paren.group(1).strip()
        for p in PROVINCIAS:
            if p.lower() in cand.lower():
                provincia = p
                break
    if not provincia:
        for p in PROVINCIAS:
            if re.search(rf"\b{re.escape(p)}\b", txt, re.I):
                provincia = p
                break

    if ccaa == "Sin especificar" and ambito in ("Estatal", "AGE Laboral", "Justicia"):
        return "Nacional / Todo el Estado", "Nacional", "Nacional"
    if provincia and ccaa != "Sin especificar":
        return f"{provincia} ({ccaa})", ccaa, provincia
    if ccaa != "Sin especificar":
        return ccaa, ccaa, provincia or ccaa
    return "Consultar bases en BOE", "Sin especificar", "Sin especificar"


def detect_area(title: str, dep_name: str) -> str:
    txt = f"{title} {dep_name}"
    rules = [
        ("Informática y TIC", r"Inform[aá]tic|Sistemas\s+y\s+Tecnolog[ií]as|TIC\b|Ciberseguridad|Programador|Analista"),
        ("Sanidad y Salud", r"Enfermer|M[eé]dic|Sanidad|Salud|Celador|Fisioterap|Farmac|Veterinari|Psic[oó]log|TCAE|Auxiliar\s+de\s+Cl[ií]nica"),
        ("Justicia", r"Justicia|Auxilio\s+Judicial|Tramitaci[oó]n\s+Procesal|Gesti[oó]n\s+Procesal|Letrados"),
        ("Seguridad y Emergencias", r"Polic[ií]a|Bombero|Extinci[oó]n|Movilidad|Seguridad|Guardia|Agente\s+Forestal|Protecci[oó]n\s+Civil"),
        ("Ingeniería y Arquitectura", r"Ingenier|Arquitect|Obras\s+P[uú]blicas|Urbanismo|Top[oó]grafo|Delineante"),
        ("Educación, Ciencia y Cultura", r"Profesor|Maestro|Docente|Educaci[oó]n|Biblioteca|Archivo|Museo|Universidad|Investigador|Educador"),
        ("Hacienda y Economía", r"Hacienda|Intervenci[oó]n|Auditor|Economista|Contabilidad|Tribut|Tesorer[ií]a|Recaudaci[oó]n"),
        ("Oficios y Servicios", r"Subalterno|Ordenanza|Conserje|Operario|Pe[oó]n|Mantenimiento|Conductor|Jardiner|Limpieza|Oficial\s+de|Alba[ñn]il|Electricista|Fontanero"),
    ]
    for label, rx in rules:
        if re.search(rx, txt, re.I):
            return label
    return "Administración General"


def infer_group(title: str, body: str, is_laboral: bool) -> str:
    scope = f"{title} {body[:4000]}"
    m_exp = re.search(r"(?:subgrupo|grupo)\s+(?:profesional\s+)?(A1|A2|C1|C2|AP|B|M3|M2|M1|E2|E1)\b", scope, re.I)
    if m_exp:
        return m_exp.group(1).upper()
    m_title = re.search(r"\b(A1|A2|C1|C2|AP|M3|M2|M1|E2|E1)\b", title)
    if m_title:
        return m_title.group(1).upper()
    if re.search(r"Cuerpo\s+Superior|Facultativo|M[eé]dic[oa]\b|Arquitect[oa]\b|Ingenier[oa]\b|T[eé]cnico\s+de\s+Administraci[oó]n\s+General", title, re.I):
        return "M3" if is_laboral else "A1"
    if re.search(r"Cuerpo\s+de\s+Gesti[oó]n|Diplomad[oa]|Enfermer|Trabajador(?:a)?\s+Social|Arquitect[oa]\s+T[eé]cnic|Ingenier[oa]\s+T[eé]cnic", title, re.I):
        return "M2" if is_laboral else "A2"
    if re.search(r"Subalterno|Ordenanza|Conserje|Pe[oó]n|Operario|Celador|Limpiador", title, re.I):
        return "E1" if is_laboral else "AP"
    if re.search(r"Auxiliar\s+Administrativo|Auxilio\s+Judicial", title, re.I):
        return "E2" if is_laboral else "C2"
    if re.search(r"Administrativo\b|Polic[ií]a\s+Local|Bombero|Agente\s+de\s+Hacienda|Tramitaci[oó]n\s+Procesal", title, re.I):
        return "M1" if is_laboral else "C1"
    return "Sin especificar"


def infer_titulacion(title: str, body: str, grupo: str) -> tuple[str, str]:
    scope = f"{title} {body[:4000]}"
    if grupo in GROUP_TO_TITULACION:
        return GROUP_TO_TITULACION[grupo]
    if re.search(r"Doctorado|Licenciad|Grado\s+Universitario|M[eé]dic|Facultativo|Cuerpo\s+Superior", scope, re.I):
        return "Grado / Licenciatura", "Grado universitario, Licenciatura o equivalente (según bases)"
    if re.search(r"Diplomad|Ingeniero\s+T[eé]cnico|Arquitecto\s+T[eé]cnico|Enfermer|Trabajador\s+Social", scope, re.I):
        return "Grado / Diplomatura", "Grado universitario, Diplomatura o Ing./Arq. Técnica"
    if re.search(r"Bachiller|T[eé]cnico\s+Superior|Formaci[oó]n\s+Profesional\s+de\s+Grado", scope, re.I):
        return "Bachillerato / Técnico FP", "Bachillerato, Técnico FP o equivalente"
    if re.search(r"Educaci[oó]n\s+Secundaria|Graduado\s+en\s+ESO|Auxiliar\s+Administrativo", scope, re.I):
        return "ESO / FP Básico", "Graduado en ESO, FP Básico o equivalente"
    if re.search(r"sin\s+titulaci[oó]n|certificado\s+de\s+escolaridad|agrupaciones\s+profesionales", scope, re.I):
        return "Sin titulación / Escolaridad", "Sin requisito de titulación académica"
    return "Consultar bases oficiales", "Consultar requisitos de titulación en BOE"


def parse_number_token(token: str) -> int | None:
    tok = token.strip().lower()
    if tok in WORDS_NUM:
        return WORDS_NUM[tok]
    cleaned = tok.replace(".", "")
    if cleaned.isdigit():
        val = int(cleaned)
        if 1 <= val <= 50000:
            return val
    return None


def infer_plazas(title: str, body: str) -> tuple[int, str]:
    words_rx = "|".join(WORDS_NUM.keys())
    num_rx = rf"(?:\d{{1,2}}(?:\.\d{{3}})+|\d{{1,5}}|{words_rx})"

    # 1. Total explícito en título o inicio del texto
    for source_label, text in [("sumario BOE", title), ("texto BOE", body[:3500])]:
        m_tot = re.search(
            rf"(?:un\s+total\s+de|se\s+convocan?|para\s+(?:cubrir|proveer))\s+({num_rx})\s+plazas?\b",
            text,
            re.I,
        )
        if m_tot:
            val = parse_number_token(m_tot.group(1))
            if val:
                return val, f"{val} plaza(s) ({source_label})"

    # 2. Número directo en título o cuerpo
    for source_label, text in [("sumario BOE", title), ("texto BOE", body[:3000])]:
        m_dir = re.search(rf"\b({num_rx})\s+plazas?\b", text, re.I)
        if m_dir:
            val = parse_number_token(m_dir.group(1))
            if val:
                return val, f"{val} plaza(s) ({source_label})"

    # 3. Extractos locales con "varias plazas": sumar menciones por categoría si existen
    if re.search(r"varias\s+plazas", title, re.I) and body:
        matches = re.findall(rf"\b({num_rx})\s+plazas?\s+de\b", body[:4000], re.I)
        nums = [n for n in (parse_number_token(x) for x in matches) if n]
        if nums and sum(nums) <= 5000:
            total = sum(nums)
            return total, f"{total} plaza(s) sumadas en extracto BOE"

    return 0, "No especificado en extracto (ver bases BOE)"


def infer_deadline(pub_date: datetime.date, body: str) -> tuple[datetime.date, str]:
    words_rx = "|".join(WORDS_NUM.keys())
    scope = body[:8000]
    m_days = re.search(
        rf"plazo\s+(?:de\s+presentaci[oó]n[^.{{}}]{{0,120}}?ser[aá]\s+de|de)\s+(\d{{1,2}}|{words_rx})\s+d[ií]as\s+(h[aá]biles|naturales)",
        scope,
        re.I,
    )
    if m_days:
        num = parse_number_token(m_days.group(1))
        kind = m_days.group(2).lower()
        if num and 5 <= num <= 60:
            if "natural" in kind:
                return pub_date + datetime.timedelta(days=num), f"{num} días naturales (según BOE)"
            return add_business_days(pub_date, num), f"{num} días hábiles (según BOE)"

    if re.search(r"plazo\s+(?:de\s+presentaci[oó]n[^.]{0,100}?)?(?:de\s+)?(?:un|1)\s+mes\b", scope, re.I):
        return pub_date + datetime.timedelta(days=30), "1 mes natural (según BOE)"

    return add_business_days(pub_date, 20), "20 días hábiles (estimado)"


def infer_sistema(title: str, body: str) -> str:
    scope = f"{title} {body[:4000]}"
    if re.search(r"concurso[-\s]?oposici[oó]n", scope, re.I):
        return "Concurso-oposición"
    if re.search(r"\boposici[oó]n\b", scope, re.I):
        return "Oposición libre" if re.search(r"acceso\s+libre|turno\s+libre", scope, re.I) else "Oposición"
    if re.search(r"sistema\s+de\s+concurso\b|mediante\s+concurso\b|\bconcurso\s+de\s+m[eé]ritos\b", scope, re.I):
        return "Concurso"
    return "Consultar bases"


def build_entry(raw_item: dict, today: datetime.date, body: str) -> dict | None:
    ident = raw_item["id"]
    title = raw_item["title"]
    dep_name = raw_item["dep_name"]
    pub_date = raw_item["pub_date"]
    url_html = raw_item["url_html"]

    head_body = body[:1800]
    has_libre_kw = bool(re.search(r"acceso\s+libre|turno\s+libre|sistema\s+general\s+de\s+acceso", f"{title} {head_body}", re.I))
    if head_body and EXCLUDE_BODY_RX.search(head_body) and not has_libre_kw:
        return None

    full_header = f"{dep_name} {title}"
    laboral_scope = f"{title} {body[:1400]}"
    is_func_explicit = bool(re.search(r"funcionari[oa]s?\s+de\s+carrera|escala\s+de\s+administraci[oó]n", title, re.I))
    is_laboral = (not is_func_explicit) and bool(
        re.search(r"personal\s+laboral|convenio\s+[uú]nico|convenio\s+colectivo|contrato\s+laboral|laboral\s+fijo", laboral_scope, re.I)
    )

    is_local = bool(re.search(r"Administraci[oó]n\s+Local|Ayuntamiento|Diputaci[oó]n|Cabildo|Consell|Mancomunidad", full_header, re.I))
    is_auto = bool(re.search(r"Comunidad|Xunta|Junta\s+de|Generalitat|Gobierno\s+de\s+(?!Espa[ñn]a)|Principado|Regi[oó]n\s+de\s+Murcia|\bUniversidad\b", full_header, re.I))
    is_justicia = bool(re.search(r"Justicia|Auxilio\s+Judicial|Tramitaci[oó]n\s+Procesal|Gesti[oó]n\s+Procesal", full_header, re.I))

    if is_laboral:
        ambito = "Laboral CCAA/Local" if (is_local or is_auto) else "AGE Laboral"
    elif is_local:
        ambito = "Local"
    elif is_auto:
        ambito = "Autonómica"
    elif is_justicia and not re.search(r"Penitenciarias", full_header, re.I):
        ambito = "Justicia"
    else:
        ambito = "Estatal"

    territorio, ccaa, provincia = detect_geo(title, dep_name, ambito)
    area = detect_area(title, dep_name)
    grupo = infer_group(title, body, is_laboral)
    nivel_titulacion, titulacion_desc = infer_titulacion(title, body, grupo)
    plazas, desglose = infer_plazas(title, body)
    sistema = infer_sistema(title, body)

    end_date, plazo_detalle = infer_deadline(pub_date, body)
    dias_rest = business_days_left(today, end_date)
    dias_pub = (today - pub_date).days

    promo_scope = f"{title} {body[:2500]}"
    has_promo = bool(re.search(r"promoci[oó]n\s+interna", promo_scope, re.I))
    is_promo_only = has_promo and not has_libre_kw
    es_turno_libre = not is_promo_only
    es_extracto_local = is_local and (len(body) < 2500 or bool(re.search(r"Bolet[ií]n\s+Oficial\s+de\s+la\s+Provincia|referente\s+a\s+la\s+convocatoria", f"{title} {body}", re.I)))
    es_destacada = (ambito in ("Estatal", "AGE Laboral", "Justicia", "Autonómica")) or (plazas >= 5)

    boe_url = url_html or f"https://www.boe.es/diario_boe/txt.php?id={ident}"
    if boe_url.startswith("/"):
        boe_url = f"https://www.boe.es{boe_url}"
    apply_url = "https://ips.redsara.es/IPSC/secure/buscarConvocatorias?form=L" if ambito in ("Estatal", "AGE Laboral", "Justicia") else boe_url

    return {
        "id": ident.lower(),
        "regimen": "LABORAL" if is_laboral else "FUNCIONARIO",
        "tipoVinculo": "Personal laboral fijo" if is_laboral else "Funcionario de carrera",
        "titulo": title[:240],
        "organismo": dep_name,
        "ambito": ambito,
        "territorio": territorio,
        "ccaa": ccaa,
        "provincia": provincia,
        "area": area,
        "grupo": grupo,
        "nivelTitulacion": nivel_titulacion,
        "titulacion": titulacion_desc,
        "plazas": plazas,
        "plazasLibres": 0 if is_promo_only else plazas,
        "plazasInternas": plazas if has_promo else 0,
        "plazasReservadas": 0,
        "desglosePlazas": f"{desglose} · {plazo_detalle}",
        "sistema": sistema,
        "esTurnoLibre": es_turno_libre,
        "esExtractoLocal": es_extracto_local,
        "esDestacada": es_destacada,
        "estadoManual": None,
        "fechaPublicacion": pub_date.strftime("%Y-%m-%d"),
        "fechaFin": end_date.strftime("%Y-%m-%d"),
        "diasRestantes": dias_rest,
        "esNovedad7d": dias_pub <= 7,
        "urgente5d": 0 <= dias_rest <= 5,
        "fechaExamenEstimada": "Según calendario del tribunal",
        "tasa": "Consultar BOE",
        "tasaDetalle": "Consultar importe exacto y exenciones en BOE / IPS",
        "salarioAnual": "Según escala/convenio",
        "numTemas": "Consultar programa BOE",
        "boletin": f"{ident} ({pub_date.strftime('%d/%m/%Y')})",
        "urlBoletin": boe_url,
        "urlSolicitud": apply_url,
        "temario": "Consultar anexo de programa en el BOE.",
        "ejercicios": ["Ver bases específicas en el documento BOE enlazado."],
        "requisitos": ["Ver requisitos específicos en el documento BOE enlazado."],
    }


def fetch_summary_day(pub_date: datetime.date) -> list[dict]:
    url = f"https://www.boe.es/datosabiertos/api/boe/sumario/{pub_date.strftime('%Y%m%d')}"
    try:
        raw = fetch_url(url, timeout=20)
    except Exception as exc:
        print(f"[{pub_date}] Sumario omitido: {exc}")
        return []

    candidates = []
    if not raw.startswith("<"):
        return candidates
    root = ET.fromstring(raw)
    for sec in root.findall(".//seccion"):
        cod = (sec.attrib.get("codigo") or sec.attrib.get("num") or "").strip()
        nom = sec.attrib.get("nombre") or ""
        if cod != "2B" and "Oposiciones" not in nom:
            continue
        for dep in sec.findall(".//departamento"):
            dep_name = dep.attrib.get("nombre") or "Administración Pública"
            for it in dep.findall(".//item"):
                ident = (it.attrib.get("id") or it.findtext("identificador") or "").strip()
                title = (it.findtext("titulo") or "").strip()
                if not ident or not title:
                    continue
                if EXCLUDE_TITLE_RX.search(title) or not INCLUDE_TITLE_RX.search(title):
                    continue
                candidates.append({
                    "id": ident,
                    "title": title,
                    "dep_name": dep_name,
                    "pub_date": pub_date,
                    "url_html": (it.findtext("url_html") or it.findtext("urlHtm") or "").strip(),
                    "url_xml": (it.findtext("url_xml") or it.findtext("urlXml") or "").strip(),
                })
    return candidates


def load_cache() -> dict[str, dict]:
    if not os.path.exists(OUTPUT_PATH):
        return {}
    try:
        with open(OUTPUT_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("schemaVersion") != SCHEMA_VERSION:
            return {}
        return {item["id"]: item for item in data.get("convocatorias", []) if item.get("id")}
    except Exception:
        return {}


def refresh_dates(item: dict, today: datetime.date) -> dict:
    pub_date = datetime.date.fromisoformat(item["fechaPublicacion"])
    end_date = datetime.date.fromisoformat(item["fechaFin"])
    dias_rest = business_days_left(today, end_date)
    dias_pub = (today - pub_date).days
    item["diasRestantes"] = dias_rest
    item["esNovedad7d"] = dias_pub <= 7
    item["urgente5d"] = 0 <= dias_rest <= 5
    return item


def main():
    today = datetime.date.today()
    cache = load_cache()
    dates = [today - datetime.timedelta(days=i) for i in range(DAYS_BACK) if (today - datetime.timedelta(days=i)).weekday() != 6]

    candidates_by_id = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fetch_summary_day, d): d for d in dates}
        for fut in as_completed(futures):
            for c in fut.result():
                cid = c["id"].lower()
                if cid not in candidates_by_id:
                    candidates_by_id[cid] = c

    items = []
    to_fetch = []
    for cid, c in candidates_by_id.items():
        if cid in cache:
            items.append(refresh_dates(cache[cid], today))
        else:
            to_fetch.append(c)

    print(f"[INFO] Candidatas: {len(candidates_by_id)} | En caché: {len(items)} | Nuevas XML a descargar: {len(to_fetch)}")

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(fetch_detail_text, c["id"], c["url_xml"]): c for c in to_fetch}
        for fut in as_completed(futures):
            c = futures[fut]
            body = fut.result()
            entry = build_entry(c, today, body)
            if entry:
                items.append(entry)

    items.sort(key=lambda x: (x["diasRestantes"] < 0, not x.get("esDestacada", False), x["fechaFin"]))
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(
            {
                "schemaVersion": SCHEMA_VERSION,
                "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "windowDays": DAYS_BACK,
                "count": len(items),
                "convocatorias": items,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    print(f"[OK] Guardadas {len(items)} convocatorias limpias en {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
