"""Cataluña: datos del CIDO (Diputació de Barcelona) y bases de los boletines catalanes.

El CIDO publica en abierto (https://api.diba.cat/dadesobertes/cido/v1/, CC BY 4.0) cada plaza de
las administraciones catalanas con su grupo y titulación, el fin del plazo y los anuncios en el
BOPB, BOPG, BOPT, BOPL y DOGC. Una ficha del BOE se empareja con una plaza del CIDO cuando el
organismo coincide y el CIDO tiene el anuncio de bases que cita el BOE (mismo boletín y fecha).
Después se lee el PDF de esas bases para la tasa.

Todo lo que viene del CIDO se guarda como documento propio (fuente «CIDO») cuyo texto es la ficha
del CIDO: así cada dato conserva su cita y su origen.
"""
from __future__ import annotations

import datetime
import json
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from typing import Callable

from .. import catalogo, registro
from ..citas import Campo, MESES
from ..textos import normalizar, sin_tildes

API = "https://api.diba.cat/dadesobertes/cido/v1/"
VERSION = "cido@1"
UA = {"User-Agent": "oporadar/1.0 (+https://github.com/gittinach/oporadar)"}

# Nombre del boletín en las notas del BOE → código en el CIDO.
BOLETINES = (
    ("generalitat de catalunya", "DOGC"),
    ("provincia de barcelona", "BOPB"),
    ("provincia de girona", "BOPG"),
    ("provincia de tarragona", "BOPT"),
    ("provincia de lleida", "BOPL"),
)
BASES_RX = re.compile(r"Bases[^\n«]{0,40}?en:?\s*«([^»]+)»[^\n]*?\bde\s+(\d{1,2})\s+de\s+(\w+)\s+de\s+(\d{4})", re.I)
GENERICAS = {"ayuntamiento", "ajuntament", "de", "del", "d", "la", "el", "l", "les", "los", "las", "y", "i",
             "diputacion", "diputacio", "provincial", "consell", "consejo", "comarcal", "consorci", "consorcio",
             "barcelona", "girona", "tarragona", "lleida", "gerona", "lerida"}
# Raíces catalanas que difieren de las castellanas, para comparar nombres de puesto.
RAICES = {"enginy": "ingen", "treba": "traba", "netej": "limpi", "conse": "conse", "arqui": "arqui",
          "agent": "agent", "bombe": "bombe", "tecni": "tecni", "tècni": "tecni", "admin": "admin"}


def _clave_organismo(nombre: str) -> frozenset:
    t = re.sub(r"\(.*?\)", " ", sin_tildes(normalizar(nombre)))
    t = re.sub(r"[’'`]", " ", t)
    return frozenset(w for w in re.findall(r"[a-z0-9]+", t) if w not in GENERICAS)


def _raices(nombre: str) -> set[str]:
    t = re.sub(r"[’'`/]", " ", sin_tildes(normalizar(nombre)))
    out = set()
    for w in re.findall(r"[a-z]{4,}", t):
        r = w[:5]
        if r not in ("place", "placa", "plaza", "progr", "forma"):
            out.add(RAICES.get(r, r))
    return out


def bases_citadas(texto: str) -> list[tuple[str, datetime.date]]:
    """[(código CIDO del boletín, fecha)] de las bases que cita el anuncio del BOE."""
    out = []
    for m in BASES_RX.finditer(texto):
        nombre = sin_tildes(normalizar(m.group(1)))
        codigo = next((c for clave, c in BOLETINES if clave in nombre), None)
        mes = m.group(3).lower()
        if codigo and mes in MESES:
            out.append((codigo, datetime.date(int(m.group(4)), MESES.index(mes) + 1, int(m.group(2)))))
    return out


def grupo_cido(grup: str | None) -> str:
    """«C1 - Batxillerat...» → C1; «Agrupacions professionals...» → AP."""
    if not grup:
        return ""
    m = re.match(r"\s*(A1|A2|B|C1|C2|E)\b", grup)
    if m:
        return "AP" if m.group(1) == "E" else m.group(1)
    return "AP" if re.match(r"\s*Agrupaci", grup, re.I) else ""


def texto_ficha(a: dict) -> str:
    """Texto del documento «CIDO»: lo que se cita de la ficha del CIDO."""
    lineas = [f"{a.get('institucioDesenvolupat', '')}. {a.get('titol', '')}"]
    if a.get("grupTitulacio"):
        lineas.append(f"Grup de titulació: {a['grupTitulacio']}")
    if a.get("titulacioRequerida"):
        lineas.append(f"Titulació requerida: {a['titulacioRequerida']}")
    if a.get("numPlaces") is not None:
        lineas.append(f"Nombre de places: {a['numPlaces']}")
    if a.get("dataFinalitzacio"):
        d = datetime.date.fromisoformat(a["dataFinalitzacio"][:10])
        lineas.append(f"Fin del plazo de solicitudes: {d.day} de {MESES[d.month - 1]} de {d.year}")
    lineas.append(f"Estat: {a.get('estat', '')}")
    return "\n".join(lineas)


