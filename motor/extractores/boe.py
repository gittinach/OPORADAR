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

from ..calendario import fin_de_plazo, fin_de_plazo_meses
from ..citas import Campo, fechas_en_cita, validar
from ..textos import PALABRAS_NUMERO, normalizar, numero_desde_texto
from . import estado

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import sync_boe  # noqa: E402

# Al cambiar la versión, el workflow rehace el registro (45 días) y vuelve a leer las bases de los boletines.
# @4: temas y ejercicios del examen en las bases de ayuntamientos y CCAA (extractores/temario.py).
VERSION = "regla:boe@6"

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
# Plazo de solicitudes redactado de otras formas (Estado y universidades): se busca frase a frase.
SOLICITUD_RX = re.compile(r"presentaci[oó]n\s+de\s+(?:las?\s+)?(?:solicitud(?:es)?|instancias?)|solicitudes\s+se\s+"
                          r"presentar|plazo\s+de\s+solicitud", re.I)
OTRO_TRAMITE_RX = re.compile(r"subsan|alegaci|reclamaci|m[eé]ritos|aprobad|admitid|excluid|recurso|"
                             r"toma\s+de\s+posesi|nombrad|lista|relaci[oó]n\s+de", re.I)
DURACION_RX = re.compile(rf"(?:\(\d+\)\s*)?(?:(?P<dias>{NUM})\s+d[ií]as\s+(?P<tipo>h[aá]biles|naturales)|"
                         rf"(?P<meses>un|{NUM})\s+mes(?:es)?\b)", re.I)
DESDE_PUBLICACION_RX = re.compile(r"(?:siguiente|desde|a\s+partir)[^.]*?(?P<ultima>[uú]ltima\s+)?publicaci[oó]n"
                                  r"|publicad[ao]\s+la\s+convocatoria", re.I)
BOE_RX = re.compile(r"Bolet[ií]n\s+Oficial\s+del\s+Estado|\(BOE\)", re.I)
OTRO_BOLETIN_RX = re.compile(r"Bolet[ií]n\s+Oficial\s+(?!del\s+Estado)|Diari|Diario\s+Oficial|\bBO[A-Z]{1,4}\b(?<!BOE)|"
                             r"sede\s+electr|p[aá]gina\s+web|tabl[oó]n", re.I)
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
    # Datos propios del puesto que da el modelo común del Estado (grupo, titulación, tasa, temas, examen).
    extra: dict[str, Campo] = field(default_factory=dict)


@dataclass
class Resultado:
    referencia: str
    fecha_pub: datetime.date
    texto: str
    abierta: bool
    motivo: str
    puestos: list[Puesto] = field(default_factory=list)
    plazas_libre: Campo | None = None
    plazas_discapacidad: Campo | None = None
    # Total del resumen del BOE cuando no separa turnos (incluye la reserva de discapacidad).
    plazas_total: Campo | None = None
    plazo: Campo | None = None
    fecha_limite: Campo | None = None
    revision: list[str] = field(default_factory=list)
    # True si el documento convoca varios cuerpos, cada uno en su anexo: una ficha por cuerpo.
    por_cuerpo: bool = False
    # Lo que se lee del documento entero (tasas y titulaciones por subgrupo, temas, examen, inscripción).
    extras: dict = field(default_factory=dict)


# Anuncio local que rectifica las bases de una convocatoria anterior y reabre el plazo:
#  «En el "Boletín Oficial del Estado" número 262, de 22 de octubre de 2026 (BOE-A-2026-21987), se ha
#  publicado la Resolución de..., referente a la convocatoria para proveer varias plazas [...] se ha
#  publicado anuncio de rectificación de dichas bases. Se abre un nuevo plazo...»
CITA_ANTERIOR_RX = re.compile(r"^En\s+el\s+«Bolet[ií]n\s+Oficial\s+del\s+Estado»[^()]{0,80}\((BOE-A-\d{4}-\d+)\),?\s+se\s+"
                              r"(?:ha\s+publicado|public[oó])\s+la\s+Resoluci[oó]n", re.I)
RECTIFICA_RX = re.compile(r"rectificaci[oó]n\s+de\s+(?:dichas|las)\s+bases|modificaci[oó]n\s+de\s+(?:dichas|las)\s+bases|"
                          r"correcci[oó]n\s+de\s+errores", re.I)
