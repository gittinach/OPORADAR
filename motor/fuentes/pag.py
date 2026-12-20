"""Convocatorias de las comunidades autónomas desde el buscador de empleo público del Punto de Acceso
General (administracion.gob.es, Ministerio para la Transformación Digital y de la Función Pública).

Las oposiciones de las comunidades autónomas no se publican en el BOE, sino en el boletín de cada
comunidad (BOJA, BOPV, BOCYL...). El buscador del Punto de Acceso General (PAG) las recoge de todos
esos boletines y las exporta en XML sin clave: cada registro es un cuerpo o categoría, con sus plazas
libres y de discapacidad, el plazo, el grupo, la titulación y el enlace a la disposición en su boletín.

Cada ejecución descarga las convocatorias autonómicas de acceso libre con el plazo abierto (unas
50, ~200 KB) y crea una ficha por registro. Un registro que se vuelve a descargar con datos distintos
(un plazo ampliado, plazas corregidas) actualiza su ficha y conserva su dirección.

El registro del PAG se guarda como documento propio (fuente «PAG»), escrito en frases fijas a partir
de sus campos: cada dato de la ficha cita su frase y la web lo sella como «PAG». La disposición del
boletín autonómico se guarda también como documento (título y enlace), sin texto: las bases y la
tasa se leerán de ahí más adelante.

Si el recolector del BOE ya creó la ficha de la misma convocatoria (las de docentes se anuncian también
en el BOE), el registro del PAG no crea otra: le añade el fin de plazo y, si falta, el número de plazas.

Se descartan: bolsas de empleo, contrataciones temporales e interinidades, registros sin plazas y
convocatorias que también se publican en el BOE (de esas ya se encarga el recolector del BOE).
"""
from __future__ import annotations

import datetime
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Callable

from .. import catalogo, registro
from ..citas import Campo, MESES, validar
from ..textos import normalizar, sin_tildes

VERSION = "pag@1"
NOMBRE = "PAG"
EXPORTAR = "https://administracion.gob.es/content/sling/endpoints/pag/front-elastic/empleo-elastic/exportar"
DETALLE = "https://administracion.gob.es/empleopublico/resultados-empleo/detalle-empleo?selectorget={id}&selectorServicio=bolsa_empleo"
UA = {"User-Agent": "oporadar/1.0 (+https://github.com/gittinach/oporadar)",
      "Content-Type": "application/x-www-form-urlencoded"}

# Filtros del formulario del buscador. El filtro de fechas no tiene efecto en la exportación; el de
# plazo sí. Sin los tamaños, la exportación devuelve solo los 10 primeros registros.
FILTROS = {
    "type": "xml",
    "pag_viaGrupo": "2",                     # acceso libre (1 = promoción interna)
    "pag_administracionConvoncante": "2",    # Comunidad Autónoma (sic: «Convoncante» en el formulario)
    "pag_tipoPlazo": "1",                    # plazo abierto
    "p": "0", "pag_desde": "0",
    **{k: "10000" for k in ("exportSize", "pag_tam", "tam", "numRegistrosMostrar", "p.limit")},
}

VIAS_FUERA = {"CONTRATACION TEMPORAL", "INTERINIDAD"}
GRUPOS = {"A1", "A2", "B", "C1", "C2", "AP", "E"}
# «grupoid» del PAG es el nivel de titulación; en funcionarios coincide con el subgrupo. Solo los
# comprobados (Madrid A1 = 1, Asturias A2 = 2, Madrid C1 = 4, Baleares C2 = 5).
GRUPO_POR_NIVEL = {"1": "A1", "2": "A2", "4": "C1", "5": "C2"}
TITULACION_VAGA_RX = re.compile(r"^\s*(?:ver\b|v[eé]ase|seg[uú]n|consultar|sin\s+determinar|no\s+se\s+exige)", re.I)