def emparejar_puestos(puestos: list[dict], candidatas: list[dict]) -> list[tuple[dict, dict]]:
    """Empareja puestos de la ficha (denominacion, libre, discapacidad) con plazas del CIDO.
    Solo parejas sin ambigüedad: un puesto y una plaza, o el mejor nombre con margen."""
    if not puestos or not candidatas:
        return []
    if len(puestos) == 1 and len(candidatas) == 1:
        return [(puestos[0], candidatas[0])]
    parejas, usadas = [], set()
    for p in puestos:
        rp = _raices(p["denominacion"])
        total = (p.get("libre") or 0) + (p.get("discapacidad") or 0)
        notas = []
        for i, c in enumerate(candidatas):
            if i in usadas:
                continue
            rc = _raices(c.get("titol", ""))
            parecido = len(rp & rc) / max(1, len(rp | rc))
            plazas = 0.2 if c.get("numPlaces") in (p.get("libre"), total) else 0
            notas.append((parecido + plazas, i))
        notas.sort(reverse=True)
        if notas and notas[0][0] >= 0.5 and (len(notas) == 1 or notas[0][0] - notas[1][0] >= 0.2):
            usadas.add(notas[0][1])
            parejas.append((p, candidatas[notas[0][1]]))
    return parejas


def texto_pdf(datos: bytes) -> str:
    """Texto de un PDF con pdftotext (poppler-utils). Cadena vacía si no se puede."""
    if not datos.startswith(b"%PDF") or not shutil.which("pdftotext"):
        return ""
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(datos)
        f.flush()
        r = subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, timeout=120)
    return r.stdout.decode("utf-8", "replace")


def descargar(url: str, limite: int = 8_000_000) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(limite)


def url_pdf(doc: dict) -> str:
    url = doc.get("urlPdf") or doc.get("urlHtml") or ""
    m = re.search(r"bop\.diba\.cat/anunci/(\d+)", url)
    return f"https://bop.diba.cat/anunci/descarrega-pdf/{m.group(1)}" if m else url


def plazas_cido(get: Callable[[str], bytes] = descargar) -> list[dict]:
    """Todas las plazas del CIDO (sin bolsas de trabajo), de la más reciente a la más antigua. El estado
    del CIDO no sirve de filtro: una plaza con el plazo ya abierto en el BOE puede figurar en otro."""
    out, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"sort": "-maxDataPublicacioDocument", "page[limit]": "2000",
                                    "page[offset]": str(offset)})
        datos = json.loads(get(API + "oposicions?" + q))["data"]
        out += [dict(x["attributes"], id=x["id"]) for x in datos if not x["attributes"].get("borsaTreball")]
        if len(datos) < 2000 or offset >= 20000:
            break
        offset += 2000
    return out


def documentos_de(id_cido: str, get: Callable[[str], bytes] = descargar) -> list[dict]:
    return [x["attributes"] for x in json.loads(get(f"{API}oposicions/{id_cido}/documents"))["data"]]


def _guardar_doc(conn, fuente: str, referencia: str, fecha: str, titulo: str, texto: str, url: str) -> int:
    fila = conn.execute("SELECT id FROM documento WHERE fuente=? AND referencia=? ORDER BY id DESC LIMIT 1",
                        (fuente, referencia)).fetchone()
    if fila:
        return fila["id"]
    return registro.guardar_documento(conn, fuente, referencia, fecha, texto, titulo=titulo, url=url)