NUEVO_PLAZO_RX = re.compile(r"se\s+abre\s+(?:un\s+)?nuevo\s+plazo|nuevo\s+plazo\s+de\s+presentaci[oó]n", re.I)


def anterior_citada(parrafos: list[str]) -> dict | None:
    """La convocatoria anterior que el propio texto dice rectificar, cuando el análisis del BOE
    todavía no la enlaza. Solo con la redacción fija de los anuncios locales."""
    if not parrafos:
        return None
    m = CITA_ANTERIOR_RX.match(parrafos[0])
    resto = " ".join(parrafos[1:6])
    if not m or not (RECTIFICA_RX.search(resto) or NUEVO_PLAZO_RX.search(resto)):
        return None
    palabra = "AMPLÍA" if NUEVO_PLAZO_RX.search(resto) else "MODIFICA"
    return {"referencia": m.group(1), "palabra": palabra, "texto": "según el texto del anuncio"}


def leer(raw_xml: str) -> dict:
    doc = sync_boe.parse_detail_xml(raw_xml)
    # El BOE añade el análisis (notas, alertas y referencias a disposiciones anteriores) unas horas
    # después de publicar, y los sábados no antes del lunes. Sin él no se sabe si el anuncio corrige
    # otro ni cuántas plazas resume: diario.py lo vuelve a leer más tarde.
    doc["sin_analisis"] = not (doc["notas"] or doc["alertas"] or doc["anteriores"])
    if not doc["anteriores"]:
        previa = anterior_citada(doc["parrafos"])
        if previa:
            doc["anteriores"] = [previa]
    doc["tablas"] = estado.tablas(raw_xml)
    # Texto completo sobre el que se comprueban las citas: título, notas del análisis, cuerpo y
    # las filas de las tablas (una por línea).
    doc["texto"] = "\n".join([doc["titulo"], *doc["notas"], *doc["parrafos"], *estado.lineas_de_tablas(doc["tablas"])])
    return doc


REGIMEN_PARRAFO_RX = re.compile(r"personal\s+(laboral|estatutario)", re.I)


def regimen_de_texto(texto: str) -> str:
    """Tipo de personal que dice un título o un párrafo: «personal laboral fijo» → Laboral,
    «personal estatutario» → Estatutario, «Cuerpo», «Escala» o «funcionario» → Funcionario. '' si no se sabe."""
    if re.search(r"personal\s+estatutari|plazas?\s+estatutari", texto, re.I):
        return "Estatutario"
    if re.search(r"personal\s+laboral|laboral\s+fij|contrataci[oó]n\s+laboral", texto, re.I):
        return "Laboral"
    if re.search(r"\b(?:cuerpos?|escalas?|funcionari[oa]s?\s+de\s+carrera|subescala)\b", texto, re.I):
        return "Funcionario"
    return ""


def puestos_de_parrafos(parrafos: list[str]) -> tuple[dict[tuple[str, str], dict], set[str]]:
    """Agrupa por denominación y tipo de personal las plazas de acceso libre y de discapacidad, con
    todos los párrafos de cada turno (un ayuntamiento puede convocar la misma plaza en dos párrafos:
    10 de personal laboral y 1 de funcionario). Devuelve también los turnos vistos, para detectar
    convocatorias solo de promoción interna."""
    por_denom: dict[tuple[str, str], dict] = {}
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
        regimen = "Laboral" if m.group("laboral") else "Funcionario"
        # La misma plaza escrita con o sin tildes o mayúsculas («informador/a turistico/a»).
        clave = (normalizar(denom), regimen)
        d = por_denom.setdefault(clave, {"denominacion": denom, "regimen": regimen,
                                         "libre": [], "discapacidad": []})
        d[t].append((n, p))
    return por_denom, turnos


