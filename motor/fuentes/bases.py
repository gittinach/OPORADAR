"""Bases publicadas en un boletín autonómico con sumario diario (BOCM, BOIB).

El anuncio del BOE dice en qué número y fecha están las bases. Con ese dato se abre el sumario del
día, se buscan los anuncios de personal del mismo organismo y se elige el que nombra el puesto de
la ficha. Solo se acepta cuando queda uno: ante la duda, la ficha se queda como estaba. Del texto
de las bases sale la tasa, con su cita; si las bases no hablan de tasa, se anota.

Cada boletín es un módulo u objeto con: NOMBRE, VERSION, BOLETIN_RX, anuncios(fecha, numero, get)
→ [{organismo, id, titulo, url, ...}] y texto(anuncio, get) → str.
"""
from __future__ import annotations

import datetime
import re
import time
from typing import Callable

from .. import registro
from ..citas import Campo, MESES
from ..extractores import temario
from ..textos import normalizar, sin_tildes
from . import cido

GENERICAS = cido.GENERICAS | {"madrid", "illes", "balears", "mancomunidad", "municipal", "ayuntamiento", "consejo",
                              "consell", "insular", "concello", "excmo", "excelentisimo", "ilustre", "iltre", "muy", "villa"}
CONVOCA_RX = re.compile(r"bases|convocatoria|proceso\s+selectivo|procesos\s+selectivos|ofertas?\s+de\s+empleo"
                        r"|oposici[oó]n|concurso|pla[zc]as?\b|prazas?\b|selecci[oó]n", re.I)
OTRO_ACTO_RX = re.compile(r"nombramiento|lista\s+(?:provisional|definitiva)|admitidos|tribunal\s+calificador"
                          r"|concurso\s+de\s+traslados|libre\s+designaci[oó]n|relaci[oó]n\s+de\s+aprobados"
                          r"|bolsa|bols[ií]n|nomeamento|listaxe|relaci[oó]n\s+de\s+aspirantes", re.I)


# El anuncio solo avisa de que las bases están en otro sitio: no vale para decir que no hay tasa.
REMITE_RX = re.compile(r"bases[^.]{0,200}?(?:[ií]ntegr|complet|expuest|exposad|consultar|publicad[ao]s?\s+en\s+(?:la|el))"
                       r"[^.]{0,200}?(?:sede|seu\s+electr|tabl[oó]n|tauler|web|portal|https?://)", re.I | re.S)
MINIMO_BASES = 4000   # unas bases completas no caben en menos; un extracto sí
NOTA_SIN_TASA = "regla:bases_sin_tasa@2"


def recortar(texto: str) -> str:
    """Lo que se guarda de unas bases: el arranque, los pasajes que hablan de la tasa y los que
    describen los ejercicios. Unas bases completas ocupan 50-100 KB (temario, baremos) y el registro
    vive en el repositorio."""
    from ..diario import MENCIONA_TASA_RX  # import diferido: evita ciclo
    if len(texto) <= 12000:
        return texto
    trozos = [(max(0, m.start() - 300), min(len(texto), m.end() + 700)) for m in MENCIONA_TASA_RX.finditer(texto)]
    ex = temario.examen(texto)
    for f in ex.valor or []:
        i = _posicion(texto, f)
        if i is not None:
            trozos.append((max(0, i - 100), min(len(texto), i + len(f) * 2 + 200)))
    tramos = [(0, MINIMO_BASES)]
    for a, b in sorted(trozos):
        if a <= tramos[-1][1]:
            tramos[-1] = (tramos[-1][0], max(b, tramos[-1][1]))
        else:
            tramos.append((a, b))
    out, total = [], 0
    for a, b in tramos:
        if total + (b - a) > 24000:
            break
        out.append(texto[a:b])
        total += b - a
    return "\n[…]\n".join(out)


def _posicion(texto: str, frase: str) -> int | None:
    """Dónde empieza en el texto original una frase guardada con los espacios normalizados."""
    palabras = frase.rstrip("…").split()[:6]
    if not palabras:
        return None
    m = re.search(r"\s+".join(re.escape(p) for p in palabras), texto)
    return m.start() if m else None