# Nombre de la comunidad en el PAG → (nombre en la web, Administración que convoca).
COMUNIDADES = {
    "ANDALUCIA": ("Andalucía", "Junta de Andalucía"),
    "ARAGON": ("Aragón", "Gobierno de Aragón"),
    "ASTURIAS, PRINCIPADO DE": ("Principado de Asturias", "Principado de Asturias"),
    "BALEARS, ILLES": ("Illes Balears", "Govern de les Illes Balears"),
    "CANARIAS": ("Canarias", "Gobierno de Canarias"),
    "CANTABRIA": ("Cantabria", "Gobierno de Cantabria"),
    "CASTILLA Y LEON": ("Castilla y León", "Junta de Castilla y León"),
    "CASTILLA - LA MANCHA": ("Castilla-La Mancha", "Junta de Comunidades de Castilla-La Mancha"),
    "CASTILLA-LA MANCHA": ("Castilla-La Mancha", "Junta de Comunidades de Castilla-La Mancha"),
    "CATALUNA": ("Cataluña", "Generalitat de Catalunya"),
    "COMUNITAT VALENCIANA": ("Comunitat Valenciana", "Generalitat Valenciana"),
    "EXTREMADURA": ("Extremadura", "Junta de Extremadura"),
    "GALICIA": ("Galicia", "Xunta de Galicia"),
    "MADRID, COMUNIDAD DE": ("Comunidad de Madrid", "Comunidad de Madrid"),
    "MURCIA, REGION DE": ("Región de Murcia", "Región de Murcia"),
    "NAVARRA, COMUNIDAD FORAL DE": ("Comunidad Foral de Navarra", "Gobierno de Navarra"),
    "PAIS VASCO": ("País Vasco", "Gobierno Vasco"),
    "RIOJA, LA": ("La Rioja", "Gobierno de La Rioja"),
    "CIUDAD DE CEUTA": ("Ceuta", "Ciudad de Ceuta"),
    "CIUDAD DE MELILLA": ("Melilla", "Ciudad de Melilla"),
}
# Comunidades de una sola provincia: la ficha lleva también la provincia.
PROVINCIA_UNICA = {"Principado de Asturias": "Asturias", "Illes Balears": "Illes Balears", "Cantabria": "Cantabria",
                   "Comunidad de Madrid": "Madrid", "Región de Murcia": "Murcia",
                   "Comunidad Foral de Navarra": "Navarra", "La Rioja": "La Rioja", "Ceuta": "Ceuta", "Melilla": "Melilla"}

# Nombre del boletín en el PAG → sigla (la web muestra la sigla en la lista de anuncios).
BOLETINES = (
    (r"junta de andalucia", "BOJA"),
    (r"de aragon", "BOA"),
    (r"principado de asturias", "BOPA"),
    (r"islas baleares|illes balears", "BOIB"),
    (r"de canarias", "BOC"),
    (r"de cantabria", "BOC Cantabria"),
    (r"castilla y leon", "BOCYL"),
    (r"castilla.{0,3}la mancha", "DOCM"),
    (r"generalitat de catalunya", "DOGC"),
    (r"comunitat valenciana|generalitat valenciana", "DOGV"),
    (r"de extremadura", "DOE"),
    (r"de galicia", "DOG"),
    (r"comunidad de madrid", "BOCM"),
    (r"region de murcia", "BORM"),
    (r"de navarra", "BON"),
    (r"pais vasco", "BOPV"),
    (r"de la rioja", "BOR"),
    (r"ciudad de ceuta", "BOCCE"),
    (r"ciudad de melilla", "BOME"),
    (r"del estado", "BOE"),
)


def _clave(texto: str) -> str:
    return re.sub(r"\s+", " ", sin_tildes(normalizar(texto or "")).upper()).strip()


def sigla_boletin(nombre: str) -> str:
    t = _clave(nombre).lower()
    return next((s for rx, s in BOLETINES if re.search(rx, t)), (nombre or "Boletín autonómico").strip())


def descargar(filtros: dict | None = None, timeout: int = 120) -> bytes:
    datos = urllib.parse.urlencode(filtros or FILTROS).encode()
    req = urllib.request.Request(EXPORTAR, data=datos, headers=UA, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(40_000_000)


def _fecha(s: str) -> datetime.date | None:
    m = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})", s or "")
    return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