def _campo_turno(nombre: str, partes: list[tuple[int, str]], texto: str) -> Campo:
    """Plazas de un turno: verificado si salen de un párrafo; calculado si suman varios."""
    if not partes:
        motivo = "solo hay plazas reservadas a personas con discapacidad" if nombre == "plazas_libre" \
            else "sin reserva en el texto"
        return Campo(nombre, 0, "calculado", "", VERSION, [motivo])
    if len(partes) == 1:
        return validar(Campo(nombre, partes[0][0], "verificado", partes[0][1], VERSION), texto)
    for n, p in partes:
        if validar(Campo(nombre, n, "verificado", p, VERSION), texto).confianza == "sin_dato":
            return Campo.vacio(nombre, "algún párrafo no se lee en el documento", VERSION)
    total = sum(n for n, _ in partes)
    return Campo(nombre, total, "calculado", partes[0][1], VERSION,
                 [f"suma de {len(partes)} párrafos del anuncio: " + " + ".join(str(n) for n, _ in partes)])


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


NOTA_PLAZAS_RX = re.compile(rf"({NUM})\s+plazas?\b", re.I)
NOTA_BASES_RX = re.compile(r"^(?:Rectificaci[oó]n\s+de\s+las\s+)?Bases\b", re.I)


def plazas_de_notas(doc: dict) -> Campo | None:
    """Plazas de turno libre según el resumen del BOE («Convocatoria. Turno libre 182 plazas. Promoción
    interna 2 plazas»), para los anuncios sin párrafos de plantilla (Estado y universidades). Solo si
    el resumen nombra el turno libre: un total sin turnos («Convocatoria. 210 plazas») puede incluir
    la reserva de discapacidad u otros turnos, y entonces no se da dato."""
    notas = [re.sub(r"(\bsubgrupo\s+[A-C][12]?)\.", r"\1", re.sub(r"\bTuno\s+libre", "Turno libre", n, flags=re.I), flags=re.I)
             for n in doc["notas"] if not NOTA_BASES_RX.match(n)]
    if not notas:
        return None
    n = libre_en_notas(notas)
    if not n:
        return None
    originales = [x for x in doc["notas"] if not NOTA_BASES_RX.match(x)]
    return Campo("plazas_libre", n, "calculado", " ".join(originales), VERSION,
                 ["según el resumen del BOE; puede incluir la reserva para personas con discapacidad"])


PROMOCION_NOTA_RX = re.compile(r"^(?:Promoci[oó]n\s+interna|Movilidad|Turno\s+de\s+promoci[oó]n|Concurso\s+de\s+traslados)",
                               re.I)


def _segmentos_notas(doc: dict) -> list[str]:
    notas = [re.sub(r"(\bsubgrupo\s+[A-C][12]?)\.", r"\1", n, flags=re.I)
             for n in doc["notas"] if not NOTA_BASES_RX.match(n)]
    out = []
    for nota in notas:
        for trozo in re.split(r"(?=Turno\s|Promoci[oó]n\s+interna|Acceso\s+libre|Movilidad)", nota, flags=re.I):
            if trozo.strip(" ."):
                out.append(trozo.strip())
    return out


def solo_promocion_en_notas(doc: dict) -> bool:
    """El resumen del BOE solo habla de promoción interna o movilidad («Promoción interna:
    Administrativo/a 16 plazas»)."""
    segs = [s for s in _segmentos_notas(doc) if not re.fullmatch(r"Convocatorias?\.?", s, re.I)]
    return bool(segs) and all(PROMOCION_NOTA_RX.match(s) for s in segs)


def total_de_notas(doc: dict) -> Campo | None:
    """Total de plazas del resumen del BOE cuando no dice cuántas son de turno libre («Convocatoria.
    204 plazas», «Cuerpo de Gestión Procesal 725 plazas. Cuerpo de Tramitación 1.155 plazas»). Se
    suman todas menos las de promoción interna o movilidad. Incluye la reserva de discapacidad."""
    total, visto = 0, False
    for seg in _segmentos_notas(doc):
        if PROMOCION_NOTA_RX.match(seg):
            continue
        for m in NOTA_PLAZAS_RX.finditer(seg):
            n = numero_desde_texto(m.group(1).strip())
            if n:
                total, visto = total + n, True
    if not visto:
        return None
    originales = " ".join(x for x in doc["notas"] if not NOTA_BASES_RX.match(x))
    return Campo("plazas_total", total, "calculado", originales, VERSION,
                 ["total del resumen oficial del BOE: incluye la reserva para personas con discapacidad "
                  "y el BOE no dice cuántas son de turno libre"])


