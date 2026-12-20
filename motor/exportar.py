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

from . import catalogo, historico, registro
from .extractores.boe import sync_boe

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(RAIZ, "data", "fichas.json")
VERSION_ESQUEMA = 1


def _dato(conn, pid: int, nombre: str, puesto_id: int | None = None) -> dict | None:
    c = registro.campo_vigente(conn, pid, nombre, puesto_id)
    if c is None or c["confianza"] == "sin_dato":
        return None
    d = {"valor": c["valor"], "confianza": c["confianza"]}
    if c.get("notas"):
        d["nota"] = c["notas"]
    if c["cita"]:
        d["cita"] = c["cita"]
    if c["documento_id"]:
        doc = conn.execute("SELECT referencia, fuente, url FROM documento WHERE id=?", (c["documento_id"],)).fetchone()
        d["documento"], d["fuente"] = doc["referencia"], doc["fuente"]
        if doc["url"]:
            d["url"] = doc["url"]
    return d


def _motivo(conn, pid: int, nombre: str) -> str:
    """Por qué falta un dato, tal como lo dejó la regla que intentó leerlo."""
    c = registro.campo_vigente(conn, pid, nombre)
    if c is None or c["confianza"] != "sin_dato":
        return ""
    return "; ".join(c["notas"])


def _nota_tasa(conn, pid: int) -> dict | None:
    """Las bases se han leído y no mencionan tasa: se dice así, con el enlace a las bases."""
    c = registro.campo_vigente(conn, pid, "tasa")
    if not c or c["confianza"] != "sin_dato" or not c["documento_id"] or not c["extractor"].startswith("regla:bases_sin_tasa"):
        return None
    doc = conn.execute("SELECT fuente, url FROM documento WHERE id=?", (c["documento_id"],)).fetchone()
    return {"texto": "Las bases no fijan tasa", "fuente": doc["fuente"], "url": doc["url"]}


NOMBRE_TITULO_RX = (
    re.compile(r"\ben\s+(?:la|el)\s+((?:Escala|Cuerpo)\s+[^,.]+)", re.I),
    # «pruebas selectivas de acceso, por el sistema general de acceso libre, a la Escala Técnica Superior de X»
    re.compile(r"\ba\s+(?:la|las)\s+(Escalas?\s+[^.]{3,120}?)(?:\.|,\s+(?:por|mediante|convocad|en\s+el\s+marco|de\s+la\s+Universi)|$)", re.I),
    re.compile(r"personal\s+laboral\s+fijo,?\s+(?:en\s+(?:la|el)\s+)?([^,.]{4,80})\.?$", re.I),
    re.compile(r"\b(?:ingreso|acceso)\s+(?:y\s+acceso\s+)?a\s+la\s+(funci[oó]n\s+p[uú]blica\s+docente)", re.I),
    re.compile(r"\ben\s+los\s+(Cuerpos\s+de\s+[^.]{4,120}?)(?:\.|,\s+(?:y|as[ií])\b|$)", re.I),
    # «...de plazas de personal laboral del Grupo IVA.» / «como personal laboral fijo en los grupos profesionales M1, E2 y E1, sujetos al...»
    re.compile(r"\b(personal\s+laboral(?:\s+fijo)?(?:\s+(?:del?|de\s+la|en\s+los?)\s+[^.]{2,70}?)?)(?:,\s+sujet|,\s+Grupo|\.?$)", re.I),
)
VARIAS_CATEGORIAS_RX = re.compile(r"^Las\s+categor[ií]as\s+de\s+", re.I)


def nombre_desde_titulo(titulo: str) -> str:
    n = sync_boe.puesto_desde_titulo(titulo)
    if n and VARIAS_CATEGORIAS_RX.match(n):
        # «plazas de las categorías de Calefactor/a, de Carpintero/a, de Electricista...»: son varias.
        estatutario = "Personal estatutario: " if re.search(r"personal\s+estatutario", titulo, re.I) else ""
        return f"{estatutario}{VARIAS_CATEGORIAS_RX.sub('', n)} y otras categorías"
    if n:
        return n
    for rx in NOMBRE_TITULO_RX:
        m = rx.search(titulo)
        if m:
            t = m.group(1).strip()
            return t[0].upper() + t[1:]
    return "Proceso selectivo"


# Una convocatoria sin fecha límite conocida (el plazo cuenta desde otro boletín) no puede quedarse
# «abierta» para siempre: pasado este tiempo desde su último anuncio en el BOE se da por cerrada.
DIAS_SIN_FECHA = 45


