#!/usr/bin/env python3
"""
Recolector enriquecido del Boletín Oficial del Estado (BOE - Sección II.B).
Extrae convocatorias de empleo público (Funcionario y Laboral) de los últimos 30 días,
infiere provincia/CCAA, área funcional, grupo/subgrupo, plazas, sistema y plazos hábiles.
"""

import datetime
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

DAYS_BACK = 30
OUTPUT_PATH = os.path.join("data", "convocatorias.json")
FIXED_NATIONAL_HOLIDAYS = {
    "01-01", "01-06", "05-01", "08-15", "10-12", "11-01", "12-06", "12-08", "12-25"
}

# Anuncios de la Sección II.B que NO son nuevas convocatorias abiertas
EXCLUDE_PATTERN = re.compile(
    r"lista\s+(?:provisional\s+|definitiva\s+)?de\s+(?:personas\s+)?admitid|"
    r"relaci[oó]n\s+(?:provisional\s+|definitiva\s+)?de\s+(?:personas\s+)?admitid|"
    r"relaci[oó]n\s+de\s+(?:personas\s+)?aprobad|"
    r"aspirantes\s+(?:admitid|aprobad|que\s+han\s+superado)|"
    r"tribunal\s+calificador|composici[oó]n\s+del\s+tribunal|designaci[oó]n\s+del\s+tribunal|"
    r"nombramiento\s+de\s+funcionari|nombramiento\s+como\s+personal|"
    r"adjudicaci[oó]n\s+de\s+puestos|formalizaci[oó]n\s+de\s+contrat|"
    r"emplazamiento|recurso\s+contencioso|fecha\s+(?:y\s+lugar\s+)?del\s+(?:primer\s+)?ejercicio|"
    r"correcci[oó]n\s+de\s+errores\s+de\s+la\s+resoluci[oó]n\s+por\s+la\s+que\s+se\s+aprueba\s+la\s+relaci[oó]n",
    re.IGNORECASE,
)