def _txt(e: ET.Element, tag: str) -> str:
    x = e.find(tag)
    return re.sub(r"\s+", " ", (x.text or "")).strip() if x is not None else ""


def _int(s: str) -> int | None:
    return int(s) if re.fullmatch(r"\d+", s or "") else None


def leer(xml: bytes) -> list[dict]:
    """Registros de la exportación XML del PAG, con los campos que se usan."""
    inicio = xml.find(b"<?xml")
    raiz = ET.fromstring(xml[inicio if inicio >= 0 else 0:])
    out = []
    for c in raiz:
        if len(c) < 4:
            continue
        disps = [{"descripcion": _txt(d, "descripcion"), "fuente": _txt(d, "fuente"),
                  "fecha": _fecha(_txt(d, "fechapublicacion")) or _fecha(_txt(d, "fechadisposicion")),
                  "url": _txt(d, "masinformacion"), "id": _txt(d, "id")} for d in c.findall("disposiciones")]
        plazos = [{"inicio": _fecha(_txt(p, "fechainicio")), "fin": _fecha(_txt(p, "fechafin")),
                   "texto": _txt(p, "masinformacion")} for p in c.findall("plazos")]
        out.append({
            "id": _txt(c, "id") or _txt(c, "referencia"),
            "titulo": _txt(c, "titulo"), "cuerpo": _txt(c, "cuerpo"), "descripcion": _txt(c, "descripcion"),
            "comunidad": _txt(c, "comunidadautonoma"), "provincia": _txt(c, "provincia"),
            "organo": _txt(c, "organo"), "unidad": _txt(c, "unidad"),
            "seleccion": _txt(c, "seleccion"), "via": _txt(c, "via"), "tipo": _txt(c, "tipoconvocatoria"),
            "diario": _txt(c, "diariopublicacion"), "publicado": _fecha(_txt(c, "fechapublicacion")),
            "plazas": _txt(c, "plazas"), "convocadas": _int(_txt(c, "plazasconvocadas")),
            "libres": _int(_txt(c, "plazaslibres")),
            "disc_general": _int(_txt(c, "plazasdiscapacidadgeneral")),
            "codigo_grupo": _txt(c, "codigogrupo").upper(), "nivel": _txt(c, "grupoid"),
            "titulacion": _txt(c, "titulacion"), "info": _txt(c, "pruebasselectivas"),
            "disposiciones": disps, "plazos": plazos,
        })
    return out


def motivo_descarte(r: dict) -> str:
    """'' si el registro es una convocatoria de acceso libre que interesa; si no, por qué no."""
    if _clave(r["tipo"]) != "CONVOCATORIA":
        return "bolsa de empleo"
    if _clave(r["via"]) in VIAS_FUERA:
        return f"{r['via'].lower()}"
    if not r["convocadas"] and not r["libres"]:
        return "sin plazas"
    if any(sigla_boletin(d["fuente"]) == "BOE" for d in r["disposiciones"]):
        return "publicada también en el BOE"
    if not r["disposiciones"]:
        return "sin disposición"
    return ""