def aplicar(conn, pid: int, puesto_id: int, a: dict, hoy: datetime.date) -> None:
    """Guarda en la ficha lo que el CIDO dice de una plaza: grupo, titulación y fin de plazo."""
    texto = texto_ficha(a)
    doc_id = _guardar_doc(conn, "CIDO", str(a["id"]), hoy.isoformat(), a.get("titol", ""), texto,
                          a.get("urlCido") or "")
    conn.execute("INSERT OR IGNORE INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,?)",
                 (pid, doc_id, "otro"))
    grupo = grupo_cido(a.get("grupTitulacio"))
    actual = registro.campo_vigente(conn, pid, "grupo", puesto_id)
    if grupo and actual and actual["confianza"] == "verificado" and actual["valor"] != grupo:
        conn.execute("INSERT INTO revision (proceso_id, documento_id, motivo, detalle) VALUES (?,?,?,?)",
                     (pid, doc_id, "grupo distinto en el CIDO", f"BOE {actual['valor']} · CIDO {grupo}"))
    elif grupo:
        cita = f"Grup de titulació: {a['grupTitulacio']}"
        registro.guardar_campo(conn, pid, Campo("grupo", grupo, "verificado", cita, VERSION), doc_id, puesto_id)
        conn.execute("UPDATE puesto SET grupo=? WHERE id=?", (grupo, puesto_id))
        sueldo = catalogo.sueldo_base_orientativo(grupo)
        if sueldo:
            registro.guardar_campo(conn, pid, Campo("sueldo", sueldo, "orientativo", "", "catalogo@1"), None, puesto_id)
        if catalogo.titulacion_orientativa(grupo):
            registro.guardar_campo(conn, pid, Campo("titulacion", catalogo.titulacion_orientativa(grupo),
                                                    "orientativo", "", "catalogo@1"), None, puesto_id)
    if a.get("titulacioRequerida") and not re.search(r"vegeu|veure les bases|segons (?:les )?bases",
                                                         a["titulacioRequerida"], re.I):
        cita = f"Titulació requerida: {a['titulacioRequerida']}"
        registro.guardar_campo(conn, pid, Campo("titulacion", a["titulacioRequerida"], "verificado", cita, VERSION),
                               doc_id, puesto_id)
    fl = registro.campo_vigente(conn, pid, "fecha_limite")
    if a.get("dataFinalitzacio") and (fl is None or fl["confianza"] == "sin_dato"):
        d = datetime.date.fromisoformat(a["dataFinalitzacio"][:10])
        cita = f"Fin del plazo de solicitudes: {d.day} de {MESES[d.month - 1]} de {d.year}"
        registro.guardar_campo(conn, pid, Campo("fecha_limite", d.isoformat(), "verificado", cita, VERSION), doc_id)


def leer_bases(conn, pid: int, doc: dict, get: Callable[[str], bytes] = descargar,
               extraer_tasa: Callable[[str], Campo] | None = None) -> None:
    """Descarga las bases, las guarda como documento de la ficha y saca la tasa si la fijan."""
    from ..diario import MENCIONA_TASA_RX, extraer_tasa as tasa_por_defecto  # import diferido: evita ciclo
    extraer_tasa = extraer_tasa or tasa_por_defecto
    url = url_pdf(doc)
    if not url:
        return
    texto = texto_pdf(get(url))
    if not texto.strip():
        return
    ref = re.sub(r"\W+", "-", f"{doc.get('butlleti')}-{doc.get('numButlleti')}-{url.rsplit('/', 1)[-1]}")[:120]
    doc_id = _guardar_doc(conn, doc.get("butlleti") or "BOP", ref, doc.get("dataPublicacio") or "", 
                          html_a_texto(doc.get("resum") or ""), texto, doc.get("urlHtml") or url)
    conn.execute("INSERT OR IGNORE INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,?)",
                 (pid, doc_id, "bases"))
    actual = registro.campo_vigente(conn, pid, "tasa")
    if actual and actual["confianza"] == "verificado":
        return
    tasa = extraer_tasa(texto)
    if tasa.confianza == "verificado":
        registro.guardar_campo(conn, pid, Campo("tasa", tasa.valor, "verificado", tasa.cita, VERSION), doc_id)
    elif not MENCIONA_TASA_RX.search(texto):
        # Las bases no mencionan tasa ni derechos de examen: se guarda sin dato pero con su documento.
        registro.guardar_campo(conn, pid, Campo("tasa", None, "sin_dato", "", "regla:bases_sin_tasa@1"), doc_id)


