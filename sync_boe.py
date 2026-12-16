#!/usr/bin/env python3
import datetime
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

DAYS_BACK = 30
OUTPUT_PATH = os.path.join("data", "convocatorias.json")
HOLIDAYS = {"01-01", "01-06", "05-01", "08-15", "10-12", "11-01", "12-06", "12-08", "12-25"}

EXCLUDE_RX = re.compile(
    r"lista\s+(?:provisional\s+|definitiva\s+)?de\s+(?:personas\s+)?admitid|"
    r"relaci[oó]n\s+(?:provisional\s+|definitiva\s+)?de\s+(?:personas\s+)?admitid|"
    r"relaci[oó]n\s+de\s+(?:personas\s+)?aprobad|tribunal\s+calificador|"
    r"nombramiento\s+de\s+funcionari|adjudicaci[oó]n\s+de\s+puestos|"
    r"emplazamiento|recurso\s+contencioso|fecha\s+(?:y\s+lugar\s+)?del\s+(?:primer\s+)?ejercicio",
    re.I,
)

CCAA_MAP = [
    ("Andalucía", "Andalucía", r"Andaluc[ií]a|Junta\s+de\s+Andaluc[ií]a|Sevilla|M[aá]laga|C[aá]diz|C[oó]rdoba|Granada|Almer[ií]a|Huelva|Ja[eé]n"),
    ("Aragón", "Aragón", r"Arag[oó]n|Zaragoza|Huesca|Teruel"),
    ("Asturias", "Principado de Asturias", r"Asturias|Oviedo|Gij[oó]n"),
    ("Illes Balears", "Illes Balears", r"Balears|Baleares|Palma|Mallorca|Menorca|Ibiza"),
    ("Canarias", "Canarias", r"Canarias|Las\s+Palmas|Tenerife|Santa\s+Cruz\s+de\s+Tenerife"),
    ("Cantabria", "Cantabria", r"Cantabria|Santander"),
    ("Castilla-La Mancha", "Castilla-La Mancha", r"Castilla[-\s]+La\s+Mancha|Albacete|Ciudad\s+Real|Cuenca|Guadalajara|Toledo"),
    ("Castilla y León", "Castilla y León", r"Castilla\s+y\s+Le[oó]n|[ÁA]vila|Burgos|Le[oó]n|Palencia|Salamanca|Segovia|Soria|Valladolid|Zamora"),
    ("Cataluña", "Cataluña", r"Catalu[ñn]a|Catalunya|Barcelona|Girona|Gerona|Lleida|L[eé]rida|Tarragona"),
    ("Comunitat Valenciana", "Comunitat Valenciana", r"Valenciana|Valencia|Val[eè]ncia|Alicante|Alacant|Castell[oó]n|Castell[oó]"),
    ("Extremadura", "Extremadura", r"Extremadura|Badajoz|C[aá]ceres|M[eé]rida"),
    ("Galicia", "Galicia", r"Galicia|Xunta|Coru[ñn]a|Lugo|Ourense|Orense|Pontevedra|Vigo"),
    ("Comunidad de Madrid", "Comunidad de Madrid", r"Comunidad\s+de\s+Madrid|\bMadrid\b|M[oó]stoles|Alcal[aá]\s+de\s+Henares|Fuenlabrada|Getafe|Legan[eé]s"),
    ("Región de Murcia", "Región de Murcia", r"Murcia|Cartagena|Lorca"),
    ("Navarra", "Comunidad Foral de Navarra", r"Navarra|Pamplona"),
    ("País Vasco", "País Vasco", r"Pa[ií]s\s+Vasco|Euskadi|[ÁA]lava|Araba|Bizkaia|Vizcaya|Gipuzkoa|Guip[uú]zcoa|Bilbao|Donostia|Vitoria"),
    ("La Rioja", "La Rioja", r"La\s+Rioja|Logro[ñn]o"),
    ("Ceuta", "Ceuta", r"\bCeuta\b"),
    ("Melilla", "Melilla", r"\bMelilla\b"),
]

WORDS_NUM = {
    "una": 1, "un": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
    "quince": 15, "veinte": 20, "treinta": 30, "cincuenta": 50, "cien": 100,
}

