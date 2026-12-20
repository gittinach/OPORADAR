"""Acceso al registro de procesos selectivos (SQLite, un único fichero en el repositorio)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3

from .citas import Campo
from .textos import normalizar, sin_tildes

ESQUEMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "esquema.sql")


def abrir(ruta: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(ruta)
    conn.row_factory = sqlite3.Row
    with open(ESQUEMA, encoding="utf-8") as f:
        conn.executescript(f.read())
    return conn


def huella(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def guardar_documento(conn, fuente: str, referencia: str, fecha_pub: str, texto: str,
                      titulo: str = "", url: str = "", original: bytes | None = None) -> int:
    """Guarda el original si es nuevo y devuelve su id. El mismo contenido no se duplica."""
    h = huella(original if original is not None else texto.encode("utf-8"))
    fila = conn.execute("SELECT id FROM documento WHERE fuente=? AND referencia=? AND huella=?",
                        (fuente, referencia, h)).fetchone()
    if fila:
        return fila["id"]
    cur = conn.execute(
        "INSERT INTO documento (fuente, referencia, url, fecha_pub, titulo, texto, original, huella) "
        "VALUES (?,?,?,?,?,?,?,?)", (fuente, referencia, url, fecha_pub, titulo, texto, original, h))
    return cur.lastrowid


def slug(texto: str, anio: int) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", sin_tildes(normalizar(texto))).strip("-")[:70].rstrip("-")
    return f"{base}-{anio}"


def crear_proceso(conn, organismo: str, ambito: str, nombre: str, anio: int, **extra) -> int:
    s, n = slug(f"{nombre} {organismo}", anio), 2
    while conn.execute("SELECT 1 FROM proceso WHERE slug=?", (s,)).fetchone():
        s, n = f"{slug(f'{nombre} {organismo}', anio)}-{n}", n + 1
    cols = ["slug", "organismo", "ambito", *extra]
    cur = conn.execute(f"INSERT INTO proceso ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                       (s, organismo, ambito, *extra.values()))
    return cur.lastrowid


def guardar_campo(conn, proceso_id: int, campo: Campo, documento_id: int | None,
                  puesto_id: int | None = None) -> int:
    """Añade una versión del campo. Un dato verificado sin documento o sin cita lo rechaza la base."""
    valor = None if campo.valor is None else json.dumps(campo.valor, ensure_ascii=False)
    notas = json.dumps(campo.notas, ensure_ascii=False) if campo.notas else ""
    cur = conn.execute(
        "INSERT INTO campo (proceso_id, puesto_id, nombre, valor, confianza, cita, documento_id, extractor, notas) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (proceso_id, puesto_id, campo.nombre, valor, campo.confianza, campo.cita, documento_id,
         campo.extractor or "desconocido", notas))
    return cur.lastrowid


def campo_vigente(conn, proceso_id: int, nombre: str, puesto_id: int | None = None) -> dict | None:
    fila = conn.execute(
        "SELECT * FROM campo WHERE proceso_id=? AND nombre=? AND puesto_id IS ? ORDER BY id DESC LIMIT 1",
        (proceso_id, nombre, puesto_id)).fetchone()
    if not fila:
        return None
    d = dict(fila)
    d["valor"] = None if d["valor"] is None else json.loads(d["valor"])
    d["notas"] = json.loads(d["notas"]) if d.get("notas") else []
    return d


def guardar_extraccion(conn, res, organismo: str, ambito: str, nombre: str) -> int:
    """Crea el proceso a partir de un resultado del extractor del BOE, con sus puestos y campos."""
    doc_id = guardar_documento(conn, "BOE", res.referencia, res.fecha_pub.isoformat(), res.texto)
    pid = crear_proceso(conn, organismo, ambito, nombre, res.fecha_pub.year)
    conn.execute("INSERT INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,?)",
                 (pid, doc_id, "extracto"))
    for p in res.puestos:
        cur = conn.execute(
            "INSERT INTO puesto (proceso_id, denominacion, libre, discapacidad, regimen) VALUES (?,?,?,?,?)",
            (pid, p.denominacion, p.libre.valor if p.libre.confianza != "sin_dato" else None,
             p.discapacidad.valor if p.discapacidad.confianza != "sin_dato" else None, p.regimen or ""))
        guardar_campo(conn, pid, p.libre, doc_id, cur.lastrowid)
        guardar_campo(conn, pid, p.discapacidad, doc_id, cur.lastrowid)
    for c in (res.plazas_libre, getattr(res, "plazas_discapacidad", None), getattr(res, "plazas_total", None),
              res.plazo, res.fecha_limite):
        if c is not None:
            guardar_campo(conn, pid, c, doc_id)
    for motivo in res.revision:
        conn.execute("INSERT INTO revision (proceso_id, documento_id, motivo) VALUES (?,?,?)",
                     (pid, doc_id, motivo))
    return pid