def anotar_temario(conn, pid: int, texto: str, doc_id: int, version: str) -> list[str]:
    """Número de temas y ejercicios del examen según las bases, si la ficha aún no los tiene."""
    hechos = []
    for campo in (temario.temas(texto), temario.examen(texto)):
        if campo.confianza == "sin_dato":
            continue
        actual = registro.campo_vigente(conn, pid, campo.nombre)
        if actual and actual["confianza"] != "sin_dato":
            continue
        registro.guardar_campo(conn, pid, Campo(campo.nombre, campo.valor, campo.confianza, campo.cita, version,
                                                campo.notas), doc_id)
        hechos.append(campo.nombre)
    return hechos


def bases_completas(texto: str) -> bool:
    return len(texto) >= MINIMO_BASES and not REMITE_RX.search(texto[:MINIMO_BASES])


def anotar_tasa(conn, pid: int, texto: str, doc_id: int, version: str) -> str:
    """Saca la tasa del texto de las bases. Devuelve «tasa», «sin_tasa» (bases completas que no la
    mencionan) o «» (no se sabe: varios importes, o el anuncio es un extracto)."""
    from ..diario import MENCIONA_TASA_RX, extraer_tasa  # import diferido: evita ciclo
    actual = registro.campo_vigente(conn, pid, "tasa")
    if actual and actual["confianza"] == "verificado":
        return ""
    tasa = extraer_tasa(texto)
    if tasa.confianza == "verificado":
        registro.guardar_campo(conn, pid, Campo("tasa", tasa.valor, "verificado", tasa.cita, version), doc_id)
        return "tasa"
    if bases_completas(texto) and not MENCIONA_TASA_RX.search(texto):
        registro.guardar_campo(conn, pid, Campo("tasa", None, "sin_dato", "", NOTA_SIN_TASA), doc_id)
        return "sin_tasa"
    return ""


def revisar_notas(conn) -> int:
    """Repasa las notas «las bases no mencionan tasa» puestas con la regla anterior, que no veía
    «derecho de examen» en singular ni distinguía un extracto de unas bases completas."""
    n = 0
    for c in conn.execute(
            "SELECT c.proceso_id, c.documento_id, d.texto FROM campo c JOIN documento d ON d.id=c.documento_id "
            "WHERE c.nombre='tasa' AND c.extractor='regla:bases_sin_tasa@1' AND c.id=("
            " SELECT MAX(id) FROM campo WHERE proceso_id=c.proceso_id AND nombre='tasa' AND puesto_id IS NULL)").fetchall():
        if not anotar_tasa(conn, c["proceso_id"], c["texto"], c["documento_id"], "regla:bases@2"):
            registro.guardar_campo(conn, c["proceso_id"], Campo.vacio("tasa", "ver bases", "regla:bases@2"), None)
        n += 1
    return n


def citadas(texto: str, boletin_rx: str) -> list[tuple[int | None, datetime.date]]:
    """[(número o None, fecha)] de las bases que el anuncio del BOE sitúa en ese boletín. La primera
    cita es la de las bases; las siguientes suelen ser rectificaciones."""
    rx = re.compile(r"«" + boletin_rx + r"»(?:\s*n[uú]m(?:ero|\.)?\s*(\d+))?,?\s*de(?:l)?\s+(?:d[ií]a\s+)?"
                    r"(\d{1,2})\s+de\s+(\w+)\s+de\s+(\d{4})", re.I)
    out = []
    for m in rx.finditer(texto):
        mes = m.group(3).lower()
        if mes in MESES:
            c = (int(m.group(1)) if m.group(1) else None,
                 datetime.date(int(m.group(4)), MESES.index(mes) + 1, int(m.group(2))))
            if c not in out:
                out.append(c)
    return out


def clave(nombre: str) -> frozenset:
    t = re.sub(r"\(.*?\)", " ", sin_tildes(normalizar(nombre)))
    return frozenset(w for w in re.findall(r"[a-z0-9]+", t) if w not in GENERICAS and len(w) > 1)


