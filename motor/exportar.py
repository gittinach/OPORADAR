"""Exporta las fichas del registro a un JSON que lee la web.

Cada dato va con su nivel de confianza y, si sale del boletín, con su cita literal y el documento
del que sale, para que la web pueda enseñar de dónde viene. Un dato sin prueba sale como None y
la web dice «Consultar bases».
"""
from __future__ import annotations

import datetime
import json
import os
import re

from . import catalogo, registro
from .extractores.boe import sync_boe

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(RAIZ, "data", "fichas.json")
VERSION_ESQUEMA = 1


def _dato(conn, pid: int, nombre: str, puesto_id: int | None = None) -> dict | None:
    c = registro.campo_vigente(conn, pid, nombre, puesto_id)
    if c is None or c["confianza"] == "sin_dato":
        return None
    d = {"valor": c["valor"], "confianza": c["confianza"]}
    if c["cita"]:
        d["cita"] = c["cita"]
    if c["documento_id"]:
        d["documento"] = conn.execute("SELECT referencia FROM documento WHERE id=?",
                                      (c["documento_id"],)).fetchone()["referencia"]
    return d


NOMBRE_TITULO_RX = (
    re.compile(r"\ben\s+(?:la|el)\s+((?:Escala|Cuerpo)\s+[^,.]+)", re.I),
    re.compile(r"personal\s+laboral\s+fijo,?\s+(?:en\s+(?:la|el)\s+)?([^,.]{4,80})\.?$", re.I),
    re.compile(r"\b(?:ingreso|acceso)\s+(?:y\s+acceso\s+)?a\s+la\s+(funci[oó]n\s+p[uú]blica\s+docente)", re.I),
)


def nombre_desde_titulo(titulo: str) -> str:
    n = sync_boe.puesto_desde_titulo(titulo)
    if n:
        return n
    for rx in NOMBRE_TITULO_RX:
        m = rx.search(titulo)
        if m:
            t = m.group(1).strip()
            return t[0].upper() + t[1:]
    return "Proceso selectivo"


def estado(fecha_limite: dict | None, hoy: datetime.date) -> str:
    if not fecha_limite:
        return "abierto_sin_fecha"
    fin = datetime.date.fromisoformat(fecha_limite["valor"])
    return "abierto" if fin >= hoy else "cerrado"


def ficha(conn, p, hoy: datetime.date) -> dict:
    pid = p["id"]
    puestos = []
    for q in conn.execute("SELECT * FROM puesto WHERE proceso_id=? ORDER BY id", (pid,)).fetchall():
        cuerpo = catalogo.cuerpo_de(q["denominacion"])
        puestos.append({
            "denominacion": q["denominacion"],
            "cuerpo": cuerpo.nombre if cuerpo else "",
            "area": cuerpo.area if cuerpo else "",
            "libre": _dato(conn, pid, "plazas_libre", q["id"]),
            "discapacidad": _dato(conn, pid, "plazas_discapacidad", q["id"]),
            "grupo": _dato(conn, pid, "grupo", q["id"]),
            "titulacion": _dato(conn, pid, "titulacion", q["id"]),
            "sueldo_base": _dato(conn, pid, "sueldo", q["id"]),
        })
    docs = [dict(d) for d in conn.execute(
        "SELECT d.referencia, d.fecha_pub, d.titulo, d.url, a.papel FROM anuncio a "
        "JOIN documento d ON d.id=a.documento_id WHERE a.proceso_id=? ORDER BY d.fecha_pub, d.id", (pid,))]
    fecha_limite = _dato(conn, pid, "fecha_limite")
    pendientes = conn.execute("SELECT COUNT(*) n FROM revision WHERE proceso_id=? AND resuelta=0",
                              (pid,)).fetchone()["n"]
    titulo = docs[0]["titulo"] if docs else ""
    nombre = " · ".join(q["denominacion"] for q in puestos[:3])
    if len(puestos) > 3:
        nombre += f" y {len(puestos) - 3} más"
    return {
        "slug": p["slug"],
        "nombre": nombre or nombre_desde_titulo(titulo),
        "organismo": p["organismo"],
        "ambito": p["ambito"],
        "provincia": p["provincia"],
        "ccaa": p["ccaa"],
        "regimen": p["regimen"],
        "titulo": titulo,
        "publicado": docs[0]["fecha_pub"] if docs else "",
        "puestos": puestos,
        "plazas_libre": _dato(conn, pid, "plazas_libre"),
        "plazo": _dato(conn, pid, "plazo"),
        "fecha_limite": fecha_limite,
        "tasa": _dato(conn, pid, "tasa"),
        "estado": estado(fecha_limite, hoy),
        "documentos": docs,
        "avisos": pendientes,
    }


def exportar(conn, salida: str = SALIDA, hoy: datetime.date | None = None) -> int:
    hoy = hoy or datetime.date.today()
    fichas = [ficha(conn, p, hoy) for p in conn.execute("SELECT * FROM proceso ORDER BY id DESC").fetchall()]
    os.makedirs(os.path.dirname(salida), exist_ok=True)
    datos = {
        "version": VERSION_ESQUEMA,
        "generado": hoy.isoformat(),
        "fuente_sueldo": catalogo.FUENTE_SUELDO,
        "fichas": fichas,
    }
    tmp = salida + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(tmp, salida)
    return len(fichas)
