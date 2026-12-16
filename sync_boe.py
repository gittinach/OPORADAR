#!/usr/bin/env python3
"""
Recolector oficial multi-día (últimos 30 días naturales) de la API Abierta del BOE
(Sección II.B - Oposiciones y concursos: Personal Funcionario y Personal Laboral).
Genera data/convocatorias.json listo para ser consumido por OpoRadar.
"""

import datetime
import json
import os
import re
import urllib.request
import urllib.error

DAYS_BACK = 30
OUTPUT_PATH = os.path.join("data", "convocatorias.json")

# Festivos nacionales fijos (MM-DD) para el cálculo aproximado de 20 días hábiles
FIXED_NATIONAL_HOLIDAYS = {
    "01-01", "01-06", "05-01", "08-15", "10-12", "11-01", "12-06", "12-08", "12-25"
}

EXCLUDE_PATTERN = re.compile(
    r"lista\s+de\s+admitidos|relaci[oó]n\s+de\s+admitidos|relaci[oó]n\s+de\s+aprobados|"
    r"tribunal\s+calificador|composici[oó]n\s+del\s+tribunal|nombramiento|adjudicaci[oó]n\s+de\s+puestos|"
    r"correcci[oó]n\s+de\s+errores|emplazamiento|recurso\s+contencioso|fecha\s+del\s+primer\s+ejercicio",
    re.IGNORECASE,
)

INCLUDE_PATTERN = re.compile(
    r"convoca|proceso\s+selectivo|pruebas\s+selectivas|proveer|oposici[oó]n|concurso|laboral",
    re.IGNORECASE,
)


def add_business_days(pub_date: datetime.date, business_days: int = 20) -> datetime.date:
    """Calcula N días hábiles a partir del día siguiente a la publicación en el BOE."""
    cur = pub_date
    added = 0
    while added < business_days:
        cur += datetime.timedelta(days=1)
        if cur.weekday() >= 5:  # Sábado (5) o Domingo (6)
            continue
        if cur.strftime("%m-%d") in FIXED_NATIONAL_HOLIDAYS:
            continue
        added += 1
    return cur