# Mapa de provincias -> Comunidad Autónoma
PROVINCE_TO_CCAA = {
    "Álava": "País Vasco", "Araba": "País Vasco", "Vitoria": "País Vasco",
    "Albacete": "Castilla-La Mancha",
    "Alicante": "Comunitat Valenciana", "Alacant": "Comunitat Valenciana", "Elche": "Comunitat Valenciana",
    "Almería": "Andalucía",
    "Asturias": "Principado de Asturias", "Oviedo": "Principado de Asturias", "Gijón": "Principado de Asturias",
    "Ávila": "Castilla y León",
    "Badajoz": "Extremadura", "Mérida": "Extremadura",
    "Barcelona": "Cataluña", "Hospitalet": "Cataluña", "Terrassa": "Cataluña", "Badalona": "Cataluña", "Sabadell": "Cataluña",
    "Burgos": "Castilla y León",
    "Cáceres": "Extremadura",
    "Cádiz": "Andalucía", "Jerez": "Andalucía", "Algeciras": "Andalucía",
    "Cantabria": "Cantabria", "Santander": "Cantabria",
    "Castellón": "Comunitat Valenciana", "Castelló": "Comunitat Valenciana",
    "Ciudad Real": "Castilla-La Mancha",
    "Córdoba": "Andalucía",
    "Cuenca": "Castilla-La Mancha",
    "Girona": "Cataluña", "Gerona": "Cataluña",
    "Granada": "Andalucía",
    "Guadalajara": "Castilla-La Mancha",
    "Gipuzkoa": "País Vasco", "Guipúzcoa": "País Vasco", "San Sebastián": "País Vasco", "Donostia": "País Vasco",
    "Huelva": "Andalucía",
    "Huesca": "Aragón",
    "Illes Balears": "Illes Balears", "Baleares": "Illes Balears", "Palma": "Illes Balears", "Mallorca": "Illes Balears", "Ibiza": "Illes Balears", "Menorca": "Illes Balears",
    "Jaén": "Andalucía",
    "A Coruña": "Galicia", "La Coruña": "Galicia", "Santiago de Compostela": "Galicia", "Ferrol": "Galicia",
    "La Rioja": "La Rioja", "Logroño": "La Rioja",
    "Las Palmas": "Canarias", "Gran Canaria": "Canarias", "Lanzarote": "Canarias", "Fuerteventura": "Canarias",
    "León": "Castilla y León", "Ponferrada": "Castilla y León",
    "Lleida": "Cataluña", "Lérida": "Cataluña",
    "Lugo": "Galicia",
    "Madrid": "Comunidad de Madrid", "Móstoles": "Comunidad de Madrid", "Alcalá de Henares": "Comunidad de Madrid", "Fuenlabrada": "Comunidad de Madrid", "Leganés": "Comunidad de Madrid", "Getafe": "Comunidad de Madrid", "Alcorcón": "Comunidad de Madrid",
    "Málaga": "Andalucía", "Marbella": "Andalucía",
    "Murcia": "Región de Murcia", "Cartagena": "Región de Murcia", "Lorca": "Región de Murcia",
    "Navarra": "Comunidad Foral de Navarra", "Pamplona": "Comunidad Foral de Navarra",
    "Ourense": "Galicia", "Orense": "Galicia",
    "Palencia": "Castilla y León",
    "Pontevedra": "Galicia", "Vigo": "Galicia",
    "Salamanca": "Castilla y León",
    "Santa Cruz de Tenerife": "Canarias", "Tenerife": "Canarias", "La Laguna": "Canarias",
    "Segovia": "Castilla y León",
    "Sevilla": "Andalucía", "Dos Hermanas": "Andalucía",
    "Soria": "Castilla y León",
    "Tarragona": "Cataluña", "Reus": "Cataluña",
    "Teruel": "Aragón",
    "Toledo": "Castilla-La Mancha", "Talavera de la Reina": "Castilla-La Mancha",
    "Valencia": "Comunitat Valenciana", "València": "Comunitat Valenciana",
    "Valladolid": "Castilla y León",
    "Bizkaia": "País Vasco", "Vizcaya": "País Vasco", "Bilbao": "País Vasco", "Barakaldo": "País Vasco",
    "Zamora": "Castilla y León",
    "Zaragoza": "Aragón",
    "Ceuta": "Ceuta",
    "Melilla": "Melilla",
}

CCAA_KEYWORDS = [
    (re.compile(r"Andaluc[ií]a|Junta\s+de\s+Andaluc[ií]a", re.I), "Andalucía"),
    (re.compile(r"Arag[oó]n|Gobierno\s+de\s+Arag[oó]n", re.I), "Aragón"),
    (re.compile(r"Asturias|Principado\s+de\s+Asturias", re.I), "Principado de Asturias"),
    (re.compile(r"Illes\s+Balears|Islas\s+Baleares|Govern\s+de\s+les\s+Illes", re.I), "Illes Balears"),
    (re.compile(r"Canarias|Gobierno\s+de\s+Canarias", re.I), "Canarias"),
    (re.compile(r"Cantabria|Gobierno\s+de\s+Cantabria", re.I), "Cantabria"),
    (re.compile(r"Castilla[-\s]+La\s+Mancha", re.I), "Castilla-La Mancha"),
    (re.compile(r"Castilla\s+y\s+Le[oó]n|Junta\s+de\s+Castilla\s+y\s+Le[oó]n", re.I), "Castilla y León"),
    (re.compile(r"Catalu[ñn]a|Catalunya|Generalitat\s+de\s+Catalunya", re.I), "Cataluña"),
    (re.compile(r"Comunitat\s+Valenciana|Comunidad\s+Valenciana|Generalitat\s+Valenciana", re.I), "Comunitat Valenciana"),
    (re.compile(r"Extremadura|Junta\s+de\s+Extremadura", re.I), "Extremadura"),
    (re.compile(r"Galicia|Xunta\s+de\s+Galicia", re.I), "Galicia"),
    (re.compile(r"Comunidad\s+de\s+Madrid", re.I), "Comunidad de Madrid"),
    (re.compile(r"Regi[oó]n\s+de\s+Murcia", re.I), "Región de Murcia"),
    (re.compile(r"Navarra|Gobierno\s+de\s+Navarra", re.I), "Comunidad Foral de Navarra"),
    (re.compile(r"Pa[ií]s\s+Vasco|Euskadi|Gobierno\s+Vasco", re.I), "País Vasco"),
    (re.compile(r"La\s+Rioja|Gobierno\s+de\s+La\s+Rioja", re.I), "La Rioja"),
    (re.compile(r"Ciudad\s+de\s+Ceuta", re.I), "Ceuta"),
    (re.compile(r"Ciudad\s+de\s+Melilla", re.I), "Melilla"),
]

