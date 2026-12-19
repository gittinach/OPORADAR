"""Catálogo de cuerpos y categorías normalizados.

Sirve para tres cosas: agrupar fichas del mismo tipo de puesto («Auxiliar Administrativo/a»,
«Auxiliar administrativo», «Aux. Administrativo» son lo mismo), deducir el grupo y la
titulación mínima cuando el boletín no los dice (siempre como dato «orientativo») y emparejar
cada ficha con su temario en el contenido patrocinado.

El orden importa: se devuelve la primera entrada cuyo patrón encaja, así que las más
específicas van antes («Técnico/a de Gestión» antes que «Técnico/a»).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .textos import normalizar, sin_tildes

# Titulación mínima por grupo (TREBEP, art. 76 y disposición adicional sexta).
TITULACION_GRUPO = {
    "A1": "Grado universitario",
    "A2": "Grado universitario",
    "B": "Técnico Superior de FP",
    "C1": "Bachiller o Técnico de FP",
    "C2": "Graduado en ESO",
    "AP": "Sin titulación específica",
}

# Sueldo base anual 2026 por grupo: 12 mensualidades + la parte de sueldo de las 2 pagas extra.
# Fuente: Ministerio de Hacienda, «Retribuciones del personal funcionario 2026» (Real
# Decreto-ley 14/2025). Sin trienios ni complementos (destino, específico), que dependen del
# puesto: el sueldo real es mayor. Siempre se muestra como «orientativo».
SUELDO_BASE_2026 = {
    "A1": 18358.98,
    "A2": 16143.90,
    "B": 14395.12,
    "C1": 12364.40,
    "C2": 10480.46,
    "AP": 9604.98,
}
FUENTE_SUELDO = ("https://www.sepg.pap.hacienda.gob.es/sitios/sepg/es-ES/CostesPersonal/EstadisticasInformes/"
                 "Documents/A%c3%91O%202026/Retribuciones%20del%20personal%20funcionario%202026.%20Real%20"
                 "Decreto-ley%2014%202025%2c%20de%202%20de%20diciembre..pdf")

# Complemento de destino 2026, importe mensual por nivel (misma fuente: tabla «Complemento de
# destino», Real Decreto-ley 14/2025). Se cobra 14 veces al año: las 2 pagas extra incluyen una
# mensualidad (la fuente da 16.964,78 €/año para el nivel 30 = 1.211,77 × 14).
COMPLEMENTO_DESTINO_2026 = {
    30: 1211.77, 29: 1086.89, 28: 1041.22, 27: 995.47, 26: 873.38, 25: 774.86, 24: 729.14,
    23: 683.48, 22: 637.73, 21: 592.11, 20: 550.01, 19: 521.94, 18: 493.86, 17: 465.75,
    16: 437.73, 15: 409.59, 14: 381.57, 13: 353.44, 12: 325.35, 11: 297.24, 10: 269.20,
    9: 255.17, 8: 241.09, 7: 227.07, 6: 213.02, 5: 198.97, 4: 177.92, 3: 156.91, 2: 135.84,
    1: 114.81,
}
PAGAS_DESTINO = 14

# Nivel mínimo del intervalo de cada grupo (Real Decreto 364/1995, art. 71: grupo A 20-30, B 16-26,
# C 11-22, D 9-18, E 7-14; hoy A1, A2, C1, C2 y agrupaciones profesionales, TREBEP disp. trans. 3.ª).
# El grupo B del TREBEP no tiene intervalo en esa norma: sin salario aproximado.
NIVEL_MINIMO = {"A1": 20, "A2": 16, "C1": 11, "C2": 9, "AP": 7}
FUENTE_NIVELES = "https://www.boe.es/buscar/act.php?id=BOE-A-1995-8729#a71"


def salario_orientativo(grupo: str) -> dict | None:
    """Salario bruto anual mínimo aproximado de un funcionario de carrera recién ingresado.

    Sueldo base (12 mensualidades + sueldo de las 2 pagas extra) + complemento de destino del nivel
    más bajo de su grupo, 14 veces. Sin complemento específico (depende de cada puesto y suele ser
    la parte mayor), ni trienios, ni productividad: el salario real es mayor. Cuantías del Estado;
    una comunidad autónoma puede pagar otro complemento de destino.
    """
    nivel = NIVEL_MINIMO.get(grupo)
    if nivel is None or grupo not in SUELDO_BASE_2026:
        return None
    sueldo = SUELDO_BASE_2026[grupo]
    destino = round(COMPLEMENTO_DESTINO_2026[nivel] * PAGAS_DESTINO, 2)
    return {"valor": round(sueldo + destino, 2), "sueldo": sueldo, "destino": destino, "nivel": nivel,
            "grupo": grupo, "confianza": "orientativo", "url": FUENTE_SUELDO, "url_niveles": FUENTE_NIVELES}


@dataclass(frozen=True)
class Cuerpo:
    clave: str
    nombre: str
    grupo: str          # grupo habitual; '' si depende de la convocatoria
    area: str           # Administración general, Justicia, Seguridad, Sanidad, Educación, Técnico, Oficios


_C = Cuerpo
# (patrón sobre el texto normalizado y sin tildes, cuerpo)
CATALOGO: list[tuple[str, Cuerpo]] = [
    # Justicia
    (r"letrad[oa]s? de la administracion de justicia", _C("letrado-justicia", "Letrado/a de la Administración de Justicia", "A1", "Justicia")),
    (r"gestion procesal", _C("gestion-procesal", "Gestión Procesal y Administrativa", "A2", "Justicia")),
    (r"tramitacion procesal", _C("tramitacion-procesal", "Tramitación Procesal y Administrativa", "C1", "Justicia")),
    (r"auxilio judicial", _C("auxilio-judicial", "Auxilio Judicial", "C2", "Justicia")),
    (r"carrera judicial|carrera fiscal|jueces y fiscales", _C("judicatura", "Carreras Judicial y Fiscal", "A1", "Justicia")),
    (r"medicos? forenses?", _C("medico-forense", "Médico/a Forense", "A1", "Justicia")),
    # Administración General del Estado
    (r"administradores? civiles", _C("tac", "Técnicos Superiores Administradores Civiles del Estado", "A1", "Administración general")),
    (r"cuerpo de gestion de la administracion civil", _C("gestion-age", "Gestión de la Administración Civil del Estado", "A2", "Administración general")),
    (r"cuerpo general administrativo", _C("administrativo-age", "Cuerpo General Administrativo del Estado", "C1", "Administración general")),
    (r"cuerpo general auxiliar", _C("auxiliar-age", "Cuerpo General Auxiliar del Estado", "C2", "Administración general")),
    (r"agentes? de la hacienda|agentes? tributari", _C("agente-hacienda", "Agente de la Hacienda Pública", "C1", "Administración general")),
    (r"inspector(?:es|a)? de hacienda", _C("inspector-hacienda", "Inspector/a de Hacienda", "A1", "Administración general")),
    # Administración general (local y autonómica)
    (r"titulad[oa]s?(?:/a)?(?:/as)? superior", _C("titulado-superior", "Titulado/a Superior", "A1", "Técnico")),
    (r"titulad[oa]s?(?:/a)?(?:/as)? (?:de grado )?medi[oa]", _C("titulado-medio", "Titulado/a Medio/a", "A2", "Técnico")),
    (r"tecnic[oa](?:/a)? de administracion general", _C("tag", "Técnico/a de Administración General", "A1", "Administración general")),
    (r"tecnic[oa](?:/a)? de gestion", _C("tecnico-gestion", "Técnico/a de Gestión", "A2", "Administración general")),
    (r"\baux(?:iliar)?(?:es)?\.?(?:\s+de)?\s+administra(?:tiv|cion general)", _C("auxiliar-administrativo", "Auxiliar Administrativo/a", "C2", "Administración general")),
    (r"\badministrativ[oa]s?(?:/a)?\b", _C("administrativo", "Administrativo/a", "C1", "Administración general")),
    (r"subaltern|ordenanza|conserje|bedel", _C("subalterno", "Subalterno/a, Ordenanza o Conserje", "AP", "Administración general")),
    # Seguridad y emergencias
    (r"inspector(?:/a)? de (?:la )?policia local", _C("inspector-policia-local", "Inspector/a de Policía Local", "A2", "Seguridad")),
    (r"(?:agente|policia)s?(?:/a)? (?:de (?:la )?)?policia local|^policia local", _C("policia-local", "Agente de Policía Local", "C1", "Seguridad")),
    (r"bomber[oa]", _C("bombero", "Bombero/a", "C1", "Seguridad")),
    (r"policia nacional|escala basica", _C("policia-nacional", "Policía Nacional", "C1", "Seguridad")),
    (r"guardia civil", _C("guardia-civil", "Guardia Civil", "C1", "Seguridad")),
    # Educación
    (r"catedratic", _C("catedratico", "Catedráticos/as", "A1", "Educación")),
    (r"profesor(?:es|a)? de ensenanza secundaria", _C("profesor-secundaria", "Profesorado de Enseñanza Secundaria", "A1", "Educación")),
    (r"escuelas? oficiales? de idiomas", _C("profesor-eoi", "Profesorado de Escuelas Oficiales de Idiomas", "A1", "Educación")),
    (r"\bmaestr[oa]s?\b", _C("maestro", "Maestros/as", "A2", "Educación")),
    (r"educador(?:a)?(?:/a)? social", _C("educador-social", "Educador/a Social", "A2", "Educación")),
    # Sanidad y servicios sociales
    (r"tecnic[oa]s?(?:/a)? (?:en )?cuidados (?:auxiliares )?de enfermeria|\btcae\b", _C("tcae", "Técnico/a en Cuidados Auxiliares de Enfermería", "C2", "Sanidad")),
    (r"enfermer", _C("enfermeria", "Enfermero/a", "A2", "Sanidad")),
    (r"fisioterapeut", _C("fisioterapeuta", "Fisioterapeuta", "A2", "Sanidad")),
    (r"celador", _C("celador", "Celador/a", "AP", "Sanidad")),
    (r"\bmedic[oa]", _C("medico", "Médico/a", "A1", "Sanidad")),
    (r"psicolog", _C("psicologo", "Psicólogo/a", "A1", "Sanidad")),
    (r"trabajador(?:a)?(?:/a)? social", _C("trabajador-social", "Trabajador/a Social", "A2", "Servicios sociales")),
    # Técnicos
    (r"tecnic[oa](?:/a)? medi[oa]", _C("tecnico-medio", "Técnico/a Medio/a", "A2", "Técnico")),
    (r"tecnic[oa](?:/a)? auxiliar", _C("tecnico-auxiliar", "Técnico/a Auxiliar", "C1", "Técnico")),
    (r"arquitect[oa]s?(?:/a)?(?:/as)? tecnic|aparejador", _C("arquitecto-tecnico", "Arquitecto/a Técnico/a", "A2", "Técnico")),
    (r"arquitect", _C("arquitecto", "Arquitecto/a", "A1", "Técnico")),
    (r"ingenier[oa]s?(?:/a)?(?:/as)? tecnic|ingenier[oa]s?(?:/a)? de obras publicas", _C("ingeniero-tecnico", "Ingeniero/a Técnico/a", "A2", "Técnico")),
    (r"ingenier", _C("ingeniero", "Ingeniero/a", "A1", "Técnico")),
    (r"auxiliar(?:es)? tecnic[oa]s?(?:/a)? (?:de )?informatic", _C("auxiliar-tecnico-informatica", "Auxiliar Técnico/a de Informática", "C1", "Técnico")),
    (r"graduad[oa](?:/a)? social", _C("graduado-social", "Graduado/a Social", "A2", "Administración general")),
    (r"auxiliar(?:es)? de bibliotec", _C("auxiliar-biblioteca", "Auxiliar de Biblioteca", "C2", "Cultura")),
    (r"gerocultor", _C("gerocultor", "Gerocultor/a", "C2", "Servicios sociales")),
    (r"oficial(?:a)?(?:/a)?(?:/oficiala)? (?:de )?(?:obras?|mantenimiento|electricidad|electricista|fontaner|albanil|"
     r"carpinter|pintor|jardiner|cerrajer|mecanic)", _C("oficial-oficios", "Oficial/a de Oficios", "C2", "Oficios")),
    (r"informatic|sistemas y tecnologias de la informacion|\btic\b", _C("informatica", "Informática y TIC", "", "Técnico")),
    (r"\bmonitor", _C("monitor", "Monitor/a", "", "Cultura y deporte")),
    (r"bibliotec|archiv", _C("bibliotecas", "Bibliotecas y Archivos", "", "Cultura")),
    # Oficios
    (r"oficial(?:a)?(?:/a)?(?:/oficiala)? (?:de )?(?:primera|segunda|tercera|1|2|3)|oficial(?:a)? de oficios", _C("oficial-oficios", "Oficial/a de Oficios", "C2", "Oficios")),
    (r"\bpeon|operari", _C("peon", "Peón u Operario/a", "AP", "Oficios")),
    (r"conductor", _C("conductor", "Conductor/a", "C2", "Oficios")),
    (r"limpiador", _C("limpieza", "Limpiador/a", "AP", "Oficios")),
]

_COMPILADO = [(re.compile(p), c) for p, c in CATALOGO]


def cuerpo_de(denominacion: str) -> Cuerpo | None:
    """El cuerpo del catálogo que corresponde a una denominación del boletín, o None."""
    t = sin_tildes(normalizar(denominacion))
    for rx, cuerpo in _COMPILADO:
        if rx.search(t):
            return cuerpo
    return None


def titulacion_orientativa(grupo: str) -> str:
    return TITULACION_GRUPO.get(grupo, "")


def sueldo_base_orientativo(grupo: str) -> float | None:
    """Sueldo base anual del grupo en 2026 (sin complementos), o None si no se conoce el grupo."""
    return SUELDO_BASE_2026.get(grupo)


# Mínimo de temas para el ingreso como funcionario de la Administración local (RD 896/1991, art. 8.3:
# grupos A, B, C, D y E de entonces, hoy A1, A2, C1, C2 y agrupaciones profesionales).
TEMAS_MINIMOS_LOCAL = {"A1": 90, "A2": 60, "C1": 40, "C2": 20, "AP": 10}
FUENTE_TEMAS_MINIMOS = "https://www.boe.es/buscar/act.php?id=BOE-A-1991-15126"