def infer_group(title: str, is_laboral: bool) -> str:
    m = re.search(r"\b(A1|A2|C1|C2|AP|M3|M2|M1|E2|E1)\b", title, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    if re.search(r"Cuerpo\s+Superior|Escala\s+Superior|Facultativo|T[eé]cnico\s+Superior", title, re.IGNORECASE):
        return "M3" if is_laboral else "A1"
    if re.search(r"Gesti[oó]n|Ingeniero\s+T[eé]cnico|Diplomado|Enfermer|Arquitecto\s+T[eé]cnico", title, re.IGNORECASE):
        return "M2" if is_laboral else "A2"
    if re.search(r"Auxiliar|Subalterno|Ordenanza|Pe[oó]n|Operario", title, re.IGNORECASE):
        return "E1" if is_laboral else "C2"
    return "E2" if is_laboral else "C1"


def infer_plazas(title: str) -> int:
    m = re.search(r"(\d[\d.]*)\s+plazas?\b", title, re.IGNORECASE)
    if m:
        try:
            val = int(m.group(1).replace(".", ""))
            if 1 <= val <= 50000:
                return val
        except ValueError:
            pass
    return 1


def fetch_boe_day(target_date: datetime.date) -> list:
    ymd = target_date.strftime("%Y%m%d")
    iso_date = target_date.strftime("%Y-%m-%d")
    es_date = target_date.strftime("%d/%m/%Y")
    url = f"https://www.boe.es/datosabiertos/api/boe/sumario/{ymd}"

    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "OpoRadar-Collector/1.0 (+https://www.boe.es/datosabiertos/)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            if resp.status != 200:
                return []
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError):
        return []

    secciones = (
        payload.get("data", {})
        .get("sumario", {})
        .get("diario", [{}])[0]
        .get("seccion", [])
    )
    sec2b = next(
        (s for s in secciones if s.get("codigo") == "2B" or "Oposiciones" in str(s.get("nombre", ""))),
        None,
    )
    if not sec2b:
        return []

    departamentos = sec2b.get("departamento", [])
    if isinstance(departamentos, dict):
        departamentos = [departamentos]

    results = []
    fecha_fin = add_business_days(target_date, 20).strftime("%Y-%m-%d")

    for dep in departamentos:
        dep_name = dep.get("nombre", "Administración Pública")
        items = dep.get("item", [])
        if isinstance(items, dict):
            items = [items]

        for it in items:
            ident = str(it.get("identificador", "")).strip()
            title = str(it.get("titulo", "")).strip()
            if not ident or not title:
                continue
            if EXCLUDE_PATTERN.search(title):
                continue
            if not INCLUDE_PATTERN.search(title):
                continue

            full_text = f"{dep_name} {title}"
            is_laboral = bool(re.search(r"personal\s+laboral|convenio\s+[uú]nico|convenio\s+colectivo", full_text, re.IGNORECASE))
            is_local = bool(re.search(r"Administraci[oó]n\s+Local|Ayuntamiento|Diputaci[oó]n|Cabildo|Consell", full_text, re.IGNORECASE))
            is_autonomica = bool(re.search(r"Comunidad|Xunta|Junta|Generalitat|Gobierno\s+de", full_text, re.IGNORECASE))
            is_justicia = bool(re.search(r"Justicia|Auxilio\s+Judicial|Tramitaci[oó]n\s+Procesal|Gesti[oó]n\s+Procesal", full_text, re.IGNORECASE))

            if is_laboral:
                ambito = "Laboral CCAA/Local" if (is_local or is_autonomica) else "AGE Laboral"
            elif is_local:
                ambito = "Local"
            elif is_autonomica:
                ambito = "Autonómica"
            elif is_justicia and not re.search(r"Penitenciarias", full_text, re.IGNORECASE):
                ambito = "Justicia"
            else:
                ambito = "Estatal"

            grupo = infer_group(title, is_laboral)
            plazas = infer_plazas(title)
            sistema = (
                "Concurso-oposición"
                if re.search(r"concurso[-\s]?oposici[oó]n", title, re.IGNORECASE)
                else ("Concurso" if re.search(r"\bconcurso\b", title, re.IGNORECASE) else "Oposición libre")
            )

            boe_url = it.get("url_html") or f"https://www.boe.es/diario_boe/txt.php?id={ident}"
            is_age_or_ips = not is_local and not is_autonomica
            apply_url = "https://ips.redsara.es/IPSC/secure/buscarConvocatorias?form=L" if is_age_or_ips else boe_url

            results.append(
                {
                    "id": ident.lower(),
                    "regimen": "LABORAL" if is_laboral else "FUNCIONARIO",
                    "tipoVinculo": "Personal laboral fijo" if is_laboral else "Funcionario de carrera",
                    "titulo": title[:200],
                    "organismo": dep_name,
                    "ambito": ambito,
                    "territorio": "Ver bases en BOE",
                    "grupo": grupo,
                    "plazas": plazas,
                    "plazasLibres": plazas,
                    "plazasInternas": 0,
                    "plazasReservadas": 0,
                    "desglosePlazas": f"{plazas} plaza(s) detectada(s) en sumario BOE · Verificar distribución por turno en PDF oficial",
                    "sistema": sistema,
                    "estadoManual": None,
                    "fechaPublicacion": iso_date,
                    "fechaFin": fecha_fin,
                    "fechaExamenEstimada": "Según calendario del tribunal",
                    "tasa": "Consultar BOE",
                    "tasaDetalle": "Consultar importe exacto en la convocatoria oficial del BOE / IPS",
                    "salarioAnual": "Según escala/convenio",
                    "titulacion": "Consultar bases oficiales",
                    "numTemas": "Consultar programa BOE",
                    "boletin": f"{ident} ({es_date})",
                    "urlBoletin": boe_url,
                    "urlSolicitud": apply_url,
                    "temario": "Consultar anexo de programa en el BOE.",
                    "ejercicios": ["Ver bases específicas en el documento BOE enlazado."],
                    "requisitos": ["Ver requisitos específicos en el documento BOE enlazado."],
                }
            )
    return results


def main():
    today = datetime.date.today()
    seen_ids = set()
    collected = []

    for offset in range(DAYS_BACK):
        d = today - datetime.timedelta(days=offset)
        if d.weekday() == 6:  # El BOE no se publica los domingos
            continue
        day_items = fetch_boe_day(d)
        for item in day_items:
            if item["id"] not in seen_ids:
                seen_ids.add(item["id"])
                collected.append(item)

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    payload = {
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "windowDays": DAYS_BACK,
        "count": len(collected),
        "convocatorias": collected,
    }
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"[OK] Guardadas {len(collected)} convocatorias de los últimos {DAYS_BACK} días en {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