def estado(fecha_limite: dict | None, hoy: datetime.date, ultimo_anuncio: str = "") -> str:
    if not fecha_limite:
        if ultimo_anuncio and (hoy - datetime.date.fromisoformat(ultimo_anuncio)).days > DIAS_SIN_FECHA:
            return "cerrado"
        return "abierto_sin_fecha"
    fin = datetime.date.fromisoformat(fecha_limite["valor"])
    return "abierto" if fin >= hoy else "cerrado"


PAPELES_PLAZO = ("extracto", "convocatoria", "correccion", "ampliacion")


def _boe_url(ref: str) -> str:
    return f"https://www.boe.es/diario_boe/txt.php?id={ref}"


def del_historico(hist, f: dict) -> dict:
    """Fecha de examen real (anunciada en el BOE después de la convocatoria) y, si falta un dato,
    su aproximación según las convocatorias anteriores del mismo cuerpo, marcada como tal."""
    out: dict = {"fecha_examen": None, "prevision_examen": None, "temas_aprox": None}
    if hist is None:
        return out
    convs = [d["referencia"] for d in f["documentos"]
             if d["fuente"] == "BOE" and d["papel"] in ("extracto", "convocatoria")]
    denominacion = f["puestos"][0]["denominacion"] if len(f["puestos"]) == 1 else ""
    for ref in convs:
        ex = historico.examenes_de(hist, ref, denominacion)
        if ex:
            x = ex[0]  # el anuncio más reciente manda (una corrección puede cambiar la fecha)
            out["fecha_examen"] = {"valor": x.fecha, "confianza": "verificado", "cita": x.cita, "fuente": "BOE",
                                   "documento": x.referencia, "url": _boe_url(x.referencia), "publicado": x.publicado,
                                   **({"nota": x.notas} if x.notas else {})}
            break
    if not denominacion and not f["puestos"]:
        denominacion = nombre_desde_titulo(f["titulo"])
        if denominacion == "Proceso selectivo":
            return out
    if not denominacion:
        return out
    clave = historico.clave(denominacion, f["organismo"], f["ambito"], f["titulo"] if len(f["puestos"]) <= 1 else "")
    previas = historico.anteriores(hist, clave, f["publicado"] or "9999")
    if not previas:
        return out
    if not out["fecha_examen"]:
        pr = historico.prevision_examen(f["publicado"], previas)
        if pr:
            out["prevision_examen"] = {**pr, "confianza": "orientativo"}
    if not f.get("temas"):
        con_temas = next((a for a in previas if a.temas), None)
        if con_temas:
            out["temas_aprox"] = {"valor": con_temas.temas, "confianza": "orientativo",
                                  "convocatoria": con_temas.referencia, "publicado": con_temas.publicado,
                                  "url": _boe_url(con_temas.referencia)}
    return out


FUNCIONARIO_LOCAL_RX = re.compile(r"escala\s+de\s+administraci[oó]n\s+(?:general|especial)|habilitaci[oó]n\s+(?:de\s+car[aá]cter\s+)?nacional", re.I)
LABORAL_RX = re.compile(r"personal\s+laboral|laboral\s+fij", re.I)


def temas_minimo(conn, pid: int, f: dict) -> dict | None:
    """Referencia legal cuando las bases no traen temario: el mínimo de temas del RD 896/1991 para
    funcionarios de la Administración local, según el grupo. Solo si el puesto es de funcionario
    (escala de Administración general o especial) y el grupo se conoce."""
    if f["ambito"] != "Local" or f.get("temas") or len(f["puestos"]) != 1:
        return None
    g = (f["puestos"][0].get("grupo") or {}).get("valor")
    if g not in catalogo.TEMAS_MINIMOS_LOCAL:
        return None
    textos = " ".join(r["texto"] for r in conn.execute(
        "SELECT d.texto FROM anuncio a JOIN documento d ON d.id=a.documento_id WHERE a.proceso_id=? AND d.fuente='BOE'", (pid,)))
    if LABORAL_RX.search(textos) or not FUNCIONARIO_LOCAL_RX.search(textos):
        return None
    return {"valor": catalogo.TEMAS_MINIMOS_LOCAL[g], "grupo": g, "confianza": "orientativo",
            "norma": "Real Decreto 896/1991, art. 8.3", "url": catalogo.FUENTE_TEMAS_MINIMOS}


