"""Recolector diario: lee la sección II.B del BOE y mantiene el registro de procesos selectivos.

    python -m motor.diario                      # últimos 3 días (lo normal cada mañana)
    python -m motor.diario --dias 45            # carga inicial
    python -m motor.diario --desde 2026-09-01 --hasta 2026-10-31

Por cada disposición del sumario:
- si ya está en el registro (o ya se descartó), no se vuelve a descargar;
- si es una convocatoria abierta, crea su ficha (proceso, puestos y campos con su cita);
- si es un acto posterior (corrección, ampliación, modificación) de una ficha que ya existe, se
  enlaza a esa ficha, se guarda el plazo nuevo si lo trae y se deja aviso en la cola de revisión:
  una oposición es una sola ficha aunque el BOE publique varias veces sobre ella;
- en otro caso se anota como descartada con su motivo.

Después exporta las fichas a JSON para la web (motor/exportar.py).
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime
import os
import re
import sys
from typing import Callable

from . import catalogo, exportar, historico, registro, textos
from .citas import Campo
from .extractores import boe, posteriores

sync_boe = boe.sync_boe

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRO = os.path.join(RAIZ, "datos", "registro.sqlite")

PAPEL_POR_PALABRA = (
    (r"corrige", "correccion"),
    (r"ampl[ií]a", "ampliacion"),
    (r"modifica|rectifica|sustituye", "correccion"),
    (r"anula|deja sin efecto|suspende", "otro"),
)

DESCARTADO_SQL = """
CREATE TABLE IF NOT EXISTS descartado (
    referencia  TEXT PRIMARY KEY,
    fecha_pub   TEXT NOT NULL,
    titulo      TEXT NOT NULL DEFAULT '',
    motivo      TEXT NOT NULL
);
"""

# Disposiciones leídas antes de que el BOE publicara su análisis: se vuelven a leer en las siguientes
# ejecuciones hasta que lo trae (o pasan DIAS_PROVISIONAL días).
PROVISIONAL_SQL = """
CREATE TABLE IF NOT EXISTS provisional (
    referencia  TEXT PRIMARY KEY,
    fecha_pub   TEXT NOT NULL
);
"""
DIAS_PROVISIONAL = 10

GRUPO_RX = re.compile(r"\b(?:sub)?grupo\s+(?:profesional\s+)?(A1|A2|B|C1|C2|AP|E)\b", re.I)
JUSTICIA_RX = re.compile(r"administraci[oó]n\s+de\s+justicia|poder\s+judicial|carrera\s+(?:judicial|fiscal)|"
                         r"letrad[oa]s?\s+de\s+la\s+administraci[oó]n\s+de\s+justicia|gesti[oó]n\s+procesal|"
                         r"tramitaci[oó]n\s+procesal|auxilio\s+judicial|m[eé]dic[oa]s?\s+forenses?|"
                         r"instituto\s+nacional\s+de\s+toxicolog[ií]a", re.I)


def abrir(ruta: str = REGISTRO):
    if ruta != ":memory:":
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
    conn = registro.abrir(ruta)
    conn.executescript(DESCARTADO_SQL)
    conn.executescript(PROVISIONAL_SQL)
    return conn


def ya_visto(conn, referencia: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM documento WHERE fuente='BOE' AND referencia=?", (referencia,)).fetchone()
                or conn.execute("SELECT 1 FROM descartado WHERE referencia=?", (referencia,)).fetchone())


def ambito(doc: dict) -> str:
    texto = f"{doc['titulo']} {doc['departamento']}"
    if JUSTICIA_RX.search(texto):
        return "Justicia"
    if doc["origen"] == "Local" or re.search(r"administraci[oó]n\s+local", doc["departamento"], re.I):
        return "Local"
    if re.search(r"\buniversi(?:dad|tat|dade)\b", texto, re.I):
        return "Universidades"
    if doc["origen"] == "Autonómico" or re.search(r"comunidad\s+aut[oó]noma", doc["departamento"], re.I):
        return "Autonómico"
    return "Estatal"


FECHA_EN_ENTIDAD_RX = re.compile(r"^\d{1,2}\s+de\s+[a-záéíóú]+(?:\s+de\s+\d{4})?,\s+(?:de\s+la|de\s+los|de\s+las|del|de)\s+", re.I)
SOLO_FECHA_RX = re.compile(r"\d{1,2}\s+de\s+[a-záéíóú]+(?:\s+de\s+\d{4})?", re.I)
# Actos posteriores dirigidos a quienes ya aprobaron (oferta de destinos, petición de plazas): su
# «plazo de solicitud» es para elegir destino, no para inscribirse.
SOLO_APROBADOS_RX = re.compile(r"(?:se\s+ofrecen|ofert\w*)\s+(?:a\s+)?(?:las\s+personas|los\s+aspirantes)?[^.]{0,60}"
                               r"(?:aprobad|superado)|personas\s+aprobadas|aspirantes\s+aprobados|"
                               r"adjudicaci[oó]n\s+de\s+destinos|petici[oó]n\s+de\s+destinos|oferta\s+de\s+(?:plazas|destinos)", re.I)


def abre_inscripcion(doc: dict) -> bool:
    """El acto posterior puede abrir un plazo de inscripción (ampliación, corrección, reapertura).
    No lo abre si se dirige a quienes ya han aprobado (oferta o adjudicación de destinos)."""
    return not SOLO_APROBADOS_RX.search(doc["titulo"])


ORGANO_GENERICO_RX = re.compile(r"^(?:Subsecretar[ií]a|Secretar[ií]a\s+(?:de\s+Estado|General)|Direcci[oó]n\s+General|Presidencia|"
                                r"Jefatura|Delegaci[oó]n|Direcci[oó]n)\b", re.I)


def organismo_y_lugar(doc: dict) -> tuple[str, str, str]:
    """(organismo, provincia, ccaa) a partir del título y de las notas sobre las bases."""
    ent = sync_boe.parse_entidad(doc["titulo"])
    # «Resolución 400/38493/2026, de 4 de diciembre, de la Subsecretaría, ...»: la fecha no es el organismo.
    ent["entidad"] = FECHA_EN_ENTIDAD_RX.sub("", ent["entidad"])
    # «Orden PJC/64/2024, de 25 de enero, por la que se convocan...»: sin órgano tras la fecha.
    if SOLO_FECHA_RX.fullmatch(ent["entidad"].strip(" ,.")):
        ent["entidad"] = ""
    organismo = ent["entidad"] or doc["departamento"]
    # «Subsecretaría» a secas no dice de qué ministerio: se antepone el departamento del BOE.
    dep = doc["departamento"].strip()
    if ORGANO_GENERICO_RX.match(organismo) and dep and dep.lower() not in organismo.lower() \
            and not re.search(r"administraci[oó]n\s+local|comunidad|universidades", dep, re.I):
        if dep.isupper():
            dep = " ".join(w if w in ("de", "del", "la", "las", "los", "y", "e", "para", "el") and i else w.capitalize()
                           for i, w in enumerate(dep.lower().split()))
        organismo = f"{dep}. {organismo}"
    if ent["parentesis"] and ent["entidad"]:
        organismo = f"{ent['entidad']} ({ent['parentesis']})"
    bases = sync_boe.parse_bases(doc["notas"], doc["parrafos"])
    provincia, ccaa, _ = sync_boe.detect_geo_local(doc["titulo"], ent, bases)
    if not ccaa and doc["origen"] == "Autonómico":
        ccaa = sync_boe.ccaa_from_text(f"{doc['departamento']} {doc['titulo']}")
    return organismo, provincia, ccaa


def nombre_de(res: boe.Resultado, doc: dict) -> str:
    if len(res.puestos) == 1:
        return res.puestos[0].denominacion
    if res.puestos:
        return f"{res.puestos[0].denominacion} y {len(res.puestos) - 1} más"
    return sync_boe.puesto_desde_titulo(doc["titulo"]) or "Convocatoria"


def grupo_de(denominacion: str, texto: str, un_solo_puesto: bool, parrafo: str = "") -> tuple[str, str]:
    """(grupo, cita). El grupo explícito del boletín manda (con cita); si no, el del catálogo y, en
    la Administración local, el que corresponde a su escala, subescala y clase (sin cita: orientativo)."""
    if un_solo_puesto:
        m = GRUPO_RX.search(texto)
        if m:
            g = m.group(1).upper()
            return ("AP" if g == "E" else g), m.group(0)
    c = catalogo.cuerpo_de(denominacion)
    if c and c.grupo:
        return c.grupo, ""
    if parrafo:
        e = sync_boe.parse_escala(parrafo)
        g, _ = sync_boe.grupo_por_escala(e["escala"], e["subescala"], e["clase"], denominacion)
        if g in catalogo.TITULACION_GRUPO:
            return g, ""
    return "", ""


TASA_RX = re.compile(r"(?:derechos?\s+de\s+(?:examen|participaci[oó]n)|drets?\s+d[’']\s*examen|dereitos?\s+de\s+exame|\btasa\b|\btaxas?\b)"
                     r"[^.]{0,160}?(\d{1,3}(?:\.\d{3})*,\d{2}|\d{1,3}\.\d{2}(?=\s*(?:euros|€))|\d{1,3}(?:,\d{2})?)\.?\s*(?:euros|€)",
                     re.I)
# Las bases hablan de la tasa aunque no den importe («Acreditar el pagament dels drets d'examen»).
# Ancha a propósito: decir «las bases no la mencionan» cuando sí lo hacen es peor que callar.
MENCIONA_TASA_RX = re.compile(r"derechos?\s+de\s+(?:examen|participaci[oó]n|inscripci[oó]n)|drets?\s+d[’']\s*(?:examen|inscripci[oó])"
                              r"|\btasas?\b|\btax(?:as?|es)\b|dereitos?\s+de\s+exame|precio\s+p[uú]blico|justificante\s+de(?:l)?\s+(?:pago|ingreso|abono)", re.I)


def extraer_tasa(texto: str) -> Campo:
    """Tasa de examen solo si el documento da un único importe; si da varios (por grupo, reducciones), sin dato."""
    hallazgos = list(TASA_RX.finditer(texto))
    importes = {textos.euros_desde_texto(m.group(0)) for m in hallazgos} - {None}
    if len(importes) != 1:
        motivo = "no aparece en el BOE" if not importes else "varios importes; ver bases"
        return Campo.vacio("tasa", motivo, boe.VERSION)
    m = hallazgos[0]
    return Campo("tasa", importes.pop(), "verificado", m.group(0), boe.VERSION)


def puesto_unico(res: boe.Resultado, doc: dict) -> boe.Puesto | None:
    """Para anuncios sin párrafos de plantilla (Estado, universidades) que convocan un solo cuerpo o
    escala: un puesto con el nombre del título, para poder darle grupo, titulación y sueldo. Solo si
    el resumen no reparte plazas entre varias categorías y el texto no habla de grupos distintos."""
    denom = exportar.nombre_desde_titulo(doc["titulo"])
    if denom == "Proceso selectivo" or re.search(r"docente|cuerpos\b", denom, re.I):
        return None
    notas = " ".join(n for n in doc["notas"] if not boe.NOTA_BASES_RX.match(n))
    if len(re.findall(r"\bplazas?\b", notas, re.I)) > 1 and not re.search(r"turno\s+libre", notas, re.I):
        return None
    if len(re.findall(r"turno\s+libre", notas, re.I)) > 1:
        return None
    texto = "\n".join([doc["titulo"], *doc["notas"], *doc["parrafos"]])
    grupos = {m.group(1).upper() for m in GRUPO_RX.finditer(texto)}
    if len(grupos) > 1:
        return None
    libre = res.plazas_libre if res.plazas_libre is not None else Campo.vacio("plazas_libre", "sin dato", boe.VERSION)
    disc = res.plazas_discapacidad or Campo.vacio("plazas_discapacidad", "no aparece en el resumen", boe.VERSION)
    return boe.Puesto(denom, boe.regimen_de_texto(doc["titulo"]), libre, disc)


def guardar_nuevo(conn, res: boe.Resultado, doc: dict, url: str) -> int:
    """Crea la ficha de una convocatoria. Si el documento convoca varios cuerpos, cada uno en su
    anexo, crea una ficha por cuerpo (una oposición = una ficha) y devuelve la primera."""
    organismo, provincia, ccaa = organismo_y_lugar(doc)
    if res.por_cuerpo:
        pids = []
        for p in res.puestos:
            sub = dataclasses.replace(res, puestos=[p], plazas_libre=p.libre, revision=list(res.revision))
            pids.append(_guardar_proceso(conn, sub, doc, url, organismo, provincia, ccaa, p.denominacion))
        return pids[0]
    if not res.puestos:
        unico = puesto_unico(res, doc)
        if unico:
            res.puestos.append(unico)
    return _guardar_proceso(conn, res, doc, url, organismo, provincia, ccaa, nombre_de(res, doc))


def regimen_del_proceso(res: boe.Resultado, doc: dict) -> str:
    """Tipo de personal de la ficha: el de sus puestos si todos coinciden; si no hay puestos, el del
    título. Vacío si el anuncio mezcla funcionarios y laborales (cada puesto lleva el suyo)."""
    regs = {p.regimen for p in res.puestos}
    if len(regs) == 1:
        return regs.pop()
    if not res.puestos:
        return boe.regimen_de_texto(doc["titulo"])
    return ""


def _guardar_proceso(conn, res: boe.Resultado, doc: dict, url: str, organismo: str, provincia: str,
                     ccaa: str, nombre: str) -> int:
    pid = registro.guardar_extraccion(conn, res, organismo, ambito(doc), nombre)
    conn.execute("UPDATE proceso SET provincia=?, ccaa=?, regimen=? WHERE id=?",
                 (provincia, ccaa, regimen_del_proceso(res, doc), pid))
    conn.execute("UPDATE documento SET titulo=?, url=? WHERE fuente='BOE' AND referencia=?",
                 (doc["titulo"], url, res.referencia))
    doc_id = conn.execute("SELECT id FROM documento WHERE fuente='BOE' AND referencia=?",
                          (res.referencia,)).fetchone()["id"]
    texto = res.texto
    extras = res.extras or {}
    tasas_doc = {k: v for k, v in extras.get("tasas", {}).items() if v.confianza != "sin_dato"}
    tit_doc = {k: v for k, v in extras.get("titulaciones", {}).items() if v.confianza != "sin_dato"}
    por_denom = {p.denominacion: p for p in res.puestos}
    un_puesto = len(res.puestos) == 1
    grupos = []
    for fila in conn.execute("SELECT id, denominacion FROM puesto WHERE proceso_id=?", (pid,)).fetchall():
        p = por_denom.get(fila["denominacion"])
        extra = p.extra if p else {}
        g_campo = extra.get("grupo")
        if g_campo is not None and g_campo.confianza == "verificado":
            grupo, cita = g_campo.valor, g_campo.cita
        else:
            grupo, cita = grupo_de(fila["denominacion"], texto, un_puesto, p.libre.cita if p else "")
        grupos.append(grupo)
        cuerpo = catalogo.cuerpo_de(fila["denominacion"])
        conn.execute("UPDATE puesto SET grupo=?, cuerpo=? WHERE id=?",
                     (grupo, cuerpo.clave if cuerpo else "", fila["id"]))
        if grupo:
            conf = "verificado" if cita else "orientativo"
            registro.guardar_campo(conn, pid, Campo("grupo", grupo, conf, cita, g_campo.extractor if g_campo else boe.VERSION),
                                   doc_id if cita else None, fila["id"])
        # Titulación literal del BOE si se sabe a qué puesto corresponde; si no, la mínima del grupo.
        tit = extra.get("titulacion")
        if tit is None and un_puesto:
            tit = tit_doc.get(grupo) if grupo in tit_doc else (tit_doc.get(None) if len(tit_doc) == 1 else None)
        if tit is not None and tit.confianza == "verificado":
            registro.guardar_campo(conn, pid, tit, doc_id, fila["id"])
        elif grupo:
            orient = catalogo.titulacion_orientativa(grupo)
            if orient:
                registro.guardar_campo(conn, pid, Campo("titulacion", orient, "orientativo", "", "catalogo@1"),
                                       None, fila["id"])
        if grupo:
            sueldo = catalogo.sueldo_base_orientativo(grupo)
            if sueldo:
                registro.guardar_campo(conn, pid, Campo("sueldo", sueldo, "orientativo", "", "catalogo@1"),
                                       None, fila["id"])
    # Tasa: la del cuerpo; si no, la del documento cuando no hay duda de a qué puesto se aplica
    # (un único importe general, o el del subgrupo del único puesto); si no, la regla antigua.
    p0 = res.puestos[0] if un_puesto else None
    tasa = p0.extra.get("tasa") if p0 else None
    if tasa is None and len(res.puestos) <= 1:
        tasa = boe.estado.tasa_para(tasas_doc, grupos[0] if grupos else "")
    if tasa is None and len(tasas_doc) == 1 and None in tasas_doc:
        tasa = tasas_doc[None]
    if (tasa is None or tasa.confianza != "verificado") and any(k is not None for k in tasas_doc):
        # El BOE fija la tasa por subgrupo y no se sabe el de este puesto (o hay varios).
        tasa = Campo.vacio("tasa", "importe distinto según el subgrupo; ver bases", boe.VERSION)
    elif tasa is None or tasa.confianza != "verificado":
        tasa = extraer_tasa(texto)
    registro.guardar_campo(conn, pid, tasa, doc_id if tasa.confianza == "verificado" else None)
    # Temas y examen: los del cuerpo, o los del documento si convoca un solo puesto y una sola tasa
    # (las convocatorias de varias categorías describen un examen para cada una).
    un_proceso = len(res.puestos) <= 1 and len(tasas_doc) <= 1
    for nombre in ("temas", "examen"):
        c = p0.extra.get(nombre) if p0 and nombre in p0.extra else (extras.get(nombre) if un_proceso else None)
        if c is not None and c.confianza != "sin_dato":
            registro.guardar_campo(conn, pid, c, doc_id)
    insc = extras.get("inscripcion")
    if insc is not None and insc.confianza == "verificado":
        registro.guardar_campo(conn, pid, insc, doc_id)
    return pid


def enlazar_posterior(conn, res: boe.Resultado, doc: dict, url: str) -> int | None:
    """Engancha una corrección o ampliación a la ficha que modifica. None si esa ficha no existe."""
    refs = [a["referencia"] for a in doc["anteriores"] if a["referencia"]]
    pids: list[int] = []
    for ref in refs:
        pids = [f["proceso_id"] for f in conn.execute(
            "SELECT DISTINCT a.proceso_id FROM anuncio a JOIN documento d ON d.id=a.documento_id "
            "WHERE d.fuente='BOE' AND d.referencia=? ORDER BY a.proceso_id", (ref,))]
        if pids:
            break
    if not pids:
        return None
    # Una convocatoria de varios cuerpos tiene una ficha por cuerpo: el acto posterior va a todas.
    for pid in pids[1:]:
        _enlazar_a(conn, pid, res, doc, url)
    return _enlazar_a(conn, pids[0], res, doc, url)


def _enlazar_a(conn, pid: int, res: boe.Resultado, doc: dict, url: str) -> int:
    palabras = " ".join(a["palabra"] for a in doc["anteriores"]).lower()
    papel = next((p for rx, p in PAPEL_POR_PALABRA if re.search(rx, palabras)), "otro")
    # Listas de admitidos, fechas de examen y aprobados siguen el proceso: no son correcciones.
    tipo = posteriores.tipo(doc["titulo"])
    if posteriores.fecha_examen(doc, res.fecha_pub).confianza == "verificado":
        papel = "fechas_examen"
    elif tipo in ("admitidos", "fecha_examen"):
        papel = "listas"
    elif tipo == "aprobados":
        papel = "nombramiento"
    doc_id = registro.guardar_documento(conn, "BOE", res.referencia, res.fecha_pub.isoformat(), res.texto,
                                        titulo=doc["titulo"], url=url)
    conn.execute("INSERT OR IGNORE INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,?)",
                 (pid, doc_id, papel))
    # Una ampliación o corrección puede abrir un plazo nuevo: si lo trae, pasa a ser el vigente.
    if not abre_inscripcion(doc):
        papel = "nombramiento" if papel == "otro" else papel
        res.plazo = None
    else:
        boe.extraer_plazo(doc, res)
    if res.plazo is not None and res.plazo.confianza != "sin_dato":
        registro.guardar_campo(conn, pid, res.plazo, doc_id)
        if res.fecha_limite is not None:
            registro.guardar_campo(conn, pid, res.fecha_limite, doc_id if res.fecha_limite.cita else None)
    if papel in ("correccion", "ampliacion", "otro"):
        conn.execute("INSERT INTO revision (proceso_id, documento_id, motivo, detalle) VALUES (?,?,?,?)",
                     (pid, doc_id, f"acto posterior: {papel}", doc["titulo"][:300]))
    conn.execute("UPDATE proceso SET actualizado=datetime('now') WHERE id=?", (pid,))
    return pid


def recuperar_original(conn, doc: dict, res: boe.Resultado, descargar: Callable[[str], str]) -> bool:
    """Un anuncio que reabre el plazo de una convocatoria que no está en el registro (se publicó antes
    del periodo que se lee): se descarga la convocatoria original y se crea su ficha, para que el plazo
    nuevo tenga a qué engancharse. Solo si el anuncio trae un plazo: una corrección sin plazo nuevo de
    una convocatoria ya cerrada no abre nada."""
    if not abre_inscripcion(doc):
        return False
    prueba = dataclasses.replace(res, revision=list(res.revision))
    boe.extraer_plazo(doc, prueba)
    if prueba.plazo is None or prueba.plazo.confianza == "sin_dato":
        return False
    for a in doc["anteriores"]:
        ref = a["referencia"]
        if not re.fullmatch(r"BOE-A-\d{4}-\d+", ref or "") or ya_visto(conn, ref):
            continue
        try:
            raw = descargar(sync_boe.detail_url(ref))
            res0, doc0 = boe.extraer(raw), boe.leer(raw)
        except Exception as exc:  # noqa: BLE001 - sin el original el anuncio se descarta como antes
            print(f"[{ref}] original de {res.referencia}: {exc}")
            continue
        if not res0.abierta:
            conn.execute("INSERT OR REPLACE INTO descartado (referencia, fecha_pub, titulo, motivo) VALUES (?,?,?,?)",
                         (ref, res0.fecha_pub.isoformat(), doc0["titulo"], res0.motivo))
            continue
        guardar_nuevo(conn, res0, doc0, f"https://www.boe.es/diario_boe/txt.php?id={ref}")
        return True
    return False


def procesar(conn, raw_xml: str, url: str = "", hist=None,
             descargar: Callable[[str], str] | None = None, hoy: datetime.date | None = None) -> tuple[str, str]:
    """Procesa una disposición. Devuelve (resultado, referencia): nuevo, posterior o descartado.
    Si se da el histórico, la disposición se anota también allí (convocatorias y fechas de examen).
    Con `descargar`, si un anuncio reabre el plazo de una convocatoria que no está en el registro,
    se trae la convocatoria original."""
    res = boe.extraer(raw_xml)
    doc = boe.leer(raw_xml)
    if hist is not None:
        try:
            historico.anotar(hist, raw_xml, doc, res)
        except Exception as exc:  # noqa: BLE001 - el histórico es un complemento
            print(f"[{res.referencia}] histórico: {exc!r}")
    if doc.get("sin_analisis") and ((hoy or datetime.date.today()) - res.fecha_pub).days <= DIAS_PROVISIONAL:
        conn.execute("INSERT OR IGNORE INTO provisional (referencia, fecha_pub) VALUES (?,?)",
                     (res.referencia, res.fecha_pub.isoformat()))
    if res.abierta:
        guardar_nuevo(conn, res, doc, url)
        return "nuevo", res.referencia
    if doc["anteriores"]:
        if enlazar_posterior(conn, res, doc, url):
            return "posterior", res.referencia
        if descargar is not None and recuperar_original(conn, doc, res, descargar) \
                and enlazar_posterior(conn, res, doc, url):
            return "posterior", res.referencia
    motivo = res.motivo if not doc["anteriores"] else f"{res.motivo}; la ficha original no está en el registro"
    conn.execute("INSERT OR REPLACE INTO descartado (referencia, fecha_pub, titulo, motivo) VALUES (?,?,?,?)",
                 (res.referencia, res.fecha_pub.isoformat(), doc["titulo"], motivo))
    return "descartado", res.referencia


def olvidar(conn, referencia: str) -> list[str]:
    """Quita del registro todo lo que salió de una disposición (sus fichas, los datos que dio a otras
    fichas y su descarte) para poder leerla de nuevo. Devuelve las direcciones de las fichas quitadas."""
    slugs: list[str] = []
    for d in [r["id"] for r in conn.execute("SELECT id FROM documento WHERE fuente='BOE' AND referencia=?", (referencia,))]:
        for p in conn.execute("SELECT p.id, p.slug FROM proceso p JOIN anuncio a ON a.proceso_id=p.id "
                              "WHERE a.documento_id=? AND a.papel IN ('extracto','convocatoria') ORDER BY p.id", (d,)).fetchall():
            slugs.append(p["slug"])
            conn.execute("DELETE FROM proceso WHERE id=?", (p["id"],))
        for tabla in ("campo", "revision", "anuncio"):
            conn.execute(f"DELETE FROM {tabla} WHERE documento_id=?", (d,))
        conn.execute("DELETE FROM documento WHERE id=?", (d,))
    conn.execute("DELETE FROM descartado WHERE referencia=?", (referencia,))
    return slugs


def revisar_provisionales(conn, descargar: Callable[[str], str] = sync_boe.fetch_url, hist=None,
                          hoy: datetime.date | None = None) -> int:
    """Vuelve a leer las disposiciones que se guardaron sin el análisis del BOE. Si ya lo traen, se
    rehace su ficha (conservando su dirección) con las plazas del resumen y enganchada a la
    convocatoria que corrige, si es el caso. Devuelve cuántas se han rehecho."""
    hoy = hoy or datetime.date.today()
    rehechas = 0
    for r in conn.execute("SELECT referencia, fecha_pub FROM provisional ORDER BY fecha_pub, referencia").fetchall():
        ref = r["referencia"]
        caduca = (hoy - datetime.date.fromisoformat(r["fecha_pub"])).days > DIAS_PROVISIONAL
        try:
            raw = descargar(sync_boe.detail_url(ref))
            pendiente = boe.leer(raw)["sin_analisis"]
        except Exception as exc:  # noqa: BLE001 - se reintenta en la siguiente ejecución
            print(f"[{ref}] relectura: {exc}")
            if caduca:
                conn.execute("DELETE FROM provisional WHERE referencia=?", (ref,))
            continue
        if pendiente:
            if caduca:
                conn.execute("DELETE FROM provisional WHERE referencia=?", (ref,))
            continue
        antiguas = olvidar(conn, ref)
        conn.execute("DELETE FROM provisional WHERE referencia=?", (ref,))
        procesar(conn, raw, f"https://www.boe.es/diario_boe/txt.php?id={ref}", hist, descargar, hoy)
        nuevas = [p for p in conn.execute(
            "SELECT p.id, p.slug FROM proceso p JOIN anuncio a ON a.proceso_id=p.id JOIN documento d ON d.id=a.documento_id "
            "WHERE d.fuente='BOE' AND d.referencia=? AND a.papel IN ('extracto','convocatoria') ORDER BY p.id", (ref,)).fetchall()]
        if len(nuevas) == len(antiguas):  # misma ficha con mejores datos: conserva su dirección
            for p, s in zip(nuevas, antiguas):
                if p["slug"] != s and not conn.execute("SELECT 1 FROM proceso WHERE slug=?", (s,)).fetchone():
                    conn.execute("UPDATE proceso SET slug=? WHERE id=?", (s, p["id"]))
        rehechas += 1
    conn.commit()
    return rehechas


def recolectar(conn, desde: datetime.date, hasta: datetime.date,
               sumario: Callable[[datetime.date], tuple[list[dict], bool]] = sync_boe.fetch_summary_day,
               descargar: Callable[[str], str] = sync_boe.fetch_url, hist=None) -> dict:
    """Recorre los sumarios en orden de fecha (las correcciones llegan después que su convocatoria)."""
    cuenta = {"nuevo": 0, "posterior": 0, "descartado": 0, "ya": 0, "fallo": 0, "dias_fallidos": 0}
    cuenta["releidas"] = revisar_provisionales(conn, descargar, hist, hasta)
    dia = desde
    while dia <= hasta:
        items, ok = sumario(dia)
        if not ok:
            cuenta["dias_fallidos"] += 1
        for it in items:
            if ya_visto(conn, it["id"]):
                cuenta["ya"] += 1
                continue
            url = sync_boe.detail_url(it["id"], it.get("url_xml", ""))
            try:
                raw = descargar(url)
                r, _ = procesar(conn, raw, f"https://www.boe.es/diario_boe/txt.php?id={it['id']}", hist, descargar, hasta)
                cuenta[r] += 1
            except Exception as exc:  # noqa: BLE001 - un documento roto no para la recogida
                print(f"[{it['id']}] {exc}")
                cuenta["fallo"] += 1
        conn.commit()
        dia += datetime.timedelta(days=1)
    return cuenta


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dias", type=int, default=3)
    ap.add_argument("--desde", type=datetime.date.fromisoformat)
    ap.add_argument("--hasta", type=datetime.date.fromisoformat)
    ap.add_argument("--registro", default=REGISTRO)
    ap.add_argument("--salida", default=exportar.SALIDA)
    ap.add_argument("--historico", default=historico.HISTORICO)
    ap.add_argument("--sin-cido", action="store_true", help="no completar las fichas de Cataluña con el CIDO")
    ap.add_argument("--sin-boletines", action="store_true", help="no leer las bases en los boletines autonómicos y provinciales")
    ap.add_argument("--sin-pag", action="store_true",
                    help="no traer las convocatorias autonómicas del buscador de empleo público (PAG)")
    a = ap.parse_args(argv)
    hasta = a.hasta or datetime.date.today()
    desde = a.desde or hasta - datetime.timedelta(days=a.dias - 1)
    conn = abrir(a.registro)
    hist = historico.abrir(a.historico)
    cuenta = recolectar(conn, desde, hasta, hist=hist)
    hist.commit()
    print(f"{desde} → {hasta}: {cuenta}")
    if not a.sin_pag:
        from .fuentes import pag
        try:
            print("PAG (convocatorias autonómicas):", pag.recolectar(conn))
        except Exception as e:  # noqa: BLE001 - complemento: si falla, se publica lo del BOE
            print(f"PAG no disponible: {e!r}")
    if not a.sin_cido:
        from .fuentes import cido
        try:
            r = cido.enriquecer(conn)
            conn.commit()
            print("CIDO:", {k: v if k != "motivos" else {m: len(x) for m, x in v.items()} for k, v in r.items()})
        except Exception as e:  # noqa: BLE001 - el CIDO es un complemento: si falla, se publica lo del BOE
            print(f"CIDO no disponible: {e!r}")
    if not a.sin_boletines:
        from .fuentes import bases, bocm, boib, bop, bop_navegador
        revisadas = bases.revisar_notas(conn)
        if revisadas:
            print(f"Notas de tasa revisadas: {revisadas}")
        for boletin in (bocm, boib) + bop.TODOS + bop_navegador.TODOS:
            try:
                r = bases.enriquecer(conn, boletin)
                conn.commit()
                print(f"{boletin.NOMBRE}:", {k: v if k != "motivos" else {m: len(x) for m, x in v.items()}
                                            for k, v in r.items()})
            except Exception as e:  # noqa: BLE001 - complemento: si falla, se publica lo del BOE
                print(f"{boletin.NOMBRE} no disponible: {e!r}")
        bop_navegador.cerrar()
    n = exportar.exportar(conn, a.salida, hist=hist)
    hist.close()
    print(f"{n} fichas exportadas a {a.salida}")
    conn.execute("VACUUM")
    conn.close()
    # Si fallan más de la mitad de los días, mejor no publicar un registro a medias.
    dias = (hasta - desde).days + 1
    return 1 if cuenta["dias_fallidos"] > dias / 2 else 0


if __name__ == "__main__":
    sys.exit(main())