SPANISH_NUMBERS = {
    "una": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
    "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
    "dieciséis": 16, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18,
    "diecinueve": 19, "veinte": 20, "veinticinco": 25, "treinta": 30,
    "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70,
    "ochenta": 80, "noventa": 90, "cien": 100,
}

PROVINCE_REGEXES = [
    (re.compile(rf"(?:\(\s*{re.escape(prov)}\s*\)|\bde\s+{re.escape(prov)}\b|\b{re.escape(prov)}\b)", re.I), prov, ccaa)
    for prov, ccaa in sorted(PROVINCE_TO_CCAA.items(), key=lambda x: len(x[0]), reverse=True)
]


def add_business_days(pub_date: datetime.date, business_days: int = 20) -> datetime.date:
    cur = pub_date
    added = 0
    while added < business_days:
        cur += datetime.timedelta(days=1)
        if cur.weekday() >= 5 or cur.strftime("%m-%d") in FIXED_NATIONAL_HOLIDAYS:
            continue
        added += 1
    return cur


def count_business_days_left(today: datetime.date, end_date: datetime.date) -> int:
    if end_date < today:
        return -1
    cur = today
    left = 0
    while cur < end_date:
        cur += datetime.timedelta(days=1)
        if cur.weekday() >= 5 or cur.strftime("%m-%d") in FIXED_NATIONAL_HOLIDAYS:
            continue
        left += 1
    return left


def detect_territory(title: str, dep_name: str, ambito: str) -> tuple[str, str, str]:
    """Devuelve (territorio_legible, ccaa, provincia)."""
    # 1. Buscar provincia entre paréntesis al final del título: ej. "Ayuntamiento de X (Málaga)"
    paren_matches = re.findall(r"\(([^()]{2,40})\)", title)
    for chunk in reversed(paren_matches):
        for rx, prov, ccaa in PROVINCE_REGEXES:
            if rx.search(chunk):
                return f"{prov} ({ccaa})", ccaa, prov

    # 2. Buscar provincia o ciudad en el título o departamento
    combined = f"{title} — {dep_name}"
    for rx, prov, ccaa in PROVINCE_REGEXES:
        if rx.search(combined):
            return f"{prov} ({ccaa})", ccaa, prov

    # 3. Buscar Comunidad Autónoma explícita
    for rx, ccaa in CCAA_KEYWORDS:
        if rx.search(combined):
            return ccaa, ccaa, "Varias / Autonómico"

    if ambito in ("Estatal", "AGE Laboral", "Justicia"):
        return "Nacional / Todo el Estado", "Nacional", "Nacional"

    return "Consultar bases en BOE", "Sin especificar", "Sin especificar"


