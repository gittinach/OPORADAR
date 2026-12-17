"""Extractor por reglas para disposiciones del BOE (sección II.B).

Saca, con su cita literal: las plazas de turno libre y de reserva por discapacidad de cada
puesto, el plazo de inscripción y la fecha límite. Todo pasa por motor.citas.validar.

Reutiliza la lectura del XML y la clasificación de sync_boe.py (fase 1 del proyecto anterior);
se trasladarán aquí cuando el registro sustituya al recolector actual.
"""
from __future__ import annotations

import datetime
import os
import re
import sys
from dataclasses import dataclass, field

from ..calendario import fin_de_plazo
from ..citas import Campo, fechas_en_cita, validar
from ..textos import PALABRAS_NUMERO, normalizar, numero_desde_texto

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import sync_boe  # noqa: E402

VERSION = "regla:boe@1"

NUM = rf"(?:\d{{1,3}}(?:\.\d{{3}})+|\d+|(?:(?:{PALABRAS_NUMERO}|mil)\s*(?:y\s+)?)+)"

# «Diez plazas de Técnico/a de Administración General, pertenecientes a la escala..., por el
#  sistema de concurso-oposición, en turno libre.»  /  «Una plaza de X de la plantilla de personal
#  laboral fijo, por el sistema de oposición, en turno reservado a personas con discapacidad.»
PARRAFO_RX = re.compile(
    rf"^(?P<num>{NUM})\s+plazas?\s+de\s+(?P<denom>.+?)"
    r"(?:,\s+pertenecientes?\s+a\s+.+?|\s+de\s+la\s+plantilla\s+de\s+(?P<laboral>personal\s+laboral[^,]*))?"
    r",\s+por\s+el\s+sistema\s+de\s+[^,]+,\s+en\s+(?:el\s+)?turno\s+(?P<turno>.+?)\.?$",
    re.I,
)

PLAZO_BOE_RX = re.compile(
    rf"plazo\s+de\s+presentaci[oó]n\s+de\s+(?:solicitudes|instancias)\s+ser[aá]\s+de\s+(?P<num>{NUM})\s+d[ií]as\s+"
    r"(?P<tipo>h[aá]biles|naturales)\s+a\s+contar\s+desde\s+el\s+(?:d[ií]a\s+)?siguiente\s+al?\s+(?:de\s+)?la\s+"
    r"(?P<ultima>[uú]ltima\s+)?publicaci[oó]n\s+(?P<resto>[^.]*)",
    re.I,
)
PLAZO_FECHAS_RX = re.compile(
    r"plazo\s+(?:para\s+la\s+presentaci[oó]n\s+de\s+solicitudes[^.]*?|de\s+presentaci[oó]n[^.]*?)"
    r"\s+es\s+del\s+\d{1,2}\s+de\s+\w+(?:\s+de\s+\d{4})?\s+al\s+\d{1,2}\s+de\s+\w+\s+de\s+\d{4}[^.]*",
    re.I,
)
ACCESO_LIBRE_RX = re.compile(rf"acceso\s+libre\s+de\s+(?P<num>{NUM})\s+plazas?", re.I)

# Títulos que sync_boe deja pasar y no son convocatorias abiertas a cualquiera (muestra de 100, dic 2026).
NO_ABIERTA_TITULO = (
    (re.compile(r"\baprueba(?:n)?\s+(?:el|los)\s+temarios?\b", re.I), "aprobación de temario"),
    (re.compile(r"acceso\s+a\s+(?:los\s+)?cuerpos?\s+de\s+catedr[aá]tic", re.I),
     "acceso a catedráticos, reservado a funcionarios docentes"),
    (re.compile(r"acceso\s+al?\s+(?:los\s+)?cuerpos?\s+de\s+inspector(?:es|as)?\s+de\s+educaci[oó]n", re.I),
     "acceso a la inspección educativa, reservado a funcionarios docentes"),
    (re.compile(r"provisi[oó]n\s+de\s+(?:la\s+)?plazas?\s+de\s+magistrad", re.I),
     "plaza judicial de nombramiento discrecional"),
)
PROMOCION_INTERNA_RX = re.compile(r"\bpor\s+(?:el\s+sistema\s+de\s+|el\s+turno\s+de\s+)?promoci[oó]n\s+interna\b", re.I)
LIBRE_EN_TITULO_RX = re.compile(r"acceso\s+libre|turno\s+libre|oposici[oó]n\s+libre", re.I)