GROUP_TO_TITULACION = {
    "A1": ("Grado / Licenciatura", "Grado universitario, Licenciatura, Ingeniería o Arquitectura"),
    "M3": ("Grado / Licenciatura", "Grado universitario, Licenciatura o Máster (Grupo M3)"),
    "A2": ("Grado / Diplomatura", "Grado universitario, Diplomatura, Ing. Técnica o Arq. Técnica"),
    "M2": ("Grado / Diplomatura", "Grado universitario, Diplomatura o Técnico Superior (Grupo M2)"),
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


def detect_geo(title: str, dep_name: str, ambito: str) -> tuple[str, str]:
    txt = f"{title} {dep_name}"
    for prov_or_zone, ccaa, rx in CCAA_MAP:
        if re.search(rx, txt, re.I):
            return f"{prov_or_zone} ({ccaa})", ccaa
    if ambito in ("Estatal", "AGE Laboral", "Justicia"):
        return "Nacional / Todo el Estado", "Nacional"
    return "Consultar bases en BOE", "Sin especificar"


def detect_area(title: str, dep_name: str) -> str:
    txt = f"{title} {dep_name}"
    rules = [
        ("Informática y TIC", r"Inform[aá]tic|Sistemas\s+y\s+Tecnolog[ií]as|TIC\b|Ciberseguridad"),
        ("Sanidad y Salud", r"Enfermer|M[eé]dic|Sanidad|Salud|Celador|Fisioterap|Farmac|Veterinari|Psic[oó]log|TCAE"),
        ("Justicia", r"Justicia|Auxilio\s+Judicial|Tramitaci[oó]n\s+Procesal|Gesti[oó]n\s+Procesal|Letrados"),
        ("Seguridad y Emergencias", r"Polic[ií]a|Bombero|Extinci[oó]n|Movilidad|Seguridad|Guardia"),
        ("Ingeniería y Arquitectura", r"Ingenier|Arquitect|Obras\s+P[uú]blicas|Urbanismo|Top[oó]grafo|Delineante"),
        ("Educación, Ciencia y Cultura", r"Profesor|Maestro|Docente|Educaci[oó]n|Biblioteca|Archivo|Museo|Universidad|Investigador"),
        ("Hacienda y Economía", r"Hacienda|Intervenci[oó]n|Auditor|Economista|Contabilidad|Tribut|Tesorer[ií]a"),
        ("Oficios y Servicios", r"Subalterno|Ordenanza|Conserje|Operario|Pe[oó]n|Mantenimiento|Conductor|Jardiner|Limpieza"),
    ]
    for label, rx in rules:
        if re.search(rx, txt, re.I):
            return label
    return "Administración General"


def infer_group(title: str, is_laboral: bool) -> str:
    m = re.search(r"\b(A1|A2|C1|C2|AP|M3|M2|M1|E2|E1)\b", title, re.I)
    if m:
        return m.group(1).upper()
    if re.search(r"Superior|Facultativo|M[eé]dico|Arquitecto\b|Ingeniero\b", title, re.I):
        return "M3" if is_laboral else "A1"
    if re.search(r"Gesti[oó]n|Diplomado|Enfermer|Trabajador\s+Social", title, re.I):
        return "M2" if is_laboral else "A2"
    if re.search(r"Subalterno|Ordenanza|Conserje|Pe[oó]n|Operario|Celador", title, re.I):
        return "E1" if is_laboral else "AP"
    if re.search(r"Auxiliar", title, re.I):
        return "E2" if is_laboral else "C2"
    return "M1" if is_laboral else "C1"


def infer_titulacion(title: str, grupo: str) -> tuple[str, str]:
    if re.search(r"Doctorado|Licenciad|Grado\s+Universitario|M[eé]dic|Facultativo|Cuerpo\s+Superior", title, re.I):
        return "Grado / Licenciatura", "Grado universitario, Licenciatura o equivalente (según bases)"
    if re.search(r"Diplomad|Ingeniero\s+T[eé]cnico|Arquitecto\s+T[eé]cnico|Enfermer|Trabajador\s+Social", title, re.I):
        return "Grado / Diplomatura", "Grado universitario, Diplomatura o Ing./Arq. Técnica"
    if re.search(r"Bachiller|T[eé]cnico\s+Superior|T[eé]cnico\s+Especialista|Formaci[oó]n\s+Profesional\s+de\s+Grado", title, re.I):
        return "Bachillerato / Técnico FP", "Bachillerato, Técnico FP o equivalente"
    if re.search(r"Educaci[oó]n\s+Secundaria|Graduado\s+en\s+ESO|Auxiliar\s+Administrativo", title, re.I):
        return "ESO / FP Básico", "Graduado en ESO, FP Básico o equivalente"
    if re.search(r"sin\s+titulaci[oó]n|certificado\s+de\s+escolaridad|agrupaciones\s+profesionales", title, re.I):
        return "Sin titulación / Escolaridad", "Sin requisito de titulación académica"
    return GROUP_TO_TITULACION.get(grupo, ("Consultar bases oficiales", "Consultar requisitos de titulación en BOE"))


def infer_plazas(title: str) -> tuple[int, str]:
    m = re.search(r"(\d[\d.]*)\s+plazas?\b", title, re.I)
    if m:
        try:
            val = int(m.group(1).replace(".", ""))
            if 1 <= val <= 50000:
                return val, f"{val} plaza(s) en sumario BOE"
        except ValueError:
            pass
    mw = re.search(r"\b(" + "|".join(WORDS_NUM.keys()) + r")\s+plazas?\b", title, re.I)
    if mw:
        val = WORDS_NUM[mw.group(1).lower()]
        return val, f"{val} plaza(s) en sumario BOE"
    return 1, "Consultar desglose en bases BOE"


def build_entry(ident: str, title: str, dep_name: str, pub_date: datetime.date, today: datetime.date, url_html: str) -> dict | None:
    if not ident or not title or EXCLUDE_RX.search(title):
        return None

    end_date = add_business_days(pub_date, 20)
    dias_rest = business_days_left(today, end_date)
    dias_pub = (today - pub_date).days
    full = f"{dep_name} {title}"

    is_laboral = bool(re.search(r"personal\s+laboral|convenio\s+[uú]nico|convenio\s+colectivo|contrato\s+laboral", full, re.I))
    is_local = bool(re.search(r"Administraci[oó]n\s+Local|Ayuntamiento|Diputaci[oó]n|Cabildo|Consell", full, re.I))
    is_auto = bool(re.search(r"Comunidad|Xunta|Junta\s+de|Generalitat|Gobierno\s+de\s+(?!Espa[ñn]a)|Principado|Regi[oó]n\s+de\s+Murcia|\bUniversidad\b", full, re.I))
    is_justicia = bool(re.search(r"Justicia|Auxilio\s+Judicial|Tramitaci[oó]n\s+Procesal|Gesti[oó]n\s+Procesal", full, re.I))

    if is_laboral:
        ambito = "Laboral CCAA/Local" if (is_local or is_auto) else "AGE Laboral"
    elif is_local:
        ambito = "Local"
    elif is_auto:
        ambito = "Autonómica"
    elif is_justicia and not re.search(r"Penitenciarias", full, re.I):
        ambito = "Justicia"
    else:
        ambito = "Estatal"

    territorio, ccaa = detect_geo(title, dep_name, ambito)
    area = detect_area(title, dep_name)
    grupo = infer_group(title, is_laboral)
    nivel_titulacion, titulacion_desc = infer_titulacion(title, grupo)
    plazas, desglose = infer_plazas(title)

    is_promo = bool(re.search(r"promoci[oó]n\s+interna", title, re.I))
    sistema = "Concurso-oposición" if re.search(r"concurso[-\s]?oposici[oó]n", title, re.I) else ("Concurso" if re.search(r"\bconcurso\b", title, re.I) else "Oposición libre")

    boe_url = url_html or f"https://www.boe.es/diario_boe/txt.php?id={ident}"
    if boe_url.startswith("/"):
        boe_url = f"https://www.boe.es{boe_url}"
    apply_url = "https://ips.redsara.es/IPSC/secure/buscarConvocatorias?form=L" if ambito in ("Estatal", "AGE Laboral", "Justicia") else boe_url

    return {
        "id": ident.lower(),
        "regimen": "LABORAL" if is_laboral else "FUNCIONARIO",
        "tipoVinculo": "Personal laboral fijo" if is_laboral else "Funcionario de carrera",
        "titulo": title[:220],
        "organismo": dep_name,
        "ambito": ambito,
        "territorio": territorio,
        "ccaa": ccaa,
        "area": area,
        "grupo": grupo,
        "nivelTitulacion": nivel_titulacion,
        "titulacion": titulacion_desc,
        "plazas": plazas,
        "plazasLibres": 0 if (is_promo and not re.search(r"libre", title, re.I)) else plazas,
        "plazasInternas": plazas if is_promo else 0,
        "plazasReservadas": 0,
        "desglosePlazas": desglose,
        "sistema": sistema,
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


def fetch_day(pub_date: datetime.date, today: datetime.date) -> list:
    url = f"https://www.boe.es/datosabiertos/api/boe/sumario/{pub_date.strftime('%Y%m%d')}"
    req = urllib.request.Request(url, headers={"Accept": "application/xml, application/json", "User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace").strip()
    except Exception as exc:
        print(f"[{pub_date}] Error: {exc}")
        return []

    out = []
    if raw.startswith("<"):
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
                    url_html = (it.findtext("url_html") or it.findtext("urlHtm") or "").strip()
                    item = build_entry(ident, title, dep_name, pub_date, today, url_html)
                    if item:
                        out.append(item)
    return out


def main():
    today = datetime.date.today()
    seen = set()
    items = []
    for offset in range(DAYS_BACK):
        d = today - datetime.timedelta(days=offset)
        if d.weekday() == 6:
            continue
        for item in fetch_day(d, today):
            if item["id"] not in seen:
                seen.add(item["id"])
                items.append(item)

    items.sort(key=lambda x: (x["diasRestantes"] < 0, x["fechaFin"]))
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(
            {
                "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "windowDays": DAYS_BACK,
                "count": len(items),
                "convocatorias": items,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    print(f"[OK] Guardadas {len(items)} convocatorias en {OUTPUT_PATH}")


if __name__ == "__main__":
    main()

