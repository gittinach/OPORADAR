"""Histórico de procesos selectivos del BOE (sección II.B): convocatorias anteriores de cada cuerpo,
sus temas y la fecha de su primer examen.

Sirve para dos cosas en la ficha:
- la fecha real del examen, cuando una resolución posterior (normalmente la lista de admitidos) la
  anuncia y enlaza la convocatoria;
- datos aproximados según convocatorias anteriores del mismo cuerpo (previsión de examen y número
  de temas), siempre marcados como tales y con enlace a las convocatorias de las que salen.

Se guarda en datos/historico.sqlite, que no se rehace cuando cambian las reglas del extractor.

    python -m motor.historico --desde 2023-01-01 --hasta 2023-06-30 --salida /tmp/h1.sqlite
    python -m motor.historico --unir datos/historico.sqlite /tmp/h1.sqlite /tmp/h2.sqlite
"""
from __future__ import annotations

import argparse
import datetime
import os
import re
import sqlite3
import statistics
import sys
from dataclasses import dataclass
from typing import Callable

from .extractores import boe, posteriores
from .textos import normalizar, sin_tildes

sync_boe = boe.sync_boe

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORICO = os.path.join(RAIZ, "datos", "historico.sqlite")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS disposicion (
    referencia  TEXT PRIMARY KEY,
    fecha_pub   TEXT NOT NULL,
    titulo      TEXT NOT NULL,
    organismo   TEXT NOT NULL DEFAULT '',
    ambito      TEXT NOT NULL DEFAULT '',
    tipo        TEXT NOT NULL,           -- convocatoria, admitidos, fecha_examen, aprobados, destinos, correccion, otro
    extractor   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS enlace (       -- acto posterior -> disposición a la que se refiere
    referencia  TEXT NOT NULL,
    anterior    TEXT NOT NULL,
    palabra     TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (referencia, anterior)
);
CREATE TABLE IF NOT EXISTS cuerpo (       -- cuerpos o puestos de acceso libre de una convocatoria
    referencia   TEXT NOT NULL,
    clave        TEXT NOT NULL,
    denominacion TEXT NOT NULL,
    plazas       INTEGER,
    temas        INTEGER,
    PRIMARY KEY (referencia, clave)
);
CREATE INDEX IF NOT EXISTS cuerpo_clave ON cuerpo (clave);
CREATE TABLE IF NOT EXISTS examen (       -- fechas de primer examen anunciadas en un acto posterior
    referencia  TEXT NOT NULL,
    fecha       TEXT NOT NULL,
    cita        TEXT NOT NULL,
    notas       TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (referencia, cita)
);
"""

# Títulos que no aportan nada al histórico: no se descargan en la carga de años anteriores.
SIN_INTERES_RX = re.compile(
    r"relaci[oó]n\s+de\s+plazas\s+correspondientes|plazas\s+que\s+se\s+ofrecen|\bse\s+nombra|\bnombramiento|"
    r"libre\s+designaci[oó]n|concurso\s+(?:general|espec[ií]fico|de\s+traslados|de\s+m[eé]ritos)|provisi[oó]n\s+de\s+puestos|"
    r"profesor(?:es|as)?\s+(?:titular|contratad|ayudante|asociad)|catedr[aá]tic|cuerpos?\s+docentes\s+universitarios|"
    r"comisiones?\s+(?:juzgadoras|de\s+selecci[oó]n)\s+de\s+plazas", re.I)

ESTATALES = ("Estatal", "Justicia")
# Un temario de más temas suele ser la suma de varias especialidades: no se usa como aproximación.
MAX_TEMAS_APROX = 200


def abrir(ruta: str = HISTORICO) -> sqlite3.Connection:
    if ruta != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
    conn = sqlite3.connect(ruta)
    conn.row_factory = sqlite3.Row
    conn.executescript(ESQUEMA)
    return conn


def _norm(texto: str) -> str:
    t = sin_tildes(normalizar(texto))
    t = re.sub(r"[^a-z0-9ñ ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


ESPECIALIDAD_RX = re.compile(r"\bespecialidad\s+(?:de\s+|en\s+)?([^,.;(]+)", re.I)


def clave(denominacion: str, organismo: str, ambito: str, titulo: str = "") -> str:
    """Identidad de un cuerpo o puesto entre convocatorias. En el Estado y en Justicia basta el nombre
    del cuerpo o escala; en el resto (y para puestos laborales como «Enfermero/a»), el mismo puesto en
    otro organismo es otra oposición."""
    d = _norm(re.sub(r"^\s*(?:(?:el|la|las|los)\s+)?(?:categor[ií]as?\s+de\s+)?", "", denominacion, flags=re.I))
    if ambito in ESTATALES and re.search(r"\b(?:cuerpo|escala|carrera)\b", d):
        # Un mismo cuerpo con especialidades (Administrativo de la AGE, de Tráfico, de la AEAT...) son
        # oposiciones distintas: la especialidad del título forma parte de la identidad.
        m = ESPECIALIDAD_RX.search(titulo) or ESPECIALIDAD_RX.search(denominacion)
        return f"{d}|{_norm(m.group(1))}" if m else d
    return f"{_norm(organismo)}|{d}"


def ya_esta(conn, referencia: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM disposicion WHERE referencia=?", (referencia,)).fetchone())


def anotar(conn, raw_xml: str, doc: dict | None = None, res: boe.Resultado | None = None) -> str:
    """Guarda en el histórico lo que interesa de una disposición. Devuelve su tipo."""
    from . import diario  # aquí para evitar la importación circular (diario usa este módulo)
    doc = doc or boe.leer(raw_xml)
    res = res or boe.extraer(raw_xml)
    organismo, _, _ = diario.organismo_y_lugar(doc)
    amb = diario.ambito(doc)
    t = "convocatoria" if res.abierta else posteriores.tipo(doc["titulo"])
    conn.execute("INSERT OR REPLACE INTO disposicion VALUES (?,?,?,?,?,?,?)",
                 (res.referencia, res.fecha_pub.isoformat(), doc["titulo"][:500], organismo, amb, t,
                  f"{boe.VERSION}+{posteriores.VERSION}"))
    for a in doc["anteriores"]:
        if a["referencia"]:
            conn.execute("INSERT OR IGNORE INTO enlace VALUES (?,?,?)", (res.referencia, a["referencia"], a["palabra"]))
    if res.abierta:
        puestos = res.puestos
        unico_temas = res.extras.get("temas") if len(puestos) <= 1 else None
        if puestos:
            for p in puestos:
                temas = p.extra.get("temas") or unico_temas
                _cuerpo(conn, res.referencia, p.denominacion, organismo, amb,
                        p.libre.valor if p.libre.confianza != "sin_dato" else None, temas,
                        "" if len(puestos) > 1 else doc["titulo"])
        else:
            from .exportar import nombre_desde_titulo
            nombre = nombre_desde_titulo(doc["titulo"])
            if nombre != "Proceso selectivo":
                pl = res.plazas_libre
                _cuerpo(conn, res.referencia, nombre, organismo, amb,
                        pl.valor if pl and pl.confianza != "sin_dato" else None, unico_temas, doc["titulo"])
    else:
        todas = posteriores.fechas_examen(doc, res.fecha_pub)
        nota = "primera de varias fechas (según categoría, cuerpo, puesto o sede)" if len({c.valor for c in todas}) > 1 else ""
        for c in todas:
            conn.execute("INSERT OR REPLACE INTO examen VALUES (?,?,?,?)", (res.referencia, c.valor, c.cita, nota))
    return t


def _cuerpo(conn, ref, denominacion, organismo, amb, plazas, temas, titulo="") -> None:
    n = temas.valor["temas"] if temas is not None and temas.confianza != "sin_dato" else None
    conn.execute("INSERT OR REPLACE INTO cuerpo VALUES (?,?,?,?,?)",
                 (ref, clave(denominacion, organismo, amb, titulo), denominacion[:300],
                  plazas if isinstance(plazas, int) else None, n))


def recorrer(conn, desde: datetime.date, hasta: datetime.date,
             sumario: Callable = sync_boe.fetch_summary_day, descargar: Callable = sync_boe.fetch_url) -> dict:
    """Carga de días anteriores: lee los sumarios y anota cada disposición que pueda servir."""
    cuenta = {"anotadas": 0, "ya": 0, "sin_interes": 0, "fallo": 0, "dias_fallidos": 0}
    dia = desde
    while dia <= hasta:
        items, ok = sumario(dia)
        cuenta["dias_fallidos"] += not ok
        for it in items:
            if ya_esta(conn, it["id"]):
                cuenta["ya"] += 1
                continue
            if SIN_INTERES_RX.search(it["title"]):
                cuenta["sin_interes"] += 1
                continue
            try:
                anotar(conn, descargar(sync_boe.detail_url(it["id"], it.get("url_xml", ""))))
                cuenta["anotadas"] += 1
            except Exception as exc:  # noqa: BLE001 - un documento roto no para la carga
                print(f"[{it['id']}] {exc}")
                cuenta["fallo"] += 1
        conn.commit()
        if dia.day == 1:
            print(dia, cuenta, flush=True)
        dia += datetime.timedelta(days=1)
    return cuenta


def unir(destino: str, origenes: list[str]) -> None:
    conn = abrir(destino)
    for o in origenes:
        conn.execute("ATTACH DATABASE ? AS o", (o,))
        for tabla in ("disposicion", "enlace", "cuerpo", "examen"):
            conn.execute(f"INSERT OR REPLACE INTO {tabla} SELECT * FROM o.{tabla}")
        conn.commit()
        conn.execute("DETACH DATABASE o")
    conn.execute("VACUUM")
    conn.close()


# ---------------------------------------------------------------------------------------------
# Consultas para la ficha
# ---------------------------------------------------------------------------------------------

@dataclass
class Examen:
    fecha: str
    cita: str
    referencia: str      # resolución que anuncia la fecha
    publicado: str
    notas: str


def _convocatoria_de(conn, referencia: str, profundidad: int = 4) -> str | None:
    """Sigue los enlaces de un acto posterior hasta la convocatoria original."""
    vistos, pendientes = set(), [referencia]
    for _ in range(profundidad):
        siguientes = []
        for r in pendientes:
            for (a,) in conn.execute("SELECT anterior FROM enlace WHERE referencia=?", (r,)):
                if a in vistos:
                    continue
                vistos.add(a)
                fila = conn.execute("SELECT tipo FROM disposicion WHERE referencia=?", (a,)).fetchone()
                if fila and fila["tipo"] == "convocatoria":
                    return a
                siguientes.append(a)
        pendientes = siguientes
    return None


_VACIAS = {"de", "la", "del", "el", "los", "las", "y", "en", "a"}


def _palabras(texto: str) -> str:
    return " " + " ".join(w for w in _norm(texto).split() if w not in _VACIAS) + " "


def _menciona(texto: str, denominacion: str) -> bool:
    """El texto nombra el cuerpo, sin contar artículos ni preposiciones («Cuerpo Gestión Administración
    Civil del Estado» nombra al «Cuerpo de Gestión de la Administración Civil del Estado»)."""
    d = _palabras(denominacion)
    return bool(d.strip()) and d in _palabras(texto)


_INDICES: dict[int, dict[str, list[tuple[Examen, str]]]] = {}


def _indice(conn) -> dict[str, list[tuple[Examen, str]]]:
    """Convocatoria -> fechas de examen anunciadas para ella (con el título del anuncio). Se calcula
    una vez por conexión."""
    if id(conn) not in _INDICES:
        idx: dict[str, list[tuple[Examen, str]]] = {}
        for e in conn.execute("SELECT e.*, d.fecha_pub, d.titulo FROM examen e JOIN disposicion d USING (referencia) "
                              "ORDER BY d.fecha_pub DESC"):
            conv = _convocatoria_de(conn, e["referencia"])
            if conv:
                idx.setdefault(conv, []).append(
                    (Examen(e["fecha"], e["cita"], e["referencia"], e["fecha_pub"], e["notas"]), e["titulo"]))
        _INDICES[id(conn)] = idx
    return _INDICES[id(conn)]


def olvidar_indice(conn) -> None:
    _INDICES.pop(id(conn), None)


def examenes_de(conn, convocatoria: str, denominacion: str = "") -> list[Examen]:
    """Fecha del primer examen anunciada para una convocatoria por cada resolución posterior, de la
    más reciente a la más antigua. Si la convocatoria tiene varios cuerpos, vale la frase que nombra
    el cuerpo o, si ninguna lo nombra, una resolución que lo nombra en el título y da una sola fecha."""
    varios = conn.execute("SELECT COUNT(*) FROM cuerpo WHERE referencia=?", (convocatoria,)).fetchone()[0] > 1
    por_anuncio: dict[str, list[tuple[Examen, str]]] = {}
    for e, titulo in _indice(conn).get(convocatoria, []):
        por_anuncio.setdefault(e.referencia, []).append((e, titulo))
    out = []
    for filas in por_anuncio.values():
        if not varios:
            out.append(min((e for e, _ in filas), key=lambda e: e.fecha))
            continue
        if not denominacion:
            continue
        nombran = [e for e, _ in filas if _menciona(e.cita, denominacion)]
        if nombran:
            out.append(min(nombran, key=lambda e: e.fecha))
        elif len(filas) == 1 and _menciona(filas[0][1], denominacion):
            out.append(filas[0][0])
    return sorted(out, key=lambda e: e.publicado, reverse=True)


@dataclass
class Anterior:
    referencia: str
    publicado: str
    temas: int | None
    examen: Examen | None


def anteriores(conn, clave_cuerpo: str, antes_de: str, limite: int = 3) -> list[Anterior]:
    """Convocatorias anteriores del mismo cuerpo, de la más reciente a la más antigua. Si el mismo día
    salen varias con la misma clave (suelen ser especialidades que el título no distingue), no se usa
    ninguna de ese día: no se sabe cuál es la comparable."""
    filas = conn.execute("SELECT c.referencia, c.denominacion, c.temas, d.fecha_pub FROM cuerpo c "
                         "JOIN disposicion d USING (referencia) WHERE c.clave=? AND d.fecha_pub < ? "
                         "ORDER BY d.fecha_pub DESC", (clave_cuerpo, antes_de)).fetchall()
    por_dia: dict[str, int] = {}
    for c in filas:
        por_dia[c["fecha_pub"]] = por_dia.get(c["fecha_pub"], 0) + 1
    out = []
    for c in filas:
        if por_dia[c["fecha_pub"]] > 1:
            continue
        ex = examenes_de(conn, c["referencia"], c["denominacion"])
        primero = min(ex, key=lambda e: e.fecha) if ex else None
        temas = c["temas"] if c["temas"] and c["temas"] <= MAX_TEMAS_APROX else None
        out.append(Anterior(c["referencia"], c["fecha_pub"], temas, primero))
        if len(out) >= limite:
            break
    return out


def prevision_examen(publicado: str, previas: list[Anterior]) -> dict | None:
    """Mes previsto del primer examen: la publicación más la mediana de lo que tardó en las
    convocatorias anteriores del mismo cuerpo."""
    casos = []
    for a in previas:
        if not a.examen:
            continue
        dias = (datetime.date.fromisoformat(a.examen.fecha) - datetime.date.fromisoformat(a.publicado)).days
        if 15 <= dias <= 900:
            casos.append((a, dias))
    if not casos:
        return None
    mediana = statistics.median(d for _, d in casos)
    fecha = datetime.date.fromisoformat(publicado) + datetime.timedelta(days=round(mediana))
    return {
        "mes": fecha.strftime("%Y-%m"),
        "meses": round(mediana / 30.4),
        "segun": [{"convocatoria": a.referencia, "publicado": a.publicado, "examen": a.examen.fecha,
                   "anuncio": a.examen.referencia, "meses": round(d / 30.4)} for a, d in casos],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--desde", type=datetime.date.fromisoformat)
    ap.add_argument("--hasta", type=datetime.date.fromisoformat)
    ap.add_argument("--salida", default=HISTORICO)
    ap.add_argument("--unir", nargs="+", metavar="SQLITE", help="destino seguido de los ficheros que se le añaden")
    a = ap.parse_args(argv)
    if a.unir:
        unir(a.unir[0], a.unir[1:])
        return 0
    conn = abrir(a.salida)
    cuenta = recorrer(conn, a.desde, a.hasta)
    print(f"{a.desde} → {a.hasta}: {cuenta}")
    conn.close()
    dias = (a.hasta - a.desde).days + 1
    return 1 if cuenta["dias_fallidos"] > dias / 2 else 0


if __name__ == "__main__":
    sys.exit(main())