# Comunidades con lengua cooficial: sus administraciones suelen exigir o valorar conocerla.
LENGUA_CCAA = {"Cataluña": "catalán", "Comunitat Valenciana": "valenciano", "Comunidad Valenciana": "valenciano",
               "Illes Balears": "catalán", "Islas Baleares": "catalán", "Baleares": "catalán", "País Vasco": "euskera",
               "Galicia": "gallego", "Navarra": "euskera (zona vascófona)",
               "Comunidad Foral de Navarra": "euskera (zona vascófona)"}
LENGUA_RX = re.compile(r"\b(valenciano|catal[aá]n|euskera|gallego|aran[eé]s)\b|perfil(?:es)?\s+ling[uü][ií]stic|"
                       r"lenguas?\s+(?:oficiales?\s+propias?|cooficial(?:es)?)", re.I)
LENGUA_REQUISITO_RX = re.compile(r"requisit|exig|perfil(?:es)?\s+ling[uü][ií]stic|deber[aá]n?\s+acreditar", re.I)
LENGUA_MERITO_RX = re.compile(r"m[eé]rito|valora(?:ci[oó]n|r[aá])|puntua", re.I)


def idioma(conn, pid: int, ccaa: str) -> dict | None:
    """Conocimiento de la lengua cooficial. Verificado si el anuncio lo dice (requisito, perfil
    lingüístico o mérito); orientativo si la ficha es de una comunidad con lengua cooficial y el
    anuncio no lo menciona (las bases del boletín autonómico o provincial lo concretan)."""
    for r in conn.execute("SELECT d.texto, d.referencia, d.fuente, d.url FROM anuncio a JOIN documento d ON d.id=a.documento_id "
                          "WHERE a.proceso_id=? ORDER BY d.fecha_pub", (pid,)):
        for frase in re.split(r"(?<=[.;:])\s+|\n", r["texto"]):
            m = LENGUA_RX.search(frase)
            if not m or len(frase) > 600 or re.search(r"Bolet[ií]n|Diari\s+Oficial|Butllet[ií]", frase, re.I):
                continue
            lengua = (m.group(1) or "").lower() or LENGUA_CCAA.get(ccaa, "lengua cooficial")
            tipo = "requisito" if LENGUA_REQUISITO_RX.search(frase) else "mérito" if LENGUA_MERITO_RX.search(frase) else "mención"
            if tipo == "mención":
                continue
            return {"valor": {"lengua": lengua, "tipo": tipo}, "confianza": "verificado", "cita": frase.strip(),
                    "documento": r["referencia"], "fuente": r["fuente"], **({"url": r["url"]} if r["url"] else {})}
    if ccaa in LENGUA_CCAA:
        return {"valor": {"lengua": LENGUA_CCAA[ccaa], "tipo": "posible"}, "confianza": "orientativo",
                "nota": [f"en {ccaa} las bases suelen exigir o valorar el {LENGUA_CCAA[ccaa]}; el anuncio no lo dice"]}
    return None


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
            "regimen": q["regimen"] or p["regimen"],
        })
        g = puestos[-1]["grupo"]
        # Solo funcionarios: el personal laboral cobra por convenio, no por estas tablas.
        laboral = puestos[-1]["regimen"] == "Laboral"
        puestos[-1]["salario"] = None if laboral or not g or not puestos[-1]["sueldo_base"] \
            else catalogo.salario_orientativo(g["valor"])
    regs = sorted({q["regimen"] for q in puestos if q["regimen"]} | ({p["regimen"]} if p["regimen"] else set()))
    docs = [dict(d) for d in conn.execute(
        "SELECT d.referencia, d.fuente, d.fecha_pub, d.titulo, d.url, a.papel FROM anuncio a "
        "JOIN documento d ON d.id=a.documento_id WHERE a.proceso_id=? ORDER BY d.fecha_pub, d.id", (pid,))]
    fecha_limite = _dato(conn, pid, "fecha_limite")
    pendientes = conn.execute("SELECT COUNT(*) n FROM revision WHERE proceso_id=? AND resuelta=0",
                              (pid,)).fetchone()["n"]
    boe = [d for d in docs if d["fuente"] == "BOE"] or docs
    titulo = boe[0]["titulo"] if boe else ""
    nombre = " · ".join(q["denominacion"] for q in puestos[:3])
    if len(puestos) > 3:
        nombre += f" y {len(puestos) - 3} más"
    out = {
        "slug": p["slug"],
        "nombre": nombre or nombre_desde_titulo(titulo),
        "organismo": p["organismo"],
        "ambito": p["ambito"],
        "provincia": p["provincia"],
        "ccaa": p["ccaa"],
        "regimen": p["regimen"] or (regs[0] if len(regs) == 1 else ""),
        # Tipos de personal de los puestos: un anuncio local puede mezclar funcionarios y laborales.
        "regimenes": regs,
        "titulo": titulo,
        "publicado": boe[0]["fecha_pub"] if boe else "",
        "puestos": puestos,
        "plazas_libre": _dato(conn, pid, "plazas_libre"),
        "plazas_discapacidad": _dato(conn, pid, "plazas_discapacidad"),
        # Total del resumen del BOE cuando no separa turnos: se enseña con la etiqueta «Total».
        "plazas_total": _dato(conn, pid, "plazas_total"),
        "plazas_motivo": _motivo(conn, pid, "plazas_libre"),
        "plazo": _dato(conn, pid, "plazo"),
        "fecha_limite": fecha_limite,
        "tasa": _dato(conn, pid, "tasa"),
        "tasa_nota": _nota_tasa(conn, pid),
        "temas": _dato(conn, pid, "temas"),
        "examen": _dato(conn, pid, "examen"),
        "inscripcion": _dato(conn, pid, "inscripcion"),
        "bases": next((d["url"] for d in docs if d["papel"] == "bases" and d["url"]), ""),
        "estado": estado(fecha_limite, hoy, max((d["fecha_pub"] for d in boe if d["papel"] in PAPELES_PLAZO), default="")),
        "documentos": docs,
        "avisos": pendientes,
    }
    out["temas_minimo"] = temas_minimo(conn, pid, out)
    out["idioma"] = idioma(conn, pid, p["ccaa"])
    return out