def html_a_texto(s: str) -> str:
    import html
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def enriquecer(conn, hoy: datetime.date | None = None, get: Callable[[str], bytes] = descargar,
               pausa: float = 0.3) -> dict:
    """Empareja las fichas abiertas de Cataluña con el CIDO. Devuelve un recuento para el registro."""
    hoy = hoy or datetime.date.today()
    cuenta = {"fichas": 0, "emparejadas": 0, "puestos": 0, "bases": 0, "fallos": 0, "motivos": {}}

    def motivo(m: str, organismo: str) -> None:
        cuenta["motivos"].setdefault(m, []).append(organismo)
    pendientes = [p for p in conn.execute(
        "SELECT p.id, p.organismo FROM proceso p WHERE p.ccaa='Cataluña' AND NOT EXISTS ("
        " SELECT 1 FROM anuncio a JOIN documento d ON d.id=a.documento_id WHERE a.proceso_id=p.id AND d.fuente='CIDO')"
    ).fetchall() if _abierta(conn, p["id"], hoy)]
    if not pendientes:
        return cuenta
    plazas = plazas_cido(get)
    por_organismo: dict[frozenset, list[dict]] = {}
    for a in plazas:
        por_organismo.setdefault(_clave_organismo(a.get("institucioDesenvolupat", "")), []).append(a)
    for p in pendientes:
        cuenta["fichas"] += 1
        candidatas = por_organismo.get(_clave_organismo(p["organismo"]), [])
        if not candidatas:
            motivo("organismo sin plazas en el CIDO", p["organismo"])
            continue
        textos_boe = [r["texto"] for r in conn.execute(
            "SELECT d.texto FROM anuncio a JOIN documento d ON d.id=a.documento_id "
            "WHERE a.proceso_id=? AND d.fuente='BOE'", (p["id"],))]
        citadas = {c for t in textos_boe for c in bases_citadas(t)}
        if not citadas:
            motivo("el BOE no cita bases en un boletín catalán", p["organismo"])
            continue
        puestos = [dict(r) for r in conn.execute(
            "SELECT id, denominacion, libre, discapacidad FROM puesto WHERE proceso_id=? ORDER BY id", (p["id"],))]
        # Primero las plazas cuyo nombre se parece a algún puesto de la ficha (un ayuntamiento tiene muchas).
        raices = [_raices(q["denominacion"]) for q in puestos]

        def parecido(a: dict) -> float:
            rc = _raices(a.get("titol", ""))
            return max((len(r & rc) / max(1, len(r | rc)) for r in raices), default=0)
        candidatas = sorted((a for a in candidatas if parecido(a) > 0), key=parecido, reverse=True)[:10]
        validas, bases = [], {}
        for a in candidatas:
            try:
                docs = documentos_de(a["id"], get)
                time.sleep(pausa)
            except Exception:  # noqa: BLE001 - un fallo de red no para el resto
                cuenta["fallos"] += 1
                continue
            iguales = [d for d in docs if (d.get("butlleti"), _fecha(d.get("dataPublicacio"))) in citadas]
            if iguales:
                validas.append(a)
                bases[a["id"]] = iguales[0]
        parejas = emparejar_puestos(puestos, validas)
        if not parejas:
            motivo("sin anuncio de bases igual en el CIDO" if not validas else
                   ("ficha sin puestos" if not puestos else "puestos sin pareja clara"),
                   f"{p['organismo']} | {[q['denominacion'] for q in puestos]} | "
                   f"{[c.get('titol') for c in (validas or candidatas)[:4]]} | {sorted(citadas)}")
            continue
        cuenta["emparejadas"] += 1
        for q, a in parejas:
            aplicar(conn, p["id"], q["id"], a, hoy)
            cuenta["puestos"] += 1
        try:
            leer_bases(conn, p["id"], bases[parejas[0][1]["id"]], get)
            cuenta["bases"] += 1
        except Exception:  # noqa: BLE001
            cuenta["fallos"] += 1
    return cuenta


def _abierta(conn, pid: int, hoy: datetime.date) -> bool:
    fl = registro.campo_vigente(conn, pid, "fecha_limite")
    return not fl or fl["valor"] is None or fl["valor"] >= hoy.isoformat()


def _fecha(s: str | None) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def informe(conn) -> list[dict]:
    """Qué ha aportado el CIDO a cada ficha (para revisar a mano)."""
    out = []
    for p in conn.execute(
            "SELECT DISTINCT p.id, p.organismo FROM proceso p JOIN anuncio a ON a.proceso_id=p.id "
            "JOIN documento d ON d.id=a.documento_id WHERE d.fuente='CIDO'"):
        fila = {"organismo": p["organismo"], "puestos": [], "tasa": registro.campo_vigente(conn, p["id"], "tasa"),
                "fecha_limite": registro.campo_vigente(conn, p["id"], "fecha_limite"),
                "documentos": [dict(d) for d in conn.execute(
                    "SELECT d.fuente, d.referencia, d.url FROM anuncio a JOIN documento d ON d.id=a.documento_id "
                    "WHERE a.proceso_id=?", (p["id"],))]}
        for q in conn.execute("SELECT id, denominacion FROM puesto WHERE proceso_id=?", (p["id"],)):
            fila["puestos"].append({"denominacion": q["denominacion"],
                                    "grupo": registro.campo_vigente(conn, p["id"], "grupo", q["id"]),
                                    "titulacion": registro.campo_vigente(conn, p["id"], "titulacion", q["id"])})
        out.append(fila)
    return out


if __name__ == "__main__":
    import argparse
    import sqlite3
    ap = argparse.ArgumentParser(description="Completa las fichas de Cataluña con el CIDO")
    ap.add_argument("--registro", default="datos/registro.sqlite")
    ap.add_argument("--informe", help="escribe aquí, en JSON, lo aportado a cada ficha")
    a = ap.parse_args()
    c = sqlite3.connect(a.registro)
    c.row_factory = sqlite3.Row
    r = enriquecer(c)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    c.commit()
    if a.informe:
        with open(a.informe, "w", encoding="utf-8") as f:
            json.dump(informe(c), f, ensure_ascii=False, indent=1, default=str)