def extraer_plazas(doc: dict, res: Resultado) -> None:
    por_denom, turnos = puestos_de_parrafos(doc["parrafos"])
    if por_denom:
        regimenes_por_nombre: dict[str, set[str]] = {}
        for (clave, regimen) in por_denom:
            regimenes_por_nombre.setdefault(clave, set()).add(regimen)
        for (clave, regimen), d in por_denom.items():
            denom = d["denominacion"]
            if len(regimenes_por_nombre[clave]) > 1 and regimen == "Laboral":
                denom += " (personal laboral)"
            res.puestos.append(Puesto(denom, regimen, _campo_turno("plazas_libre", d["libre"], res.texto),
                                      _campo_turno("plazas_discapacidad", d["discapacidad"], res.texto)))
        if any(p.libre.confianza == "sin_dato" for p in res.puestos):
            res.plazas_libre = Campo.vacio("plazas_libre", "algún puesto sin dato", VERSION)
            return
        suma_libre = sum(p.libre.valor or 0 for p in res.puestos)
        suma_disc = sum(p.discapacidad.valor or 0 for p in res.puestos if p.discapacidad.confianza != "sin_dato")
        notas = ["suma de los puestos"]
        if suma_libre == 0:
            notas = ["solo hay plazas reservadas a personas con discapacidad"]
        en_notas = libre_en_notas(doc["notas"])
        # Las notas del BOE a veces cuentan la reserva de discapacidad como turno libre. Si no
        # cuadran se da lo que dicen los párrafos (el texto de la convocatoria) y se avisa.
        if en_notas is not None and en_notas not in (suma_libre, suma_libre + suma_disc):
            res.revision.append(f"plazas: los párrafos dan {suma_libre} libres y las notas {en_notas}")
            notas.append(f"el resumen del BOE dice {en_notas}; se da lo que dice el texto de la convocatoria")
        res.plazas_libre = Campo("plazas_libre", suma_libre, "calculado", "", VERSION, notas)
        if suma_disc:
            res.plazas_discapacidad = Campo("plazas_discapacidad", suma_disc, "calculado", "", VERSION,
                                            ["suma de los puestos"])
        return
    if turnos and turnos <= {"promocion_interna", "movilidad", "otro"}:
        res.abierta, res.motivo = False, "solo promoción interna o movilidad"
        return
    if solo_promocion_en_notas(doc):
        res.abierta, res.motivo = False, "solo promoción interna o movilidad"
        return
    tabla = estado.plazas_de_tablas(doc.get("tablas", []), doc["parrafos"])
    if tabla is not None:
        libre, disc = (validar(c, res.texto) for c in tabla)
        if libre.confianza != "sin_dato":
            res.plazas_libre, res.plazas_discapacidad = libre, disc
            return
    m = ACCESO_LIBRE_RX.search(" ".join(doc["parrafos"]))
    if m:
        n = numero_desde_texto(m.group("num").strip())
        res.plazas_libre = validar(Campo("plazas_libre", n, "verificado", m.group(0), VERSION), res.texto)
        return
    campo = plazas_de_notas(doc)
    if campo is not None:
        res.plazas_libre = validar(campo, res.texto)
        return
    res.plazas_total = total_de_notas(doc)
    if res.plazas_total is not None:
        res.plazas_libre = Campo.vacio("plazas_libre", "el BOE da el total sin separar turnos", VERSION)
        return
    varias = re.search(r"varias\s+plazas", " ".join(doc["notas"]), re.I)
    res.plazas_libre = Campo.vacio("plazas_libre", "el BOE dice «varias plazas» y las cifras están en las bases"
                                   if varias else "sin plantilla reconocible", VERSION)
    res.revision.append("plazas: texto sin plantilla, necesita lectura de las bases")