DIRECCIONES = os.path.join(RAIZ, "datos", "direcciones.json")


def _clave_direccion(f: dict, compartida: bool) -> str:
    """Identidad de una ficha que no depende de las reglas: la disposición del BOE que la convoca y,
    si esa disposición da varias fichas (una por cuerpo), su nombre."""
    ref = next((d["referencia"] for d in f["documentos"] if d.get("fuente", "BOE") == "BOE"), "")
    if not ref:
        # Convocatorias autonómicas: el registro del buscador de empleo público (PAG) que la creó.
        ref = next((f"PAG-{d['referencia']}" for d in f["documentos"] if d.get("fuente") == "PAG"), "")
    if not ref:
        return ""
    return f"{ref}|{re.sub(r'[^a-z0-9]+', ' ', f['nombre'].lower()).strip()}" if compartida else ref


def fijar_direcciones(conn, fichas: list[dict], ruta: str) -> int:
    """Cuando cambian las reglas el registro se rehace y las fichas pueden recibir otra dirección
    (otro nombre, otro orden). Aquí se recuerda la primera dirección que tuvo cada ficha y se le
    devuelve, para que un enlace guardado o compartido siga funcionando. Devuelve cuántas se han repuesto."""
    try:
        with open(ruta, encoding="utf-8") as fh:
            mapa = json.load(fh)
    except (OSError, ValueError):
        mapa = {}
    refs: dict[str, int] = {}
    for f in fichas:
        r = _clave_direccion(f, False)
        refs[r] = refs.get(r, 0) + 1
    en_uso = {f["slug"] for f in fichas}
    repuestas = 0
    for f in fichas:
        r = _clave_direccion(f, False)
        clave = _clave_direccion(f, refs.get(r, 0) > 1)
        if not clave:
            continue
        antigua = mapa.get(clave)
        if antigua and antigua != f["slug"] and antigua not in en_uso:
            conn.execute("UPDATE proceso SET slug=? WHERE slug=?", (antigua, f["slug"]))
            en_uso.discard(f["slug"])
            en_uso.add(antigua)
            f["slug"] = antigua
            repuestas += 1
        elif not antigua:
            mapa[clave] = f["slug"]
    conn.commit()
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(mapa, fh, ensure_ascii=False, indent=0, sort_keys=True)
    os.replace(ruta + ".tmp", ruta)
    return repuestas


def exportar(conn, salida: str = SALIDA, hoy: datetime.date | None = None, hist=None,
             direcciones: str | None = None) -> int:
    hoy = hoy or datetime.date.today()
    fichas = [ficha(conn, p, hoy) for p in conn.execute("SELECT * FROM proceso ORDER BY id DESC").fetchall()]
    if direcciones is None and os.path.abspath(salida) == os.path.abspath(SALIDA):
        direcciones = DIRECCIONES
    if direcciones:
        fijar_direcciones(conn, fichas, direcciones)
    if hist is not None:
        historico.olvidar_indice(hist)
    for f in fichas:
        f.update(del_historico(hist, f))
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