def detect_area(title: str, dep_name: str) -> str:
    txt = f"{title} {dep_name}"
    if re.search(r"Inform[aá]tic|Sistemas\s+y\s+Tecnolog[ií]as|TIC\b|Ciberseguridad|Programador|Analista\s+de\s+Sistemas", txt, re.I):
        return "Informática y TIC"
    if re.search(r"Enfermer|M[eé]dic|Facultativo\s+Especialista|Sanidad|Salud|Celador|Fisioterap|Farmac|Veterinari|Psic[oó]log|TCAE|Cuidados\s+Auxiliares", txt, re.I):
        return "Sanidad y Salud"
    if re.search(r"Justicia|Auxilio\s+Judicial|Tramitaci[oó]n\s+Procesal|Gesti[oó]n\s+Procesal|Letrado\s+de\s+la\s+Administraci[oó]n|Fiscal|Juez|Jueza|Forense", txt, re.I):
        return "Justicia"
    if re.search(r"Polic[ií]a|Bombero|Extinci[oó]n\s+de\s+Incendios|Agente\s+de\s+Movilidad|Seguridad|Protecci[oó]n\s+Civil|Guardia", txt, re.I):
        return "Seguridad y Emergencias"
    if re.search(r"Ingenier|Arquitect|Obras\s+P[uú]blicas|Urbanismo|Top[oó]grafo|Delineante|Industrial|Caminos|Agr[oó]nom|Montes", txt, re.I):
        return "Ingeniería y Arquitectura"
    if re.search(r"Profesor|Maestro|Catedr[aá]tic|Docente|Educaci[oó]n|Biblioteca|Archivo|Museo|Universidad|Investigador|Cient[ií]fic", txt, re.I):
        return "Educación, Ciencia y Cultura"
    if re.search(r"Hacienda|Intervenci[oó]n|Auditor|Economista|Contabilidad|Tribut|Tesorer[ií]a|Inspecci[oó]n\s+de\s+Trabajo|Seguridad\s+Social", txt, re.I):
        return "Hacienda y Economía"
    if re.search(r"Subalterno|Ordenanza|Conserje|Operario|Pe[oó]n|Oficial\s+de\s+Mantenimiento|Conductor|Jardiner|Limpieza|Alba[ñn]il|Electricista|Fontaner|Cocina", txt, re.I):
        return "Oficios y Servicios"
    return "Administración General"


