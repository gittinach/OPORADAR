"""Lector del modelo común de convocatoria del Estado (BOE, sección II.B).

Las convocatorias de la Administración General del Estado siguen un modelo común: unas bases
comunes (requisitos, tasa, solicitudes) y anexos con las normas de cada cuerpo (plazas, ejercicios
y programa). Este módulo saca de ese texto, siempre con la frase literal que lo prueba:

- los cuerpos de acceso libre de una convocatoria con varios cuerpos, uno por anexo, para crear
  una ficha por cuerpo (una oposición = una ficha);
- el subgrupo de cada cuerpo (tabla «Cuerpo/Escala · Subgrupo · Anexo»);
- la tasa de acceso libre, también cuando el BOE da un importe por subgrupo o añade el reducido
  para familias numerosas;
- la titulación exigida;
- el número de temas del programa, un resumen literal del examen y el enlace de inscripción.

No inventa nada: lo que no encaja con las reglas se queda sin dato y la ficha dice «Consultar bases».
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from ..citas import Campo, cita_en_texto, validar
from ..textos import PALABRAS_NUMERO, numero_desde_texto

VERSION = "regla:estado@2"

NUM = rf"(?:\d{{1,3}}(?:\.\d{{3}})+|\d+|(?:(?:{PALABRAS_NUMERO}|mil)\s*(?:y\s+)?)+)"
ANEXO_RX = re.compile(r"^ANEXO(?:\s+([IVXL]+))?\.?$")
# «Normas específicas de la convocatoria de las pruebas selectivas para el ingreso libre en el
#  Cuerpo General Administrativo de la Administración del Estado»
CUERPO_LIBRE_RX = re.compile(
    r"^Normas\s+espec[ií]ficas\b.*?\b(?:ingreso|acceso)\s+libre\b.*?\b(?:en|a)\s+(?:el|la|los|las)\s+"
    r"(?P<cuerpo>(?:Cuerpos?|Escalas?)\b.+?)\.?$", re.I)
PLAZAS_SECCION_RX = re.compile(
    rf"ser[aá]\s+de\s+(?P<total>{NUM})\s+plazas?(?:\s*,\s*de\s+las\s+(?:que|cuales)\s+(?P<disc>{NUM})\s+se\s+"
    r"reservar[aá]n\s+para\s+(?:ser\s+cubiertas\s+por\s+)?personas\s+con\s+(?:un\s+grado\s+de\s+)?discapacidad)?", re.I)
SUBGRUPO_CONTEXTO_RX = re.compile(r"^(?:[\d.]+\s+)?Procesos?\s+selectivos?\s+correspondientes?\s+al\s+(?:sub)?grupo\s+"
                                  r"(A1|A2|B|C1|C2|E)\b", re.I)
GRUPO_EN_FRASE_RX = re.compile(r"\b(?:sub)?grupo\s+(A1|A2|B|C1|C2|E)\b", re.I)
FRASE_RX = re.compile(r"(?<=[.:;])\s+(?=[A-ZÁÉÍÓÚÑ¿«(–-])")


@dataclass
class Seccion:
    """Anexo con las normas de un cuerpo de acceso libre."""
    anexo: str
    denominacion: str
    parrafos: list[str] = field(default_factory=list)


def frases(parrafo: str) -> list[str]:
    return [f for f in FRASE_RX.split(parrafo) if f.strip()]


# ---------------------------------------------------------------------------------------------
# Tablas
# ---------------------------------------------------------------------------------------------

@dataclass
class Tabla:
    filas: list[list[str]]
    antes: list[str]  # párrafos que la preceden (los últimos), para saber de qué turno habla


def tablas(raw_xml: str) -> list[Tabla]:
    """Tablas del cuerpo del documento (celdas con espacios normalizados) con los párrafos previos."""
    try:
        root = ET.fromstring(raw_xml)
    except ET.ParseError:
        return []
    texto = root.find("texto")
    if texto is None:
        return []
    out, previos = [], []
    for el in texto.iter():
        if el.tag == "p":
            t = " ".join("".join(el.itertext()).split())
            if t:
                previos.append(t)
        elif el.tag == "table":
            filas = []
            for tr in el.iter("tr"):
                celdas = [" ".join("".join(td.itertext()).split()) for td in tr if td.tag in ("td", "th")]
                if any(celdas):
                    filas.append(celdas)
            if filas:
                out.append(Tabla(filas, previos[-4:]))
    return out


def linea(fila: list[str]) -> str:
    return " | ".join(c for c in fila if c)


def lineas_de_tablas(tbls: list[Tabla]) -> list[str]:
    """Cada fila como una línea de texto, para que las citas de tablas se puedan comprobar."""
    return [linea(fila) for t in tbls for fila in t.filas]


TURNO_LIBRE_RX = re.compile(r"^(?:Turno|Acceso|Sistema\s+(?:general\s+)?de\s+acceso)\s+libre\b|^Ingreso\s+libre\b", re.I)
TURNO_OTRO_RX = re.compile(r"^(?:Promoci[oó]n\s+interna|Cambio\s+de\s+r[eé]gimen|Turno\s+de\s+promoci)", re.I)


def plazas_de_tablas(tbls: list[Tabla], parrafos: list[str], version: str = VERSION) -> tuple[Campo, Campo] | None:
    """Plazas de acceso libre del cuadro «Número de plazas convocadas» (Acceso general | Discapacidad |
    Total) que sigue al rótulo «Turno libre», o del único cuadro si el documento no tiene otros turnos.
    El total tiene que cuadrar con la suma; si no, no se da dato."""
    hay_otros = any(TURNO_OTRO_RX.match(p) and len(p) < 60 for p in parrafos)
    for t in tbls:
        turno = next(("libre" if TURNO_LIBRE_RX.match(a) else "otro" for a in reversed(t.antes)
                      if (TURNO_LIBRE_RX.match(a) or TURNO_OTRO_RX.match(a)) and len(a) < 60), None)
        if turno == "otro" or (turno is None and hay_otros):
            continue
        for i, fila in enumerate(t.filas[:-1]):
            cab = [c.lower() for c in fila]
            if not cab or "acceso general" not in cab[0] or not any("discapacidad" in c for c in cab) \
                    or "total" not in cab[-1] or any("año" in c for c in cab):
                continue
            datos = t.filas[i + 1]
            if len(datos) != len(fila) or not all(re.fullmatch(r"\d{1,3}(?:\.\d{3})*|[–-]", c) for c in datos):
                break
            n = [0 if c in "–-" else int(c.replace(".", "")) for c in datos]
            general, total = n[0], n[-1]
            disc = sum(n[j] for j, c in enumerate(cab) if "discapacidad" in c)
            if general + disc != total or total == 0:
                break
            cita = f"{linea(fila)} {linea(datos)}"
            libre = Campo("plazas_libre", general, "verificado", cita, version)
            dis = Campo("plazas_discapacidad", disc, "verificado", cita, version) if disc else \
                Campo("plazas_discapacidad", 0, "calculado", "", version, ["sin reserva en el cuadro"])
            return libre, dis
        if turno == "libre":
            return None  # el cuadro del turno libre no tiene la forma esperada
    return None


def subgrupo_por_anexo(tbls: list[Tabla]) -> dict[str, tuple[str, str]]:
    """{'III': ('C1', 'Cuerpo General Administrativo ... | C1 | III')} desde la tabla inicial."""
    out: dict[str, tuple[str, str]] = {}
    for tb in tbls:
        t = tb.filas
        cab = [c.lower() for c in t[0]]
        if not any("subgrupo" in c for c in cab) or not any("anexo" in c for c in cab):
            continue
        i_sub = next(i for i, c in enumerate(cab) if "subgrupo" in c)
        i_anx = next(i for i, c in enumerate(cab) if "anexo" in c)
        for fila in t[1:]:
            if len(fila) <= max(i_sub, i_anx):
                continue
            sub, anx = fila[i_sub].strip().upper(), fila[i_anx].strip().upper()
            if re.fullmatch(r"A1|A2|B|C1|C2|E", sub) and re.fullmatch(r"[IVXL]+", anx):
                out[anx] = (sub, linea(fila))
    return out


# ---------------------------------------------------------------------------------------------
# Cuerpos por anexo
# ---------------------------------------------------------------------------------------------

def secciones_libres(parrafos: list[str]) -> list[Seccion]:
    """Anexos «Normas específicas ... ingreso libre en el Cuerpo X» con sus párrafos."""
    out: list[Seccion] = []
    actual: Seccion | None = None
    for i, p in enumerate(parrafos):
        m = ANEXO_RX.match(p)
        if m:
            actual = None
            sig = parrafos[i + 1] if i + 1 < len(parrafos) else ""
            c = CUERPO_LIBRE_RX.match(sig)
            if c and not re.search(r"promoci[oó]n\s+interna", sig, re.I):
                actual = Seccion(m.group(1) or "", c.group("cuerpo").strip(" .,"))
                out.append(actual)
            continue
        if actual is not None and not (actual.parrafos == [] and CUERPO_LIBRE_RX.match(p)):
            actual.parrafos.append(p)
    return out


def plazas_de_seccion(sec: Seccion, version: str = VERSION) -> tuple[Campo, Campo]:
    """(libre, discapacidad). «Será de 2.300 plazas, de las que 223 se reservarán para personas con
    discapacidad» → libre 2.077 (calculado), discapacidad 223 (verificado)."""
    for p in sec.parrafos[:6]:
        for frase in frases(p):
            m = PLAZAS_SECCION_RX.search(frase)
            if not m:
                continue
            total = numero_desde_texto(m.group("total").strip())
            disc = numero_desde_texto(m.group("disc").strip()) if m.group("disc") else 0
            if not total or disc is None or disc > total:
                break
            cita = frase.strip()
            libre = Campo("plazas_libre", total - disc, "calculado", cita, version,
                          [f"{total} plazas de acceso libre menos {disc} reservadas a personas con discapacidad"])
            dis = Campo("plazas_discapacidad", disc, "verificado", cita, version) if disc else \
                Campo("plazas_discapacidad", 0, "calculado", "", version, ["sin reserva en el texto"])
            return libre, dis
    return (Campo.vacio("plazas_libre", "plazas del anexo sin plantilla reconocible", version),
            Campo.vacio("plazas_discapacidad", "plazas del anexo sin plantilla reconocible", version))


# ---------------------------------------------------------------------------------------------
# Tasa
# ---------------------------------------------------------------------------------------------

TASA_RX = re.compile(
    r"(?P<ini>(?:El\s+)?importe\s+de\s+la\s+tasa|(?:La\s+)?tasa)\s+(?:por|de)\s+(?:los\s+)?derechos?\s+de\s+examen"
    r"(?P<pre>[^.;]{0,140}?)\bser[aá]\b(?P<mid>[^.;]{0,60}?)\bde\s+(?P<imp>\d{1,3}(?:\.\d{3})*,\d{2})\s*(?:euros|€)",
    re.I)
NO_GENERAL_RX = re.compile(r"reducid|familias?\s+numerosa|promoci[oó]n\s+interna|cambio\s+de\s+r[eé]gimen|bonifica", re.I)
POST_GRUPO_RX = re.compile(r"^\s*para\s+(?:las\s+plazas|las\s+categor[ií]as|el\s+proceso|los\s+procesos)[^,.;]{0,40}?"
                           r"\b(?:sub)?grupo\s+(A1|A2|B|C1|C2|E)\b", re.I)


def tasas(parrafos: list[str], version: str = VERSION) -> dict[str | None, Campo]:
    """Importe de la tasa de acceso libre: {None: tasa única} o {'C1': ..., 'A2': ...} si va por
    subgrupo. Se descartan los importes reducidos y los de promoción interna; si una misma clave
    recibe dos importes distintos, se queda sin dato."""
    vistos: dict[str | None, Campo] = {}
    conflicto: set[str | None] = set()
    contexto: str | None = None
    for p in parrafos:
        c = SUBGRUPO_CONTEXTO_RX.match(p)
        if c:
            contexto = c.group(1).upper()
            continue
        if ANEXO_RX.match(p):
            if vistos:
                break  # las instrucciones de los anexos repiten la tasa con otras palabras
            contexto = None
        for m in TASA_RX.finditer(p):
            if NO_GENERAL_RX.search(m.group("pre")) or NO_GENERAL_RX.search(m.group("mid")):
                continue
            corte = max(p.rfind(";", 0, m.start()), p.rfind(". ", 0, m.start()), 0)
            if NO_GENERAL_RX.search(p[corte:m.start()]):
                continue  # «...; para promoción interna el importe de la tasa será de 7,79 euros»
            post = p[m.end():m.end() + 80]
            if re.match(r"^\s*para\s+(?:el\s+sistema\s+de\s+)?(?:promoci|cambio)", post, re.I):
                continue
            g = GRUPO_EN_FRASE_RX.search(m.group("pre"))
            pg = POST_GRUPO_RX.match(post)
            clave = (g.group(1).upper() if g else pg.group(1).upper() if pg else contexto)
            cita = p[m.start():m.end()]
            if pg:
                cita = p[m.start():m.end() + pg.end()]
            valor = float(m.group("imp").replace(".", "").replace(",", "."))
            campo = Campo("tasa", valor, "verificado", cita.strip(), version)
            previo = vistos.get(clave)
            if previo is not None and previo.valor != valor:
                conflicto.add(clave)
            vistos.setdefault(clave, campo)
    return {k: v for k, v in vistos.items() if k not in conflicto}


def tasa_para(tasas_doc: dict[str | None, Campo], grupo: str) -> Campo | None:
    if grupo and grupo in tasas_doc:
        return tasas_doc[grupo]
    if None in tasas_doc and len(tasas_doc) == 1:
        return tasas_doc[None]
    return None


# ---------------------------------------------------------------------------------------------
# Titulación
# ---------------------------------------------------------------------------------------------

TITULACION_RX = re.compile(
    r"(?:estar|encontrarse)\s+en\s+posesi[oó]n(?:\s*,?\s*o\s+en\s+condiciones\s+de\s+obtener)?"
    r"(?:\s*,\s*a\s+la\s+fecha\s+de\s+[^,]{5,80},)?(?:\s*,?\s*dentro\s+del\s+plazo[^,]{0,60},)?\s+"
    r"(?:del?|el)\s+(?P<titulo>t[ií]tulo\s+(?P<nombre>[^.;]{3,220}?))"
    r"(?=\s+a\s+la\s+fecha|\s*,\s*a\s+la\s+fecha|\s+o\s+(?:de\s+)?aquel\s+que|\s*,?\s+o\s+(?:el\s+)?(?:t[ií]tulo\s+)?que\s+habilite|"
    r"\s*,\s*seg[uú]n|\s*\.\s|\s*\.$|\s*;|\s*,?\s*o\s+(?:titulaci[oó]n\s+)?equivalente|\s*,\s*habiendo|\s+habiendo|"
    r"\s*,\s*debiendo|(?P<optan>\s*,\s*si\s+opta))",
    re.I)
TITULO_NO_RX = re.compile(r"^t[ií]tulo\s+(?:exigible|que\s+se\s+se[ñn]ala|que\s+a\s+continuaci|superior|exigido|"
                          r"correspondiente|requerido|indicado|de\s+especialidad\s+que)", re.I)


def _limpiar_titulo(nombre: str) -> str:
    t = re.sub(r"^(?:universitario\s+)?(?:oficial\s+)?(?:de\s+)?", "", nombre.strip(), flags=re.I)
    t = t.strip(" ,")
    return t[:1].upper() + t[1:]


def titulaciones(parrafos: list[str], version: str = VERSION) -> dict[str | None, Campo]:
    """Titulación exigida, literal: {None: ...} o una por subgrupo («Procesos selectivos
    correspondientes al Subgrupo C1: Estar en posesión ... del título de Bachiller o Técnico»)."""
    out: dict[str | None, Campo] = {}
    contexto: str | None = None
    for p in parrafos:
        c = SUBGRUPO_CONTEXTO_RX.match(p)
        if c:
            contexto = c.group(1).upper()
            continue
        if ANEXO_RX.match(p):
            break
        for m in TITULACION_RX.finditer(p):
            if TITULO_NO_RX.match(m.group("titulo")) or m.group("optan"):
                continue  # «Derecho, si optan a Juristas, y Psicología...»: depende de la especialidad
            nombre = _limpiar_titulo(m.group("nombre"))
            if len(nombre) < 3 or len(nombre) > 200:
                continue
            clave = contexto
            if clave not in out:
                out[clave] = Campo("titulacion", nombre, "verificado", p[m.start():m.end()].strip(), version)
            break
    return out


# ---------------------------------------------------------------------------------------------
# Programa (número de temas)
# ---------------------------------------------------------------------------------------------

PROGRAMA_TIT_RX = re.compile(r"^(?:\d+\.\s+)?Programas?\b(?!\s+(?:de\s+)?(?:acceso\s+por\s+)?(?:promoci|cambio))", re.I)
PROGRAMA_OTRO_TURNO_RX = re.compile(r"^PROGRAMA\b.*\b(?:PROMOCI[OÓ]N|CAMBIO\s+DE\s+R[EÉ]GIMEN)", re.I)
PROGRAMA_LIBRE_RX = re.compile(r"^PROGRAMA\b.*\b(?:LIBRE)\b", re.I)
TEMA_RX = re.compile(r"^(?:Tema\s+)?(\d{1,3})\s*[.:-]\s*\S")
BLOQUE_RX = re.compile(r"^(?:(?:Bloque|Parte|M[oó]dulo)\b|[IVX]+\.\s|[A-Z]\)\s)", re.I)
ESPECIALIDAD_RX = re.compile(r"especialidad", re.I)
MAX_BLOQUES = 8  # más bloques suele ser un programa por secciones o especialidades sumado


def parrafos_programa(parrafos: list[str]) -> list[str]:
    """Párrafos del programa de acceso libre de un documento de un solo cuerpo (anexo «Programa»)."""
    inicio = None
    for i, p in enumerate(parrafos):
        if ANEXO_RX.match(p) and i + 1 < len(parrafos) and PROGRAMA_TIT_RX.match(parrafos[i + 1]):
            inicio = i + 2
            break
    if inicio is None:
        return []
    out = []
    libre_explicito = False
    for p in parrafos[inicio:]:
        if ANEXO_RX.match(p):
            break
        if PROGRAMA_LIBRE_RX.match(p):
            libre_explicito = True
            out = []
            continue
        if PROGRAMA_OTRO_TURNO_RX.match(p):
            if libre_explicito or out:
                break
            continue
        out.append(p)
    return out


def programa_de_seccion(sec: Seccion) -> list[str]:
    for i, p in enumerate(sec.parrafos):
        if re.match(r"^\d+\.\s+Programas?\.?$", p, re.I):
            return sec.parrafos[i + 1:]
    return []


def temas(programa: list[str], version: str = VERSION) -> Campo:
    """Número de temas del programa. Los temas van numerados y la numeración vuelve a 1 en cada
    bloque; si la secuencia no es limpia (saltos, repeticiones) o el programa se reparte por
    especialidades, no se da el dato."""
    if not programa:
        return Campo.vacio("temas", "sin programa en el documento", version)
    if sum(1 for p in programa if len(p) < 160 and ESPECIALIDAD_RX.search(p)) >= 2:
        return Campo.vacio("temas", "programa por especialidades", version)
    nums = []
    for p in programa:
        m = TEMA_RX.match(p)
        if m:
            nums.append(int(m.group(1)))
    if len(nums) < 5:
        return Campo.vacio("temas", "programa sin temas numerados", version)
    bloques, prev = 0, 0
    for n in nums:
        if n == 1:
            bloques += 1
        elif n != prev + 1:
            return Campo.vacio("temas", "numeración de temas irregular", version)
        prev = n
    if bloques > MAX_BLOQUES:
        return Campo.vacio("temas", "programa repartido en secciones o especialidades", version)
    valor = {"temas": len(nums), "bloques": bloques}
    nota = f"{len(nums)} temas numerados" + (f" en {bloques} bloques" if bloques > 1 else "")
    return Campo("temas", valor, "calculado", "", version, [nota])


# ---------------------------------------------------------------------------------------------
# Examen (resumen literal) e inscripción
# ---------------------------------------------------------------------------------------------

EXAMEN_INICIO_RX = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:El\s+proceso\s+(?:selectivo|de\s+selecci[oó]n)\s+(?:se\s+realizar[aá]|estar[aá]|constar[aá])|"
    r"Proceso\s+de\s+selecci[oó]n\b|Descripci[oó]n\s+del\s+proceso\s+selectivo)", re.I)
BASE_RX = re.compile(r"^\d{1,2}\.\s+[A-ZÁÉÍÓÚ][^.]{2,80}\.?$")
OTRO_TURNO_TIT_RX = re.compile(r"^\d+(?:\.\d+)+\.?\s.*\b(?:promoci[oó]n\s+interna|cambio\s+de\s+r[eé]gimen)", re.I)
LIBRE_TIT_RX = re.compile(r"^\d+(?:\.\d+)+\.?\s.*\b(?:ingreso|acceso|turno)\s+libre", re.I)
EXAMEN_CLAVE_RX = re.compile(r"\bconsistir[aá]\b|\bconstar[aá]\b|estar[aá]\s+formad|\bpreguntas\b|\bminutos\b|"
                             r"\bhoras?\b|duraci[oó]n\s+m[aá]xima|tiempo\s+m[aá]ximo|mediante\s+el\s+sistema\s+de", re.I)
PENALIZA_RX = re.compile(r"penaliz|restar[aá]n|descontando", re.I)
OTRO_TURNO_RX = re.compile(r"promoci[oó]n\s+interna|cambio\s+de\s+r[eé]gimen", re.I)
ANEXO_EXAMEN_RX = re.compile(r"^(?:Descripci[oó]n\s+del\s+proceso|Sistema\s+de\s+selecci|Proceso\s+(?:de\s+selecci|selectivo)|"
                             r"Ejercicios|Fase\s+de\s+oposici)", re.I)
MAX_FRASES_EXAMEN = 6


def parrafos_examen(parrafos: list[str]) -> list[str]:
    """Párrafos que describen las pruebas del acceso libre, sin los de otros turnos. Si las bases
    remiten a un anexo («Descripción del proceso selectivo»), también los de ese anexo."""
    inicio = next((i for i, p in enumerate(parrafos) if EXAMEN_INICIO_RX.match(p)), None)
    out = _tramo_examen(parrafos, inicio) if inicio is not None else []
    for i, p in enumerate(parrafos[:-1]):
        if ANEXO_RX.match(p) and ANEXO_EXAMEN_RX.match(parrafos[i + 1]):
            out += _tramo_examen(parrafos, i + 2)
            break
    return out


def _tramo_examen(parrafos: list[str], inicio: int) -> list[str]:
    out, saltar = [], False
    for p in parrafos[inicio:]:
        if ANEXO_RX.match(p) or (out and BASE_RX.match(p)) or re.match(r"^\d+\.\s+Programas?\.?$", p, re.I):
            break
        if OTRO_TURNO_TIT_RX.match(p) and len(p) < 220:
            saltar = True
            continue
        if saltar and LIBRE_TIT_RX.match(p) and len(p) < 220:
            saltar = False
        if not saltar:
            out.append(p)
    return out


def examen(parrafos_ex: list[str], texto: str, version: str = VERSION) -> Campo:
    """Frases literales del BOE que describen el examen (partes, preguntas, duración, penalización)."""
    elegidas: list[str] = []
    penaliza = None
    for p in parrafos_ex:
        fs = frases(p)
        if not fs:
            continue
        primera = fs[0].strip()
        if EXAMEN_CLAVE_RX.search(primera) and 20 <= len(primera) <= 420 and primera not in elegidas \
                and not primera.endswith(":") \
                and not (OTRO_TURNO_RX.search(primera) and not re.search(r"\blibre\b", primera, re.I)):
            elegidas.append(primera)
        if penaliza is None:
            penaliza = next((f.strip() for f in fs if PENALIZA_RX.search(f) and len(f) <= 260), None)
        if len(elegidas) >= MAX_FRASES_EXAMEN:
            break
    if penaliza and penaliza not in elegidas:
        elegidas.append(penaliza)
    elegidas = [f for f in elegidas if cita_en_texto(f, texto)]
    inicios = [re.sub(r"\W+", " ", f.lower())[:30] for f in elegidas]
    if len(set(inicios)) < len(inicios):
        # «a) Constará de un ejercicio ... de 95 preguntas» y «a) Constará ... de 90 preguntas»: un
        # examen distinto por categoría; no se puede resumir en una sola ficha.
        return Campo.vacio("examen", "un examen distinto para cada categoría", version)
    if not elegidas:
        return Campo.vacio("examen", "sin descripción reconocible del examen", version)
    return Campo("examen", elegidas, "verificado", elegidas[0], version)


IPS_URL = "https://ips.redsara.es/IPSC/secure/buscarConvocatorias"
URL_RX = re.compile(r"https?://[^\s,;)»]+")


def inscripcion(parrafos: list[str], version: str = VERSION) -> Campo:
    """Dónde se presenta la solicitud: el servicio IPS del Estado o la sede electrónica que cite el BOE."""
    candidata = None
    for p in parrafos:
        if ANEXO_RX.match(p) and candidata:
            break
        for f in frases(p):
            for m in URL_RX.finditer(f):
                url = m.group(0).rstrip(".")
                if "ips.redsara.es" in url:
                    return Campo("inscripcion", IPS_URL if "buscarConvocatorias" in url else url, "verificado",
                                 f.strip(), version)
                if candidata is None and re.search(r"solicitud|inscripci", f, re.I) and \
                        re.search(r"sede|electr", url + f, re.I) and not re.search(r"ayuda|centrodeservicios", url):
                    candidata = Campo("inscripcion", url, "verificado", f.strip(), version)
    return candidata or Campo.vacio("inscripcion", "el BOE no da dirección de inscripción", version)


# ---------------------------------------------------------------------------------------------
# Todo junto
# ---------------------------------------------------------------------------------------------

@dataclass
class Cuerpo:
    """Un cuerpo de acceso libre de una convocatoria con varios cuerpos."""
    denominacion: str
    anexo: str
    libre: Campo
    discapacidad: Campo
    grupo: Campo | None
    tasa: Campo | None
    titulacion: Campo | None
    temas: Campo
    examen: Campo


def cuerpos(doc: dict, texto: str, version: str = VERSION) -> list[Cuerpo]:
    """Cuerpos de acceso libre por anexo. Lista vacía si el documento no sigue ese formato."""
    secs = secciones_libres(doc["parrafos"])
    if not secs:
        return []
    por_anexo = subgrupo_por_anexo(doc.get("tablas", []))
    t_doc = tasas(doc["parrafos"], version)
    tit_doc = titulaciones(doc["parrafos"], version)
    out = []
    for s in secs:
        libre, disc = plazas_de_seccion(s, version)
        grupo = None
        if s.anexo in por_anexo:
            g, fila = por_anexo[s.anexo]
            grupo = validar(Campo("grupo", g, "verificado", fila, version), texto)
            grupo = grupo if grupo.confianza != "sin_dato" else None
        g = grupo.valor if grupo else ""
        tasa = tasa_para(t_doc, g)
        tit = tit_doc.get(g) if g else None
        if tit is None and None in tit_doc and len(tit_doc) == 1:
            tit = tit_doc[None]
        out.append(Cuerpo(
            denominacion=s.denominacion, anexo=s.anexo,
            libre=validar(libre, texto) if libre.confianza == "verificado" else libre,
            discapacidad=validar(disc, texto),
            grupo=grupo,
            tasa=validar(tasa, texto) if tasa else None,
            titulacion=validar(tit, texto) if tit else None,
            temas=temas(programa_de_seccion(s), version),
            examen=examen(parrafos_examen(s.parrafos), texto, version),
        ))
    return out


# ---------------------------------------------------------------------------------------------
# Lista de cuerpos en la base 1 (modelo de la Administración de Justicia)
# ---------------------------------------------------------------------------------------------
# «1.1 Se convocan procesos selectivos para cubrir por turno libre y sistema selectivo de oposición:
#   – Cuerpo de Gestión Procesal y Administrativa: 725 plazas. ...
#  Del total de estas plazas se reservan para ser cubiertas por el cupo de reserva personas con
#  discapacidad ...: – Cuerpo de Gestión Procesal y Administrativa: 73 plazas. ...»

LISTA_LIBRE_RX = re.compile(r"\bse\s+convocan?\b.*\b(?:turno|acceso|ingreso)\s+libre\b.*:\s*$", re.I)
LISTA_RESERVA_RX = re.compile(r"\bse\s+reserva[n]?\b.*\bdiscapacidad\b.*:\s*$", re.I)
ITEM_CUERPO_RX = re.compile(rf"^[–\-•]\s*(?P<cuerpo>(?:Cuerpos?|Escalas?)\s+[^:]{{3,150}}?)\s*:\s*(?P<num>{NUM})\s+plazas?\.?$", re.I)
ITEM_TASA_RX = re.compile(r"^[–\-•]\s*(?P<cuerpo>[^:]{3,150}?)\s*:\s*(?P<imp>\d{1,3}(?:\.\d{3})*,\d{2})\s*euros", re.I)
TITULACION_CUERPO_RX = re.compile(r"^[a-z]\)\s+Para\s+(?:el|la)\s+(?P<cuerpo>(?:Cuerpo|Escala)\s+[^:]{3,150}?)\s*:", re.I)


def _clave_cuerpo(nombre: str) -> str:
    t = re.sub(r"^(?:Cuerpos?|Escalas?)\s+(?:de\s+(?:la\s+|los\s+|las\s+)?|del\s+)?", "", nombre.strip(), flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" .").lower()


def _lista_tras(parrafos: list[str], i: int) -> list[tuple[str, int, str]]:
    out = []
    for p in parrafos[i + 1:]:
        m = ITEM_CUERPO_RX.match(p.strip())
        if not m:
            break
        n = numero_desde_texto(m.group("num").strip())
        if n is None:
            break
        out.append((m.group("cuerpo").strip(), n, p.strip()))
    return out


def _cupo_de_tablas(tbls: list[Tabla], total: int) -> tuple[int, int, str] | None:
    """(cupo general, reserva, cita) del cuadro «Cupo general | Cupo personas con discapacidad | Total»
    cuyo total coincide."""
    for t in tbls:
        if not t.filas:
            continue
        cab = [c.lower() for c in t.filas[0]]
        if len(cab) < 3 or not any("cupo general" in c or "acceso general" in c for c in cab) or "total" not in cab[-1]:
            continue
        i_gen = next(i for i, c in enumerate(cab) if "general" in c)
        i_dis = next((i for i, c in enumerate(cab) if "discapacidad" in c), None)
        if i_dis is None:
            continue
        for k, fila in enumerate(t.filas[1:], start=1):
            if len(fila) != len(cab) or not fila[0].lower().startswith("total"):
                continue
            try:
                gen, dis, tot = (int(fila[j].replace(".", "")) for j in (i_gen, i_dis, len(cab) - 1))
            except ValueError:
                continue
            if tot == total and gen + dis == tot:
                return gen, dis, " ".join(linea(f) for f in t.filas[:k + 1])
    return None


def cuerpos_de_lista(doc: dict, texto: str, version: str = VERSION) -> list[Cuerpo]:
    """Cuerpos de turno libre enumerados en la base 1, con su reserva de discapacidad, su tasa y su
    titulación. Lista vacía si el documento no sigue ese formato."""
    parrafos = doc["parrafos"]
    libres: list[tuple[str, int, str]] = []
    reservas: dict[str, tuple[int, str]] = {}
    for i, p in enumerate(parrafos[:80]):
        if not libres and LISTA_LIBRE_RX.search(p) and not re.search(r"promoci[oó]n\s+interna", p, re.I):
            libres = _lista_tras(parrafos, i)
        elif libres and LISTA_RESERVA_RX.search(p):
            reservas = {_clave_cuerpo(c): (n, cita) for c, n, cita in _lista_tras(parrafos, i)}
            break
    if not libres:
        return []
    tasas_cuerpo: dict[str, Campo] = {}
    titul: dict[str, Campo] = {}
    for p in parrafos:
        m = ITEM_TASA_RX.match(p.strip())
        if m:
            importe = float(m.group("imp").replace(".", "").replace(",", "."))
            tasas_cuerpo.setdefault(_clave_cuerpo(m.group("cuerpo")),
                                    validar(Campo("tasa", importe, "verificado", p[:m.end()].strip(), version), texto))
        m = TITULACION_CUERPO_RX.match(p.strip())
        if m:
            t = TITULACION_RX.search(p)
            if t and not TITULO_NO_RX.match(t.group("titulo")):
                titul.setdefault(_clave_cuerpo(m.group("cuerpo")), validar(Campo(
                    "titulacion", _limpiar_titulo(t.group("nombre")), "verificado", p[t.start():t.end()].strip(), version), texto))
    out = []
    for nombre, total, cita_total in libres:
        clave = _clave_cuerpo(nombre)
        disc_n, cita_disc = reservas.get(clave, (0, ""))
        if disc_n > total:
            continue
        cupo = _cupo_de_tablas(doc.get("tablas", []), total)
        if cupo and cupo[1] == disc_n:
            libre = validar(Campo("plazas_libre", cupo[0], "verificado", cupo[2], version), texto)
        else:
            libre = Campo("plazas_libre", total - disc_n, "calculado", cita_total, version,
                          [f"{total} plazas de turno libre menos {disc_n} reservadas a personas con discapacidad"])
        disc = validar(Campo("plazas_discapacidad", disc_n, "verificado", cita_disc, version), texto) if disc_n else \
            Campo("plazas_discapacidad", 0, "calculado", "", version, ["sin reserva en el texto"])
        tasa = next((v for k, v in tasas_cuerpo.items() if k == clave or clave.endswith(k) or k.endswith(clave)), None)
        out.append(Cuerpo(
            denominacion=nombre, anexo="", libre=libre, discapacidad=disc, grupo=None,
            tasa=tasa if tasa is not None and tasa.confianza != "sin_dato" else None,
            titulacion=titul.get(clave) if titul.get(clave) and titul[clave].confianza != "sin_dato" else None,
            temas=Campo.vacio("temas", "temario común a varios cuerpos; ver anexo de programas", version),
            examen=Campo.vacio("examen", "ver los anexos de ejercicios de cada cuerpo", version),
        ))
    return out