def descartar_por_titulo(titulo: str) -> str | None:
    """Motivo para no tratar como abierta una convocatoria que sync_boe acepta, o None."""
    for rx, motivo in NO_ABIERTA_TITULO:
        if rx.search(titulo):
            return motivo
    if PROMOCION_INTERNA_RX.search(titulo) and not LIBRE_EN_TITULO_RX.search(titulo):
        return "solo promoción interna"
    return None


def turno(texto: str) -> str:
    t = normalizar(texto)
    if "discapacidad" in t:
        return "discapacidad"
    if "promoci" in t:
        return "promocion_interna"
    if "movilidad" in t:
        return "movilidad"
    if "libre" in t:
        return "libre"
    return "otro"


@dataclass
class Puesto:
    denominacion: str
    regimen: str
    libre: Campo
    discapacidad: Campo


@dataclass
class Resultado:
    referencia: str
    fecha_pub: datetime.date
    texto: str
    abierta: bool
    motivo: str
    puestos: list[Puesto] = field(default_factory=list)
    plazas_libre: Campo | None = None
    plazo: Campo | None = None
    fecha_limite: Campo | None = None
    revision: list[str] = field(default_factory=list)


def leer(raw_xml: str) -> dict:
    doc = sync_boe.parse_detail_xml(raw_xml)
    # Texto completo sobre el que se comprueban las citas: título, notas del análisis y cuerpo.
    doc["texto"] = "\n".join([doc["titulo"], *doc["notas"], *doc["parrafos"]])
    return doc


def puestos_de_parrafos(parrafos: list[str]) -> tuple[dict[str, dict], set[str]]:
    """Agrupa por denominación las plazas de acceso libre y de discapacidad. Devuelve también
    los turnos vistos, para detectar convocatorias solo de promoción interna."""
    por_denom: dict[str, dict] = {}
    turnos: set[str] = set()
    for p in parrafos:
        m = PARRAFO_RX.match(p)
        if not m:
            continue
        n = numero_desde_texto(m.group("num").strip())
        t = turno(m.group("turno"))
        turnos.add(t)
        if not n or t not in ("libre", "discapacidad"):
            continue
        denom = m.group("denom").strip(" ,")
        d = por_denom.setdefault(denom, {"regimen": "Laboral" if m.group("laboral") else "Funcionario",
                                         "libre": 0, "discapacidad": 0, "citas": {}})
        d[t] += n
        d["citas"].setdefault(t, p)
    return por_denom, turnos


def libre_en_notas(notas: list[str]) -> int | None:
    """Suma las plazas que las notas del BOE atribuyen al turno libre. None si no se puede saber."""
    total, visto = 0, False
    for nota in notas:
        if re.match(r"^(?:Rectificaci[oó]n\s+de\s+las\s+)?Bases\b", nota, re.I):
            continue
        actual = ""
        for frase in re.split(r"\.\s+|\.$", nota):
            for trozo in re.split(r"(?=Turno\s|Promoci[oó]n\s+interna|Acceso\s+libre)", frase, flags=re.I):
                if re.match(r"(?:Turno\s+libre|Acceso\s+libre)", trozo, re.I):
                    actual = "libre"
                elif re.match(r"(?:Turno|Promoci[oó]n)", trozo, re.I):
                    actual = "otro"
                if actual != "libre":
                    continue
                for m in re.finditer(rf"({NUM})\s+plazas?\b", trozo, re.I):
                    n = numero_desde_texto(m.group(1).strip())
                    if n:
                        total += n
                        visto = True
                if not re.search(r"plazas?\b", trozo, re.I) and re.search(r":\s*\S", trozo):
                    return None  # «Turno libre: Médico/a de empresa» sin número
    return total if visto else None