# Gallego → castellano, a cuatro letras (el BOP de A Coruña se publica en gallego).
GALLEGO = {"enxe": "inge", "xest": "gest", "xera": "gene", "xuri": "juri", "xefe": "jefe", "xard": "jard",
           "axud": "ayud", "mest": "maes", "ensi": "ense", "conc": "conc", "emer": "emer", "serv": "serv",
           "dese": "desa", "econ": "econ", "obra": "obra", "lett": "letr", "avog": "abog", "alba": "alba",
           "fonta": "font", "carp": "carp", "pint": "pint", "enfe": "enfe", "infa": "infa", "xove": "juve",
           "xuve": "juve", "deli": "deli", "novas": "nuev", "tecn": "tecn", "rede": "rede", "igua": "igua"}


def _raices(texto: str) -> set[str]:
    # Cuatro letras: «peones» y «peón», «operarios» y «operario/a» tienen que casar.
    return {GALLEGO.get(r[:4], r[:4]) for r in cido._raices(texto)}


def _nombrados(raices: list[set], texto: str) -> frozenset:
    """Qué puestos de la ficha (por posición) aparecen en el texto."""
    r = _raices(texto)
    return frozenset(i for i, p in enumerate(raices) if p and p <= r)


def elegir(candidatas: list[dict], puestos: list[str], leer: Callable[[dict], str]) -> list[tuple[dict, str]]:
    """Los anuncios de bases de la ficha, con su texto. Lo normal es uno. Se aceptan varios solo si
    cada uno nombra puestos distintos de la ficha (una convocatoria con unas bases por plaza). Ante
    la duda, ninguno."""
    raices = [_raices(p) for p in puestos]
    candidatas = [d for d in candidatas if CONVOCA_RX.search(d["titulo"]) and not OTRO_ACTO_RX.search(d["titulo"])]
    por_titulo = [d for d in candidatas if _nombrados(raices, d["titulo"])]
    if len(por_titulo) == 1:
        texto = leer(por_titulo[0])
        return [(por_titulo[0], texto)] if texto else []
    buenos, vistos = [], []
    for d in (por_titulo or candidatas)[:8]:
        texto = leer(d)
        # El puesto tiene que aparecer en el título o en el arranque del anuncio.
        nombra = _nombrados(raices, d["titulo"] + " " + texto[:4000]) if texto else frozenset()
        if nombra:
            buenos.append((d, texto))
            vistos.append(nombra)
    if len(buenos) > 1 and (len(buenos) > len(puestos) or len(set(vistos)) < len(vistos)):
        return []
    return buenos