def fecha_larga(d: datetime.date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def fin_de_plazo(r: dict) -> datetime.date | None:
    fines = [p["fin"] for p in r["plazos"] if p["fin"]]
    return max(fines) if fines else None


def frases(r: dict) -> dict[str, str]:
    """Frases fijas del documento PAG; cada dato de la ficha cita una de ellas."""
    f = {"cabecera": f"Convocatoria {r['id']} del buscador de empleo público del Punto de Acceso General.",
         "cuerpo": f"Cuerpo o categoría: {r['titulo'] or r['cuerpo']}."}
    if r["plazas"]:
        f["plazas"] = f"Plazas: {r['plazas']}."
    if r["libres"]:
        f["libres"] = f"Plazas de acceso libre: {r['libres']}."
    if r["disc_general"]:
        f["discapacidad"] = f"Plazas reservadas a personas con discapacidad general: {r['disc_general']}."
    if r["codigo_grupo"]:
        f["grupo"] = f"Grupo: {r['codigo_grupo']}."
    if r["titulacion"]:
        f["titulacion"] = f"Titulación: {r['titulacion']}"
    fin = fin_de_plazo(r)
    if fin:
        ini = next((p["inicio"] for p in r["plazos"] if p["fin"] == fin and p["inicio"]), None)
        f["plazo"] = (f"Plazo de presentación: del {fecha_larga(ini)} al {fecha_larga(fin)}." if ini
                      else f"Plazo de presentación: hasta el {fecha_larga(fin)}.")
    f["personal"] = f"Personal: {r['seleccion'].lower()}; vía: {r['via'].lower()}."
    f["organo"] = f"Órgano convocante: {', '.join(x for x in (r['organo'], r['unidad']) if x)}."
    f["publicacion"] = "Publicada en: " + "; ".join(
        f"{d['fuente']}{', ' + fecha_larga(d['fecha']) if d['fecha'] else ''}: {d['descripcion']}" for d in r["disposiciones"])
    return f


def texto_documento(r: dict) -> str:
    return "\n".join(frases(r).values())


def _nombre_puesto(titulo: str) -> str:
    t = (titulo or "").strip()
    if t and t == t.upper():
        t = t.lower()
    return t[:1].upper() + t[1:] if t else "Proceso selectivo"


def _regimen(seleccion: str, codigo_grupo: str = "", via: str = "") -> str:
    s = _clave(seleccion)
    if "FUNCIONARIO" in s:
        return "Funcionario"
    if "LABORAL" in s:
        return "Laboral"
    if "ESTATUTARIO" in s:
        return "Estatutario"
    # Sin dato de personal: los grupos GP1-GP5 son de convenio (laborales); la vía «estatutaria», sanidad.
    if (codigo_grupo or "").upper().startswith("GP"):
        return "Laboral"
    if "ESTATUTARI" in _clave(via):
        return "Estatutario"
    return ""


def lugar(r: dict) -> tuple[str, str, str]:
    """(nombre de la comunidad para la web, Administración que convoca, provincia)."""
    ccaa, admin = COMUNIDADES.get(_clave(r["comunidad"]), (r["comunidad"].title(), r["comunidad"].title()))
    provincia = PROVINCIA_UNICA.get(ccaa, "")
    return ccaa, admin, provincia


def organismo_de(r: dict) -> str:
    _, admin, _ = lugar(r)
    organo = r["organo"] or r["unidad"]
    return f"{admin}. {organo}" if organo and _clave(admin) not in _clave(organo) else (organo or admin)


def _campo(conn, pid: int, campo: Campo, doc_id: int | None, texto: str, puesto_id: int | None = None) -> None:
    registro.guardar_campo(conn, pid, validar(campo, texto) if campo.confianza == "verificado" else campo,
                           doc_id if campo.confianza == "verificado" else None, puesto_id)


def _documentos(conn, r: dict) -> tuple[int, list[int]]:
    """Guarda el registro del PAG y las disposiciones de su boletín. (id del PAG, ids de disposiciones)."""
    # La disposición va antes que el registro del PAG: la ficha toma de ella el título y la fecha.
    disp_ids = []
    for d in r["disposiciones"]:
        f = (d["fecha"] or r["publicado"] or datetime.date.today()).isoformat()
        ref = d["url"] or f"PAG-disposicion-{d['id']}"
        disp_ids.append(registro.guardar_documento(conn, sigla_boletin(d["fuente"]), ref, f, d["descripcion"],
                                                   titulo=d["descripcion"], url=d["url"]))
    fecha = (r["disposiciones"][0]["fecha"] or r["publicado"] or datetime.date.today()).isoformat()
    pag_id = registro.guardar_documento(conn, "PAG", r["id"], fecha, texto_documento(r), titulo=r["titulo"],
                                        url=DETALLE.format(id=urllib.parse.quote(r["id"])))
    return pag_id, disp_ids


def _datos(conn, pid: int, puesto_id: int, r: dict, doc_id: int) -> None:
    """Plazas, grupo, titulación, sueldo orientativo y fin de plazo, cada uno con su frase."""
    texto = texto_documento(r)
    fr = frases(r)
    if r["libres"]:
        c = Campo("plazas_libre", r["libres"], "verificado", fr["libres"], VERSION)
        _campo(conn, pid, c, doc_id, texto, puesto_id)
        _campo(conn, pid, c, doc_id, texto)
    else:
        _campo(conn, pid, Campo.vacio("plazas_libre", "el PAG no separa las plazas libres", VERSION), None, texto, puesto_id)
    if r["disc_general"]:
        _campo(conn, pid, Campo("plazas_discapacidad", r["disc_general"], "verificado", fr["discapacidad"], VERSION),
               doc_id, texto, puesto_id)
    grupo, cita = "", ""
    if r["codigo_grupo"] in GRUPOS:
        grupo, cita = ("AP" if r["codigo_grupo"] == "E" else r["codigo_grupo"]), fr["grupo"]
    else:
        cuerpo = catalogo.cuerpo_de(r["titulo"])
        if cuerpo and cuerpo.grupo:
            grupo = cuerpo.grupo
        elif _regimen(r["seleccion"], r["codigo_grupo"], r["via"]) == "Funcionario":
            grupo = GRUPO_POR_NIVEL.get(r["nivel"], "")
    if grupo:
        conn.execute("UPDATE puesto SET grupo=? WHERE id=?", (grupo, puesto_id))
        _campo(conn, pid, Campo("grupo", grupo, "verificado" if cita else "orientativo", cita, VERSION),
               doc_id, texto, puesto_id)
    if r["titulacion"] and not TITULACION_VAGA_RX.search(r["titulacion"]):
        _campo(conn, pid, Campo("titulacion", r["titulacion"], "verificado", fr["titulacion"], VERSION),
               doc_id, texto, puesto_id)
    elif grupo and catalogo.titulacion_orientativa(grupo):
        _campo(conn, pid, Campo("titulacion", catalogo.titulacion_orientativa(grupo), "orientativo", "", "catalogo@1"),
               None, texto, puesto_id)
    if grupo and catalogo.sueldo_base_orientativo(grupo):
        _campo(conn, pid, Campo("sueldo", catalogo.sueldo_base_orientativo(grupo), "orientativo", "", "catalogo@1"),
               None, texto, puesto_id)
    fin = fin_de_plazo(r)
    if fin:
        _campo(conn, pid, Campo("fecha_limite", fin.isoformat(), "verificado", fr["plazo"], VERSION), doc_id, texto)
    else:
        _campo(conn, pid, Campo.vacio("fecha_limite", "el PAG no da fin de plazo", VERSION), None, texto)
    _campo(conn, pid, Campo.vacio("tasa", "el PAG no da la tasa; ver bases", VERSION), None, texto)


def _de_boe(conn, pid: int) -> bool:
    return bool(conn.execute("SELECT 1 FROM anuncio a JOIN documento d ON d.id=a.documento_id "
                             "WHERE a.proceso_id=? AND d.fuente='BOE' LIMIT 1", (pid,)).fetchone())


def proceso_de(conn, id_pag: str) -> int | None:
    fila = conn.execute("SELECT a.proceso_id FROM anuncio a JOIN documento d ON d.id=a.documento_id "
                        "WHERE d.fuente='PAG' AND d.referencia=? ORDER BY d.id DESC LIMIT 1", (id_pag,)).fetchone()
    return fila["proceso_id"] if fila else None


GENERICAS = {"cuerpo", "cuerpos", "escala", "escalas", "grupo", "personal", "plazas", "comunidad", "autonoma",
             "administracion", "especial", "general", "subgrupo", "categoria"}


def _raices(texto: str) -> set[str]:
    t = sin_tildes(normalizar(texto or ""))
    return {w[:6] for w in re.findall(r"[a-z]{5,}", t) if w not in GENERICAS}


ORGANO_GENERICAS = GENERICAS | {"consejeria", "conselleria", "departamento", "direccion", "servicio", "gobierno",
                                 "junta", "generalitat", "publica", "funcion", "recursos", "humanos", "personal"}


def _raices_organo(texto: str) -> set[str]:
    t = sin_tildes(normalizar(texto or ""))
    return {w[:6] for w in re.findall(r"[a-z]{5,}", t) if w not in ORGANO_GENERICAS}


def ficha_del_boe(conn, r: dict) -> int | None:
    """Ficha autonómica que ya creó el recolector del BOE para la misma convocatoria (las de docentes
    se anuncian también en el BOE aunque el PAG no lo diga): misma comunidad, publicada en los 60 días
    anteriores o posteriores, con todas las palabras del cuerpo del PAG en su título o sus puestos y con
    alguna palabra propia del órgano convocante en común («Educación»): «Oficial» de una fundación no
    es una convocatoria de las Escuelas Oficiales de Idiomas."""
    ccaa, _, _ = lugar(r)
    raices = _raices(r["titulo"] or r["cuerpo"])
    organo = _raices_organo(f"{r['organo']} {r['unidad']}")
    fecha = r["disposiciones"][0]["fecha"] or r["publicado"]
    if not raices or not organo or not fecha:
        return None
    for p in conn.execute(
            "SELECT DISTINCT p.id FROM proceso p JOIN anuncio a ON a.proceso_id=p.id JOIN documento d ON d.id=a.documento_id "
            "WHERE p.ambito='Autonómico' AND p.ccaa=? AND d.fuente='BOE' AND a.papel IN ('extracto','convocatoria') "
            "AND abs(julianday(d.fecha_pub) - julianday(?)) <= 60 ORDER BY p.id", (ccaa, fecha.isoformat())):
        textos = " ".join(x["t"] for x in conn.execute(
            "SELECT d.titulo t FROM anuncio a JOIN documento d ON d.id=a.documento_id WHERE a.proceso_id=? "
            "UNION ALL SELECT denominacion FROM puesto WHERE proceso_id=?", (p["id"], p["id"])))
        org = conn.execute("SELECT organismo FROM proceso WHERE id=?", (p["id"],)).fetchone()["organismo"]
        if raices <= _raices(textos) and organo & _raices_organo(f"{org} {textos}"):
            return p["id"]
    return None


def completar_boe(conn, pid: int, r: dict) -> None:
    """Añade a una ficha del BOE lo que le falta y el PAG sabe: el fin de plazo (el BOE de las
    autonómicas suele remitir al boletín de la comunidad) y las plazas si la ficha tiene un solo puesto."""
    pag_id, disp_ids = _documentos(conn, r)
    for d in disp_ids:
        conn.execute("INSERT OR IGNORE INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,?)", (pid, d, "bases"))
    conn.execute("INSERT OR IGNORE INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,?)", (pid, pag_id, "otro"))
    texto, fr = texto_documento(r), frases(r)
    fl = registro.campo_vigente(conn, pid, "fecha_limite")
    fin = fin_de_plazo(r)
    if fin and (fl is None or fl["confianza"] == "sin_dato" or fl["extractor"] == VERSION):
        _campo(conn, pid, Campo("fecha_limite", fin.isoformat(), "verificado", fr["plazo"], VERSION), pag_id, texto)
    puestos = conn.execute("SELECT id FROM puesto WHERE proceso_id=?", (pid,)).fetchall()
    pl = registro.campo_vigente(conn, pid, "plazas_libre")
    if r["libres"] and len(puestos) <= 1 and (pl is None or pl["confianza"] == "sin_dato" or pl["extractor"] == VERSION):
        c = Campo("plazas_libre", r["libres"], "verificado", fr["libres"], VERSION)
        _campo(conn, pid, c, pag_id, texto)
        if puestos:
            _campo(conn, pid, c, pag_id, texto, puestos[0]["id"])
            conn.execute("UPDATE puesto SET libre=? WHERE id=?", (r["libres"], puestos[0]["id"]))


def guardar(conn, r: dict) -> tuple[str, int]:
    """Crea la ficha de un registro, o la actualiza si el registro ha cambiado. Si el BOE ya trajo la misma
    convocatoria, completa esa ficha en vez de crear otra. ('nuevo'|'completado'|'actualizado'|'igual', id)."""
    pid = proceso_de(conn, r["id"])
    texto = texto_documento(r)
    if pid is not None:
        ultimo = conn.execute("SELECT texto FROM documento WHERE fuente='PAG' AND referencia=? ORDER BY id DESC LIMIT 1",
                              (r["id"],)).fetchone()
        if ultimo and ultimo["texto"] == texto:
            return "igual", pid
    boe = ficha_del_boe(conn, r) if pid is None else (pid if _de_boe(conn, pid) else None)
    if boe is not None:
        completar_boe(conn, boe, r)
        return ("completado" if pid is None else "actualizado"), boe
    pag_id, disp_ids = _documentos(conn, r)
    if pid is None:
        ccaa, _, provincia = lugar(r)
        nombre = _nombre_puesto(r["titulo"] or r["cuerpo"])
        anio = (r["disposiciones"][0]["fecha"] or r["publicado"] or datetime.date.today()).year
        pid = registro.crear_proceso(conn, organismo_de(r), "Autonómico", nombre, anio,
                                     provincia=provincia, ccaa=ccaa, regimen=_regimen(r["seleccion"], r["codigo_grupo"], r["via"]))
        cuerpo = catalogo.cuerpo_de(nombre)
        conn.execute("INSERT INTO puesto (proceso_id, denominacion, cuerpo, libre, discapacidad, regimen) VALUES (?,?,?,?,?,?)",
                     (pid, nombre, cuerpo.clave if cuerpo else "", r["libres"] or None, r["disc_general"] or None,
                      _regimen(r["seleccion"], r["codigo_grupo"], r["via"])))
        estado = "nuevo"
    else:
        conn.execute("UPDATE puesto SET libre=?, discapacidad=? WHERE proceso_id=?",
                     (r["libres"] or None, r["disc_general"] or None, pid))
        conn.execute("UPDATE proceso SET actualizado=datetime('now') WHERE id=?", (pid,))
        estado = "actualizado"
    for i, d in enumerate(disp_ids):
        conn.execute("INSERT OR IGNORE INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,?)",
                     (pid, d, "convocatoria" if i == 0 else "correccion"))
    conn.execute("INSERT OR IGNORE INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,?)", (pid, pag_id, "otro"))
    puesto_id = conn.execute("SELECT id FROM puesto WHERE proceso_id=? ORDER BY id LIMIT 1", (pid,)).fetchone()["id"]
    _datos(conn, pid, puesto_id, r, pag_id)
    return estado, pid


def recolectar(conn, get: Callable[[], bytes] = descargar) -> dict:
    """Descarga las convocatorias autonómicas abiertas y crea o actualiza sus fichas."""
    cuenta: dict = {"registros": 0, "nuevo": 0, "completado": 0, "actualizado": 0, "igual": 0, "descartes": {}}
    for r in leer(get()):
        cuenta["registros"] += 1
        motivo = motivo_descarte(r)
        if motivo:
            cuenta["descartes"][motivo] = cuenta["descartes"].get(motivo, 0) + 1
            continue
        estado, _ = guardar(conn, r)
        cuenta[estado] += 1
    conn.commit()
    return cuenta


def comprobar(get: Callable[[], bytes] = descargar) -> dict:
    """Para el vigilante: la exportación responde y trae convocatorias con sus campos."""
    try:
        regs = leer(get())
    except Exception as e:  # noqa: BLE001 - cualquier fallo de la web cuenta
        return {"estado": "fallo", "detalle": repr(e)[:200]}
    utiles = [r for r in regs if not motivo_descarte(r)]
    if not utiles:
        return {"estado": "fallo", "detalle": f"{len(regs)} registros, ninguna convocatoria abierta útil"}
    ultima = max((r["publicado"] for r in regs if r["publicado"]), default=None)
    return {"estado": "ok", "detalle": f"{len(utiles)} convocatorias abiertas; la más reciente del {ultima}"}
