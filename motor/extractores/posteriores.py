"""Actos posteriores a una convocatoria en el BOE: qué son y, si la anuncian, la fecha del examen.

Las listas de admitidos (sobre todo las provisionales del Estado) suelen anunciar «fecha, hora y
lugar de celebración del primer ejercicio». Se toma la fecha con la frase literal que la dice.
Las frases que recuerdan algo ya publicado («se anunció la fecha...», «convocado por Resolución
de 4 de diciembre») no cuentan.
"""
from __future__ import annotations

import datetime
import re

from ..citas import MESES, Campo, validar
from . import estado

VERSION = "regla:posteriores@1"

TIPOS = (
    (re.compile(r"relaci[oó]n\s+de\s+plazas\s+correspondientes|plazas\s+que\s+se\s+ofrecen|oferta\s+de\s+(?:plazas|destinos)", re.I), "destinos"),
    (re.compile(r"\badmitid[oa]s\b", re.I), "admitidos"),
    (re.compile(r"\bfecha,?\s+hora\s+y\s+lugar|\blugar,?\s+fecha\s+y\s+hora|celebraci[oó]n\s+del\s+(?:primer\s+)?ejercicio", re.I), "fecha_examen"),
    (re.compile(r"\baprobad[oa]s\b|\bsuperad[oa]\b|\bhan\s+superado\b|nombra(?:n|miento)?\s+funcionari", re.I), "aprobados"),
    (re.compile(r"\bcorrig|correcci[oó]n\s+de\s+errores|\bmodifica\b", re.I), "correccion"),
)

FECHA_RX = re.compile(r"\b(\d{1,2})\s+de\s+(" + "|".join(MESES) + r")(?:\s+de\s+(\d{4}))?", re.I)
EXAMEN_RX = re.compile(r"\b(?:ejercicio|prueba|examen|audici[oó]n|fase\s+de\s+oposici[oó]n)", re.I)
CELEBRA_RX = re.compile(r"\bcelebrar[aá]n?\b|\bcelebraci[oó]n\b|\brealizaci[oó]n\b|tendr[aá]n?\s+lugar|dar[aá]n?\s+comienzo|"
                        r"\bcomenzar[aá]n?\b|\bconvoca[rn]?\b|\bse\s+cita\b|\bcitad[oa]s\b|^fecha\s*:", re.I)
# Frases que recuerdan actos ya publicados o hablan de otros trámites.
PASADO_RX = re.compile(r"\bse\s+anunci[oó]\b|\bse\s+aprob[oó]\b|\banunciaba\b|convocad[oa]s?\s+por|\bBOE\s+(?:de|n[uú]m)|"
                       r"Bolet[ií]n\s+Oficial|\bplazo\b|subsana|solicitud|reclamaci|nacimiento|publicaci[oó]n\s+de\s+la\s+convocatoria|"
                       r"\bdemandante\b|\bno\s+podr[aá]n?\s+tener\s+lugar\s+antes", re.I)
ORDINAL_RX = re.compile(r"\b(primer|primera|[uú]nico|[uú]nica|segund[oa]|tercer[oa]?|cuart[oa])\b", re.I)
ANEXO_RX = re.compile(r"^anexo\s+([IVXL]+|\d+)\b", re.I)
ANEXO_FECHA_RX = re.compile(r"\b(fecha|celebraci[oó]n|calendario)", re.I)
ANEXO_CITADO_RX = re.compile(r"\banexo\s+([IVXL]+|\d+)\b", re.I)


def tipo(titulo: str) -> str:
    for rx, t in TIPOS:
        if rx.search(titulo):
            return t
    return "otro"


def fechas(frase: str, publicado: datetime.date) -> list[datetime.date]:
    """Fechas de la frase posteriores a la publicación. Sin año: el de la publicación o el siguiente."""
    out = []
    for m in FECHA_RX.finditer(frase):
        mes = MESES.index(m.group(2).lower()) + 1
        anio = int(m.group(3)) if m.group(3) else publicado.year
        try:
            f = datetime.date(anio, mes, int(m.group(1)))
        except ValueError:
            continue
        if not m.group(3) and f <= publicado:
            f = f.replace(year=anio + 1)
        if publicado < f <= publicado + datetime.timedelta(days=730):
            out.append(f)
    return out


def frases_de_examen(parrafos: list[str]) -> list[str]:
    """Frases que convocan a un ejercicio en una fecha. Dentro de un anexo de fechas (por su título
    o porque el texto remite a él para la fecha del ejercicio), también las líneas «Fecha: ...»."""
    citados = set()
    for p in parrafos:
        if EXAMEN_RX.search(p) and CELEBRA_RX.search(p):
            citados |= {a.upper() for a in ANEXO_CITADO_RX.findall(p)}
    out, en_anexo_fechas, titulo_pendiente = [], False, False
    for p in parrafos:
        m = ANEXO_RX.match(p)
        if m:
            en_anexo_fechas = m.group(1).upper() in citados or bool(ANEXO_FECHA_RX.search(p))
            titulo_pendiente = not p[m.end():].strip()
            continue
        if titulo_pendiente:
            en_anexo_fechas = en_anexo_fechas or bool(ANEXO_FECHA_RX.search(p))
            titulo_pendiente = False
        for f in estado.frases(p):
            if PASADO_RX.search(f) or not FECHA_RX.search(f):
                continue
            if EXAMEN_RX.search(f) and CELEBRA_RX.search(f):
                out.append(f.strip())
            elif en_anexo_fechas and (re.search(r"\bfecha\s*:", f, re.I) or EXAMEN_RX.search(f)):
                # «Fecha: 23 de marzo de 2027.» o, por cuerpo, «– Ejercicio único del Cuerpo X: 23 de mayo de 2026.»
                out.append(f.strip())
    return out


def fechas_examen(doc: dict, publicado: datetime.date, version: str = VERSION) -> list[Campo]:
    """Todas las fechas de primer examen (o ejercicio único) que anuncia el documento, con su frase y
    validadas. En una resolución de varios cuerpos, cada cita dice a qué cuerpo se refiere."""
    vistas: dict[tuple[datetime.date, str], None] = {}
    for f in frases_de_examen(doc["parrafos"]):
        ords = {o.lower().rstrip("a") if o.lower().startswith("primer") else o.lower() for o in ORDINAL_RX.findall(f)}
        if ords and not ords & {"primer", "primero", "único", "unico", "única", "unica"}:
            continue  # solo habla del segundo o tercer ejercicio
        for d in fechas(f, publicado):
            vistas.setdefault((d, f), None)
    out = []
    for d, frase in sorted(vistas):
        c = validar(Campo("fecha_examen", d.isoformat(), "verificado", frase, version), doc["texto"])
        if c.confianza == "verificado":
            out.append(c)
    return out


def fecha_examen(doc: dict, publicado: datetime.date, version: str = VERSION) -> Campo:
    """Fecha del primer examen (o del ejercicio único) que anuncia el documento: la primera."""
    todas = fechas_examen(doc, publicado, version)
    if not todas:
        return Campo.vacio("fecha_examen", "el documento no anuncia fecha de examen", version)
    c = todas[0]
    if len({c.valor for c in todas}) > 1:
        c.notas.append("primera de varias fechas (según categoría, cuerpo, puesto o sede)")
    return c