def infer_group(title: str, is_laboral: bool) -> str:
    m = re.search(r"\b(A1|A2|C1|C2|AP|M3|M2|M1|E2|E1)\b", title, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    if re.search(r"Cuerpo\s+Superior|Escala\s+Superior|Facultativo|T[eé]cnico\s+Superior|Licenciado|Grado\s+Universitario|M[eé]dico|Arquitecto\b|Ingeniero\b", title, re.I):
        return "M3" if is_laboral else "A1"
    if re.search(r"Gesti[oó]n|Ingeniero\s+T[eé]cnico|Diplomado|Enfermer|Arquitecto\s+T[eé]cnico|Trabajador\s+Social|Educador\s+Social", title, re.I):
        return "M2" if is_laboral else "A2"
    if re.search(r"Auxiliar\s+Administrativo|Auxiliar\s+de|Subalterno|Ordenanza|Conserje|Pe[oó]n|Operario|Celador|Cuidados\s+Auxiliares", title, re.I):
        if re.search(r"Subalterno|Ordenanza|Conserje|Pe[oó]n|Operario|Celador", title, re.I):
            return "E1" if is_laboral else "AP"
        return "E1" if is_laboral else "C2"
    if re.search(r"Administrativo|T[eé]cnico\s+Especialista|Oficial\s+de\s+Primera|Polic[ií]a\s+Local|Bombero", title, re.I):
        return "M1" if is_laboral else "C1"
    return "E2" if is_laboral else "C1"


def infer_plazas(title: str) -> tuple[int, str]:
    # 1. Cifra explícita: "125 plazas", "1.450 plazas", "1 plaza"
    m = re.search(r"(\d[\d.]*)\s+plazas?\b", title, re.IGNORECASE)
    if m:
        try:
            val = int(m.group(1).replace(".", ""))
            if 1 <= val <= 50000:
                return val, f"{val} plaza(s) convocadas en BOE"
        except ValueError:
            pass

    # 2. Número escrito en español: "una plaza", "tres plazas", "veinte plazas"
    m_word = re.search(
        r"\b(" + "|".join(SPANISH_NUMBERS.keys()) + r")\s+plazas?\b",
        title,
        re.IGNORECASE,
    )
    if m_word:
        val = SPANISH_NUMBERS.get(m_word.group(1).lower(), 1)
        return val, f"{val} plaza(s) convocadas en BOE"

    if re.search(r"\bvarias\s+plazas\b|\bdiversas\s+plazas\b", title, re.IGNORECASE):
        return 2, "Varias plazas (consultar desglose en bases BOE)"

    return 1, "Consultar número exacto de plazas en bases BOE"


def build_entry(
    ident: str,
    title: str,
    dep_name: str,
    target_date: datetime.date,
    today: datetime.date,
    url_html: str = "",
) -> dict | None:
    if not ident or not title:
        return None
    if EXCLUDE_PATTERN.search(title):
        return None

    iso_date = target_date.strftime("%Y-%m-%d")
    es_date = target_date.strftime("%d/%m/%Y")
    end_date_obj = add_business_days(target_date, 20)
    fecha_fin = end_date_obj.strftime("%Y-%m-%d")
    dias_habiles_restantes = count_business_days_left(today, end_date_obj)
    dias_desde_pub = (today - target_date).days

    full_text = f"{dep_name} {title}"
    is_laboral = bool(
        re.search(
            r"personal\s+laboral|convenio\s+[uú]nico|convenio\s+colectivo|contrato\s+laboral|indefinid[oa]",
            full_text,
            re.IGNORECASE,
        )
    )
    is_local = bool(
        re.search(
            r"Administraci[oó]n\s+Local|Ayuntamiento|Diputaci[oó]n|Cabildo|Consell|Mancomunidad|Comarca",
            full_text,
            re.IGNORECASE,
        )
    )
    is_autonomica = bool(
        re.search(
            r"Comunidad\s+Aut[oó]noma|Comunidad\s+de\s+Madrid|Comunidad\s+Foral|Xunta|Junta\s+de|Generalitat|Gobierno\s+de\s+(?!Espa[ñn]a)|Principado\s+de\s+Asturias|Regi[oó]n\s+de\s+Murcia",
            full_text,
            re.IGNORECASE,
        )
    )
    is_universidad = bool(re.search(r"\bUniversidad\b", full_text, re.IGNORECASE))
    is_justicia = bool(
        re.search(
            r"Justicia|Auxilio\s+Judicial|Tramitaci[oó]n\s+Procesal|Gesti[oó]n\s+Procesal|Letrados\s+de\s+la\s+Administraci[oó]n",
            full_text,
            re.IGNORECASE,
        )
    )

    if is_laboral:
        ambito = "Laboral CCAA/Local" if (is_local or is_autonomica or is_universidad) else "AGE Laboral"
    elif is_local:
        ambito = "Local"
    elif is_autonomica or is_universidad:
        ambito = "Autonómica"
    elif is_justicia and not re.search(r"Penitenciarias", full_text, re.IGNORECASE):
        ambito = "Justicia"
    else:
        ambito = "Estatal"

    territorio, ccaa, provincia = detect_territory(title, dep_name, ambito)
    area = detect_area(title, dep_name)
    grupo = infer_group(title, is_laboral)
    plazas, desglose = infer_plazas(title)

    is_promo_interna = bool(re.search(r"promoci[oó]n\s+interna", title, re.IGNORECASE))
    is_libre = bool(re.search(r"turno\s+libre|acceso\s+libre|ingreso\s+libre", title, re.IGNORECASE)) or not is_promo_interna

    sistema = (
        "Concurso-oposición"
        if re.search(r"concurso[-\s]?oposici[oó]n", title, re.IGNORECASE)
        else ("Concurso" if re.search(r"\bconcurso\b", title, re.IGNORECASE) else "Oposición libre")
    )

    boe_url = url_html or f"https://www.boe.es/diario_boe/txt.php?id={ident}"
    if boe_url.startswith("/"):
        boe_url = f"https://www.boe.es{boe_url}"

    apply_url = (
        "https://ips.redsara.es/IPSC/secure/buscarConvocatorias?form=L"
        if (not is_local and not is_autonomica and not is_universidad)
        else boe_url
    )

    return {
        "id": ident.lower(),
        "regimen": "LABORAL" if is