def enriquecer(conn, boletin, hoy: datetime.date | None = None, get: Callable[[str], bytes] = cido.descargar,
               pausa: float = 0.3) -> dict:
    from ..diario import extraer_tasa  # import diferido: evita ciclo
    hoy = hoy or datetime.date.today()
    cuenta = {"fichas": 0, "con_bases": 0, "tasa": 0, "sin_tasa": 0, "temas": 0, "examen": 0, "fallos": 0, "motivos": {}}
    pendientes = [p for p in conn.execute(
        "SELECT p.id, p.organismo FROM proceso p WHERE NOT EXISTS ("
        " SELECT 1 FROM anuncio a JOIN documento d ON d.id=a.documento_id WHERE a.proceso_id=p.id AND d.fuente=?)",
        (boletin.NOMBRE,)).fetchall() if cido._abierta(conn, p["id"], hoy)]
    dias: dict[datetime.date, list[dict]] = {}

    def leer(d: dict) -> str:
        try:
            t = boletin.texto(d, get)
            time.sleep(pausa)
            return t
        except Exception:  # noqa: BLE001 - un fallo de red no para el resto
            cuenta["fallos"] += 1
            return ""
    for p in pendientes:
        textos = [r["texto"] for r in conn.execute(
            "SELECT d.texto FROM anuncio a JOIN documento d ON d.id=a.documento_id "
            "WHERE a.proceso_id=? AND d.fuente='BOE' ORDER BY d.fecha_pub", (p["id"],))]
        cit = [c for t in textos for c in citadas(t, boletin.BOLETIN_RX)]
        if not cit:
            continue
        cuenta["fichas"] += 1
        numero, fecha = cit[0]
        if fecha not in dias:
            try:
                dias[fecha] = boletin.anuncios(fecha, numero, get)
                time.sleep(pausa)
            except Exception:  # noqa: BLE001
                cuenta["fallos"] += 1
                dias[fecha] = []
        k = clave(p["organismo"])
        candidatas = [d for d in dias[fecha] if k and k in (clave(d["organismo"]), clave(d.get("padre", "")))]
        puestos = [r["denominacion"] for r in conn.execute("SELECT denominacion FROM puesto WHERE proceso_id=?", (p["id"],))]
        elegidos = elegir(candidatas, puestos, leer) if candidatas and puestos else []
        if not elegidos:
            motivo = ("boletín del día sin leer" if not dias[fecha] else "organismo sin anuncios ese día" if not candidatas
                      else "ficha sin puestos" if not puestos else "sin un anuncio claro que nombre el puesto")
            cuenta["motivos"].setdefault(motivo, []).append(
                f"{p['organismo']} | {fecha} | {puestos[:3]} | {[d['titulo'][:70] for d in candidatas[:5]]}")
            continue
        docs = []
        for d, texto in elegidos:
            doc_id = cido._guardar_doc(conn, boletin.NOMBRE, d["id"], fecha.isoformat(), d["titulo"], recortar(texto), d["url"])
            conn.execute("INSERT OR IGNORE INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,?)",
                         (p["id"], doc_id, "bases"))
            docs.append((doc_id, texto))
        cuenta["con_bases"] += 1
        if len(docs) == 1:
            for h in anotar_temario(conn, p["id"], docs[0][1], docs[0][0], boletin.VERSION):
                cuenta[h] += 1
            r = anotar_tasa(conn, p["id"], docs[0][1], docs[0][0], boletin.VERSION)
        else:
            # Unas bases por plaza: la ficha solo lleva tasa si todas fijan la misma.
            tasas = [extraer_tasa(t) for _, t in docs]
            iguales = all(t.confianza == "verificado" for t in tasas) and len({t.valor for t in tasas}) == 1
            r = anotar_tasa(conn, p["id"], docs[0][1], docs[0][0], boletin.VERSION) if iguales else ""
        if r:
            cuenta[r] += 1
    return cuenta


def informe(conn, nombre: str) -> list[dict]:
    """Qué anuncio de bases se ha unido a cada ficha y qué tasa ha salido (para revisar a mano)."""
    filas = []
    for p in conn.execute("SELECT DISTINCT p.id, p.organismo, d.url, d.titulo, substr(d.texto,1,300) AS inicio FROM proceso p "
                          "JOIN anuncio a ON a.proceso_id=p.id JOIN documento d ON d.id=a.documento_id WHERE d.fuente=?", (nombre,)):
        t = registro.campo_vigente(conn, p["id"], "tasa")
        filas.append({"organismo": p["organismo"], "bases": p["url"], "titulo": p["titulo"][:200], "inicio": p["inicio"],
                      "puestos": [r["denominacion"] for r in conn.execute("SELECT denominacion FROM puesto WHERE proceso_id=?", (p["id"],))],
                      "tasa": t and {"valor": t["valor"], "confianza": t["confianza"], "cita": t["cita"], "extractor": t["extractor"]}})
    return filas


if __name__ == "__main__":
    import argparse
    import json
    import sqlite3
    from . import bocm, boib, bop
    ap = argparse.ArgumentParser(description="Lee las bases en los boletines autonómicos y provinciales")
    ap.add_argument("--registro", default="datos/registro.sqlite")
    ap.add_argument("--informe", help="escribe aquí, en JSON, lo aportado a cada ficha")
    a = ap.parse_args()
    c = sqlite3.connect(a.registro)
    c.row_factory = sqlite3.Row
    salida = {}
    for b in (bocm, boib) + bop.TODOS:
        salida[b.NOMBRE] = {"cuenta": enriquecer(c, b), "fichas": informe(c, b.NOMBRE)}
        c.commit()
        print(b.NOMBRE, json.dumps(salida[b.NOMBRE]["cuenta"], ensure_ascii=False, indent=1))
    if a.informe:
        with open(a.informe, "w", encoding="utf-8") as f:
            json.dump(salida, f, ensure_ascii=False, indent=1)