def plazo_por_frases(doc: dict, res: Resultado) -> bool:
    """Plazo de solicitudes en las redacciones del Estado y las universidades («La presentación de
    solicitudes se realizará en el plazo de veinte días hábiles contados a partir del día siguiente al
    de la fecha de publicación de esta convocatoria en el BOE»). Solo frases que hablan de presentar
    solicitudes y de ningún otro trámite (subsanación, méritos, recursos...)."""
    for parrafo in doc["parrafos"]:
        for frase in re.split(r"(?<=\.)\s+", parrafo):
            sol = SOLICITUD_RX.search(frase)
            if not sol or OTRO_TRAMITE_RX.search(frase):
                continue
            dur = DURACION_RX.search(frase, sol.end()) or DURACION_RX.search(frase)
            if not dur:
                continue
            desde = DESDE_PUBLICACION_RX.search(frase, dur.end())
            if not desde:
                continue
            resto = frase[desde.end():]
            boe_m = BOE_RX.search(resto)
            solo_boe = bool(boe_m) and not desde.group("ultima") and not OTRO_BOLETIN_RX.search(resto[:boe_m.start()])
            cita = frase.rstrip(".")
            origen = "BOE" if solo_boe else "otra publicación"
            if dur.group("meses"):
                n = 1 if dur.group("meses").lower() == "un" else numero_desde_texto(dur.group("meses").strip())
                valor = {"meses": n, "desde": origen}
            else:
                n = numero_desde_texto(dur.group("dias").strip())
                tipo = "naturales" if dur.group("tipo").lower().startswith("nat") else "hábiles"
                valor = {"dias": n, "tipo": tipo, "desde": origen}
            if not n:
                continue
            plazo = validar(Campo("plazo", valor, "verificado", cita, VERSION), res.texto)
            if plazo.confianza == "sin_dato":
                continue
            res.plazo = plazo
            if solo_boe:
                fin = fin_de_plazo_meses(res.fecha_pub, n) if "meses" in valor else \
                    fin_de_plazo(res.fecha_pub, n, valor["tipo"])
                res.fecha_limite = Campo("fecha_limite", fin.isoformat(), "calculado", cita, VERSION,
                                         ["calculada con festivos nacionales"])
            else:
                res.fecha_limite = Campo.vacio("fecha_limite", "depende de la fecha de otro boletín", VERSION)
            return True
    return False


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
    if not m and plazo_por_frases(doc, res):
        return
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
    if not extraer_cuerpos(doc, res):
        extraer_plazas(doc, res)
    if res.abierta:
        extraer_plazo(doc, res)
        extraer_extras(doc, res)
    return res


def extraer_cuerpos(doc: dict, res: Resultado) -> bool:
    """Convocatorias del Estado con varios cuerpos, uno por anexo («Normas específicas ... ingreso
    libre en el Cuerpo X»): un puesto por cuerpo, con sus propios datos. False si no es el caso."""
    cs = estado.cuerpos(doc, res.texto) or estado.cuerpos_de_lista(doc, res.texto)
    if not cs:
        return False
    for c in cs:
        extra = {k: v for k, v in (("grupo", c.grupo), ("tasa", c.tasa), ("titulacion", c.titulacion),
                                   ("temas", c.temas), ("examen", c.examen)) if v is not None}
        res.puestos.append(Puesto(c.denominacion, regimen_de_texto(c.denominacion) or "Funcionario",
                                  c.libre, c.discapacidad, extra))
    res.por_cuerpo = True
    if any(p.libre.confianza == "sin_dato" for p in res.puestos):
        res.plazas_libre = Campo.vacio("plazas_libre", "algún cuerpo sin dato", VERSION)
    else:
        res.plazas_libre = Campo("plazas_libre", sum(p.libre.valor for p in res.puestos), "calculado", "", VERSION,
                                 ["suma de los cuerpos"])
    return True


def extraer_extras(doc: dict, res: Resultado) -> None:
    """Datos del documento entero según el modelo común del Estado. Se aplican en el registro
    solo cuando no hay duda de a qué puesto corresponden (ver diario.guardar_nuevo)."""
    res.extras = {
        "tasas": {k: validar(v, res.texto) for k, v in estado.tasas(doc["parrafos"]).items()},
        "titulaciones": {k: validar(v, res.texto) for k, v in estado.titulaciones(doc["parrafos"]).items()},
        "temas": estado.temas(estado.parrafos_programa(doc["parrafos"])),
        "examen": estado.examen(estado.parrafos_examen(doc["parrafos"]), res.texto),
        "inscripcion": validar(estado.inscripcion(doc["parrafos"]), res.texto),
    }