def extraer_plazas(doc: dict, res: Resultado) -> None:
    por_denom, turnos = puestos_de_parrafos(doc["parrafos"])
    if por_denom:
        for denom, d in por_denom.items():
            libre = Campo("plazas_libre", d["libre"], "verificado", d["citas"]["libre"], VERSION) \
                if d["libre"] else Campo("plazas_libre", 0, "calculado", "", VERSION, ["solo hay plazas de reserva"])
            disc = Campo("plazas_discapacidad", d["discapacidad"], "verificado", d["citas"]["discapacidad"], VERSION) \
                if d["discapacidad"] else Campo("plazas_discapacidad", 0, "calculado", "", VERSION, ["sin reserva en el texto"])
            res.puestos.append(Puesto(denom, d["regimen"], validar(libre, res.texto), validar(disc, res.texto)))
        suma_libre = sum(p.libre.valor or 0 for p in res.puestos)
        suma_disc = sum(p.discapacidad.valor or 0 for p in res.puestos)
        en_notas = libre_en_notas(doc["notas"])
        # Las notas del BOE a veces cuentan la reserva de discapacidad como turno libre.
        if en_notas is not None and en_notas not in (suma_libre, suma_libre + suma_disc):
            res.revision.append(f"plazas: los párrafos dan {suma_libre} libres y las notas {en_notas}")
            res.plazas_libre = Campo.vacio("plazas_libre", "conflicto entre párrafos y notas", VERSION)
            return
        if any(p.libre.confianza == "sin_dato" for p in res.puestos):
            res.plazas_libre = Campo.vacio("plazas_libre", "algún puesto sin dato", VERSION)
            return
        res.plazas_libre = Campo("plazas_libre", suma_libre, "calculado", "", VERSION, ["suma de los puestos"])
        return
    if turnos and turnos <= {"promocion_interna", "movilidad", "otro"}:
        res.abierta, res.motivo = False, "solo promoción interna o movilidad"
        return
    m = ACCESO_LIBRE_RX.search(" ".join(doc["parrafos"]))
    if m:
        n = numero_desde_texto(m.group("num").strip())
        res.plazas_libre = validar(Campo("plazas_libre", n, "verificado", m.group(0), VERSION), res.texto)
        return
    res.plazas_libre = Campo.vacio("plazas_libre", "sin plantilla reconocible", VERSION)
    res.revision.append("plazas: texto sin plantilla, necesita lectura de las bases")


def extraer_plazo(doc: dict, res: Resultado) -> None:
    cuerpo = " ".join(doc["parrafos"])
    m = PLAZO_FECHAS_RX.search(cuerpo)
    if m:
        fechas = sorted(fechas_en_cita(m.group(0)))
        if fechas:
            res.fecha_limite = validar(Campo("fecha_limite", fechas[-1], "verificado", m.group(0), VERSION), res.texto)
            res.plazo = Campo("plazo", {"hasta": fechas[-1]}, "verificado", m.group(0), VERSION)
            return
    m = PLAZO_BOE_RX.search(cuerpo)
    if not m:
        res.plazo = Campo.vacio("plazo", "plazo no encontrado", VERSION)
        res.fecha_limite = Campo.vacio("fecha_limite", "plazo no encontrado", VERSION)
        return
    dias = numero_desde_texto(m.group("num").strip())
    tipo = "naturales" if m.group("tipo").lower().startswith("nat") else "hábiles"
    solo_boe = not m.group("ultima") and "Boletín Oficial del Estado" in m.group("resto")
    desde = "BOE" if solo_boe else "otra publicación"
    res.plazo = validar(Campo("plazo", {"dias": dias, "tipo": tipo, "desde": desde}, "verificado",
                              m.group(0), VERSION), res.texto)
    if solo_boe and dias:
        fin = fin_de_plazo(res.fecha_pub, dias, tipo)
        res.fecha_limite = Campo("fecha_limite", fin.isoformat(), "calculado", m.group(0), VERSION,
                                 ["calculada con festivos nacionales"])
    else:
        res.fecha_limite = Campo.vacio("fecha_limite", "depende de la fecha de otro boletín", VERSION)


def extraer(raw_xml: str) -> Resultado:
    doc = leer(raw_xml)
    pub = datetime.datetime.strptime(doc["fecha_publicacion"], "%Y%m%d").date()
    abierta, motivo = sync_boe.classify(doc, doc["titulo"])
    if abierta:
        descarte = descartar_por_titulo(doc["titulo"])
        if descarte:
            abierta, motivo = False, descarte
    res = Resultado(doc["id"], pub, doc["texto"], abierta, motivo)
    if not abierta:
        return res
    extraer_plazas(doc, res)
    if res.abierta:
        extraer_plazo(doc, res)
    return res
