"""Genera la web nueva a partir de data/fichas.json.

    python -m motor.web                     # escribe web/
    python -m motor.web --fichas otra.json --salida /tmp/web --hoy 2026-10-01

Salida estática, sin servidor:
- web/index.html: lista con buscador y filtros (los datos van dentro de la página);
- web/o/<slug>.html: una página por oposición, legible sin JavaScript (buena para buscadores);
- web/estilo.css: estilos compartidos.

Cada dato lleva su sello: «BOE» si sale del boletín (con la frase exacta en la ficha),
«Orientativo» si es una tabla general (titulación y sueldo base del grupo) y «Consultar bases»
si el BOE no lo dice.
"""
from __future__ import annotations

import argparse
import datetime
import html
import json
import os
import re
import shutil

from . import catalogo
from .extractores import temario

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FICHAS = os.path.join(RAIZ, "data", "fichas.json")
SALIDA = os.path.join(RAIZ, "web")

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
NOMBRE_FUENTE = {"BOE": "BOE", "CIDO": "CIDO (Diputació de Barcelona)", "DOGC": "DOGC", "BOPB": "BOP de Barcelona",
                 "BOPG": "BOP de Girona", "BOPT": "BOP de Tarragona", "BOPL": "BOP de Lleida",
                 "BOCM": "BOCM (Comunidad de Madrid)", "BOG": "Boletín Oficial de Gipuzkoa", "BOIB": "BOIB (Illes Balears)"}
NOMBRE_PAPEL = {"extracto": "Convocatoria", "convocatoria": "Convocatoria", "bases": "Bases",
                "correccion": "Corrección", "ampliacion": "Ampliación", "listas": "Listas de admitidos",
                "fechas_examen": "Fecha de examen", "nombramiento": "Aprobados", "otro": "Otro anuncio",
                "oferta": "Oferta de empleo"}

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#e9eaec,#141517);--card:light-dark(#fff,#1e2023);--ink:light-dark(#0d0e10,#f1f2f4);--mute:light-dark(#5d626b,#a0a5ae);--line:light-dark(#d6d8dc,#2f3237);--acc:#ff4f00;--accs:light-dark(#fff1ea,#3a1f12)}
*{box-sizing:border-box;min-width:0}html,body{margin:0}
body{background:var(--bg);color:var(--ink);font:16px/1.5 Geist,system-ui,-apple-system,"Segoe UI",sans-serif;overflow-x:clip}
a{color:inherit}button,input,select{font:inherit;color:inherit}
:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
header{background:#0d0e10;color:#f1f2f4;padding:14px max(4vw,16px)}
.top{max-width:1180px;margin:auto;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.logo{font-weight:700;font-size:20px;letter-spacing:-.02em;display:flex;align-items:center;gap:8px;text-decoration:none}
.note{margin-left:auto;font-size:13px;color:#a0a5ae}
.hero{background:#0d0e10;color:#f1f2f4;padding:8px max(4vw,16px) 28px}.hero>div{max-width:1180px;margin:auto}
h1{font-size:clamp(30px,4.6vw,46px);line-height:1.05;margin:8px 0 6px;font-weight:600;letter-spacing:-.025em}
.hero p{margin:0 0 18px;color:#c4c8cf;max-width:62ch}
.search{display:flex;gap:8px;flex-wrap:wrap}
.search input{flex:1 1 260px;height:50px;border-radius:12px;border:0;padding:0 16px;font-size:16px;background:#f1f2f4;color:#0d0e10}
.search select{height:50px;border-radius:12px;border:0;padding:0 12px;background:#f1f2f4;color:#0d0e10}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
.chip{height:40px;padding:0 14px;border-radius:999px;border:1px solid #3a3d43;background:transparent;color:#f1f2f4;cursor:pointer;font-size:14px}
.chip[aria-pressed=true]{background:var(--acc);border-color:var(--acc);color:#fff}
main{max-width:1180px;margin:auto;padding:20px max(4vw,16px) 56px}
.bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:14px}.bar .n{font-weight:600}
.bar label{display:flex;gap:6px;align-items:center;font-size:15px}
.bar select{height:44px;border-radius:10px;border:1px solid var(--line);background:var(--card);padding:0 10px;margin-left:auto;font-size:15px}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--mute);margin-bottom:16px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr));gap:14px}
.card{text-decoration:none;color:inherit;background:var(--card);border-radius:16px;padding:18px;display:flex;flex-direction:column;gap:14px;border:1px solid transparent}
.card:hover{border-color:var(--line)}
.meta{display:flex;gap:6px;flex-wrap:wrap;font-size:13px}
.tag{padding:2px 9px;border-radius:999px;background:var(--bg);color:var(--mute)}.tag.amb{background:var(--ink);color:var(--card)}
.card h3{margin:0;font-size:19px;line-height:1.2;font-weight:600;letter-spacing:-.01em}
.org{color:var(--mute);font-size:14px;margin-top:2px}
.big{display:flex;gap:10px}.big>div{flex:1;border-radius:12px;padding:10px 12px;background:var(--bg)}
.big .v{font-size:26px;font-weight:600;line-height:1.1;letter-spacing:-.02em}.big .l{font-size:13px;color:var(--mute)}
.big .hot{background:var(--accs)}.big .hot .v{color:var(--acc)}
dl{margin:0;display:grid;grid-template-columns:auto minmax(0,1fr);gap:6px 12px;font-size:14.5px}
dt{color:var(--mute)}dd{margin:0;display:flex;gap:6px;align-items:baseline;flex-wrap:wrap}
.falta{margin:10px 0 0;font-size:13px;color:var(--mute)}
.c{font-size:12px;padding:0 6px;border-radius:6px;white-space:nowrap}
.c.ver{background:var(--ink);color:var(--card)}.c.ori{border:1px dashed var(--mute);color:var(--mute)}.c.bas{border:1px solid var(--acc);color:var(--acc)}
.closed{opacity:.55}
.empty{padding:40px;text-align:center;color:var(--mute);background:var(--card);border-radius:16px}
.back{display:inline-block;margin-bottom:12px;color:var(--mute);text-decoration:none}
.dhead{background:var(--card);border-radius:18px;padding:22px;display:grid;gap:14px}
.dhead h2{margin:0;font-size:clamp(26px,3.6vw,36px);line-height:1.08;letter-spacing:-.02em;font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:10px}
.kpi{border-radius:12px;padding:12px 14px;background:var(--bg);display:grid;gap:4px;align-content:start}
.kpi .v{font-size:22px;font-weight:600;line-height:1.15}.kpi .l{font-size:13px;color:var(--mute)}
.kpi.hot{background:var(--accs)}.kpi.hot .v{color:var(--acc)}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:14px;margin-top:14px}
.box{background:var(--card);border-radius:18px;padding:20px}.box h3{margin:0 0 12px;font-size:17px;font-weight:600}
table{width:100%;border-collapse:collapse;font-size:14.5px}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--mute);font-weight:500;font-size:13px}td.n{text-align:right;font-variant-numeric:tabular-nums}
.proof{display:grid;gap:12px;font-size:14.5px}.proof q{quotes:none;display:block;border-left:3px solid var(--acc);padding-left:10px;margin-top:4px}
.proof small{color:var(--mute)}.proof q{overflow-wrap:anywhere}
ol.tl{list-style:none;margin:0;padding:0}
ol.tl li{display:grid;grid-template-columns:16px minmax(0,1fr);gap:12px;padding-bottom:14px;position:relative}
ol.tl li:before{content:"";width:12px;height:12px;border-radius:50%;background:var(--card);border:2px solid var(--ink);margin-top:5px}
ol.tl li:not(:last-child):after{content:"";position:absolute;left:6px;top:20px;bottom:0;width:2px;background:var(--line)}
ol.tl small{display:block;color:var(--mute)}
.links{display:grid;gap:8px}
.links a{display:flex;justify-content:space-between;align-items:center;min-height:48px;padding:0 14px;border-radius:12px;background:var(--bg);text-decoration:none;font-weight:500}
.links a.main{background:var(--acc);color:#fff}
.box>p{margin:0 0 10px}
.foot{font-size:13px;color:var(--mute);margin-top:22px;max-width:80ch}
.aviso{background:var(--accs);border-radius:12px;padding:10px 14px;font-size:14px}
.nota{font-size:13px;color:var(--mute);margin-top:10px;line-height:1.5}
"""

LOGO = ('<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true"><circle cx="13" cy="13" r="11.5" '
        'fill="none" stroke="#f1f2f4" stroke-width="1.5"/><circle cx="13" cy="13" r="6" fill="none" stroke="#5d626b" '
        'stroke-width="1.5"/><path d="M13 13L22 6" stroke="#ff4f00" stroke-width="2.2" stroke-linecap="round"/>'
        '<circle cx="13" cy="13" r="2" fill="#ff4f00"/></svg>')

e = html.escape


def fecha_larga(iso: str) -> str:
    d = datetime.date.fromisoformat(iso)
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def miles(n: int | None) -> str:
    if n is None:
        return "—"
    return str(n) if abs(n) < 10000 else f"{n:,}".replace(",", ".")  # 2077, 12.364: norma de la RAE


def euros(v: float, decimales: bool = False) -> str:
    s = f"{v:,.2f}" if decimales else f"{v:,.0f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def sello(d: dict | None, calculada: bool = False) -> str:
    if not d:
        return '<span class="c bas">Consultar bases</span>'
    if d["confianza"] == "orientativo":
        return '<span class="c ori">Orientativo</span>'
    if calculada and d["confianza"] == "calculado":
        return '<span class="c ori">Calculada</span>'
    return f'<span class="c ver">{e(d.get("fuente") or "BOE")}</span>'


def texto_plazo(v: dict, corto: bool = False) -> str:
    if v.get("meses"):
        n = f"{v['meses']} {'mes' if v['meses'] == 1 else 'meses'}"
    else:
        n = f"{v['dias']} días {v['tipo']}"
    if corto:
        return n + (" desde el BOE" if v.get("desde") == "BOE" else " desde otro boletín")
    return n + " desde la publicación en el " + ("BOE" if v.get("desde") == "BOE" else "boletín que indica el anuncio")


def resumen(f: dict, hoy: datetime.date) -> dict:
    """Lo que la lista necesita de cada ficha, ya calculado."""
    p0 = f["puestos"][0] if f["puestos"] else {}
    grupos = sorted({p["grupo"]["valor"] for p in f["puestos"] if p.get("grupo")})
    sueldos = [p["sueldo_base"]["valor"] for p in f["puestos"] if p.get("sueldo_base")]
    salarios = [p["salario"]["valor"] for p in f["puestos"] if p.get("salario")]
    nombre = f.get("nombre") or f["titulo"]
    fl = f["fecha_limite"]["valor"] if f["fecha_limite"] else ""
    dias = (datetime.date.fromisoformat(fl) - hoy).days if fl else None
    pz = ""
    if not fl:
        v = (f.get("plazo") or {}).get("valor")
        if isinstance(v, dict) and (v.get("dias") or v.get("meses")):
            pz = texto_plazo(v, corto=True)
    return {
        "pz": pz,
        "s": f["slug"], "n": nombre, "o": f["organismo"], "a": f["ambito"], "p": f["provincia"], "r": f["ccaa"],
        "l": f["plazas_libre"]["valor"] if f["plazas_libre"] else None,
        "f": fl, "d": dias, "g": grupos, "t": (p0.get("titulacion") or {}).get("valor", ""),
        # Para el filtro: la titulación mínima del grupo (la literal del BOE es demasiado variada).
        "tg": catalogo.titulacion_orientativa(grupos[0]) if len(grupos) == 1 else (p0.get("titulacion") or {}).get("valor", ""),
        "tc": 1 if (p0.get("titulacion") or {}).get("confianza") == "verificado" else 0,
        "te": ((f.get("temas") or {}).get("valor") or {}).get("temas"),
        "tx": (f.get("temas_aprox") or {}).get("valor"),
        "tm": (f.get("temas_minimo") or {}).get("valor"),
        "ej": " · ".join(temario.tipos((f.get("examen") or {}).get("valor") or [])),
        "ex": (f.get("fecha_examen") or {}).get("valor", ""),
        "ep": (f.get("prevision_examen") or {}).get("mes", ""),
        "su": min(salarios) if salarios else (min(sueldos) if sueldos else None), "sb": 0 if salarios else 1, "ta": f["tasa"]["valor"] if f["tasa"] else None,
        "tn": 1 if f.get("tasa_nota") else 0, "tf": (f["tasa"] or {}).get("fuente", "BOE"),
        "pu": f["publicado"], "x": f["estado"] == "cerrado",
    }


def cabecera(titulo: str, descripcion: str, raiz: str, canonical: str = "") -> str:
    can = f'<link rel="canonical" href="{e(canonical)}">' if canonical else ""
    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)}</title><meta name="description" content="{e(descripcion)}">{can}
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{raiz}estilo.css"></head><body>
<header><div class="top"><a class="logo" href="{raiz}index.html">{LOGO}OPORADAR</a>
<span class="note">Datos del BOE · cada dato con su fuente</span></div></header>"""


PIE = ('<p class="foot">Los datos salen del Boletín Oficial del Estado y, en Cataluña, también del CIDO de la Diputació de '
       'Barcelona (datos abiertos, CC BY 4.0) y de las bases publicadas en los boletines catalanes, el BOCM (Madrid), el BOIB (Illes Balears) y los boletines provinciales de Sevilla, Granada, A Coruña, Toledo, Gipuzkoa, Cáceres, Huelva, Ciudad Real, Alicante, Valencia, Castellón, Las Palmas y Santa Cruz de Tenerife. Se actualizan cada día. '
       'Un sello negro («BOE», «CIDO», «BOPB»...) indica que el dato aparece literalmente en esa fuente; «Orientativo», que sale de tablas generales por grupo (titulación mínima y '
       'salario mínimo de entrada 2026 con las tablas de Hacienda, sin complemento específico); «Aprox.», que se '
       'estima con convocatorias anteriores; «Consultar bases», que el BOE no lo publica. Comprueba '
       'siempre las bases oficiales antes de inscribirte.</p>')


def nota_salario(f: dict) -> str:
    """Cómo se calcula el salario aproximado, con las cifras del primer puesto que lo tiene."""
    s = next((p["salario"] for p in f["puestos"] if p.get("salario")), None)
    if not s:
        return ""
    return (f'<p class="nota"><span class="c ori">Aprox.</span> Salario bruto anual mínimo de entrada como funcionario de '
            f'carrera, grupo {e(s["grupo"])}: sueldo base con sus dos pagas extra ({euros(s["sueldo"])}) más el complemento '
            f'de destino del nivel más bajo del grupo, nivel {s["nivel"]}, en 14 pagas ({euros(s["destino"])}). No incluye el '
            'complemento específico de cada puesto, que suele ser la parte mayor, ni trienios, así que el salario real es más '
            'alto. Cuantías de 2026 del Estado; una comunidad autónoma o un ayuntamiento puede pagar otro complemento. '
            f'Fuentes: <a href="{e(s["url"])}" rel="noopener">Ministerio de Hacienda, retribuciones 2026</a> y '
            f'<a href="{e(s["url_niveles"])}" rel="noopener">Real Decreto 364/1995, art. 71</a>.</p>')


def enlace_inscripcion(f: dict) -> str:
    d = f.get("inscripcion")
    if not d or not str(d.get("valor", "")).startswith(("https://", "http://")):
        return ""
    url = d["valor"]
    sitio = "Inscripción en Pruebas Selectivas (IPS)" if "ips.redsara.es" in url else url.split("://", 1)[1].split("/")[0]
    return f'<a class="main" href="{e(url)}" rel="noopener">Inscribirse · {e(sitio)} <span>→</span></a>'


def mes_largo(ym: str) -> str:
    anio, mes = ym.split("-")[:2]
    return f"{MESES[int(mes) - 1]} de {anio}"


def kpi_examen(f: dict) -> str:
    """Primer examen: fecha anunciada en el BOE o, si no la hay, previsión según convocatorias anteriores."""
    fx, pr = f.get("fecha_examen"), f.get("prevision_examen")
    if fx:
        v, l = fecha_larga(fx["valor"]), f'Primer examen {sello(fx)}'
    elif pr:
        v, l = f"Hacia {mes_largo(pr['mes'])}", 'Primer examen <span class="c ori">Aproximado</span>'
    else:
        v, l = "Sin fecha aún", "Primer examen"
    return f'<div class="kpi"><span class="v">{e(v)}</span><span class="l">{l}</span></div>'


def caja_fecha_examen(f: dict) -> str:
    fx, pr = f.get("fecha_examen"), f.get("prevision_examen")
    if fx:
        nota = f" ({e(fx['nota'])})" if fx.get("nota") else ""
        return (f'<p><b>Primer examen: {fecha_larga(fx["valor"])}</b>{nota} <span class="c ver">BOE</span><br>'
                f'<small>Anunciado el {fecha_larga(fx["publicado"])} en la '
                f'<a href="{e(fx["url"])}" rel="noopener">{e(fx["documento"])}</a>.</small></p>')
    if pr:
        casos = "; ".join(
            f'convocatoria de <a href="https://www.boe.es/diario_boe/txt.php?id={e(c["convocatoria"])}" rel="noopener">'
            f'{c["publicado"][:4]}</a>: primer examen el {fecha_larga(c["examen"])}, {c["meses"]} '
            f'{"mes" if c["meses"] == 1 else "meses"} después' for c in pr["segun"])
        return (f'<p><b>Previsión del primer examen: hacia {mes_largo(pr["mes"])}</b> <span class="c ori">Aproximado</span><br>'
                f'<small>Dato aproximado procedente de convocatorias anteriores del mismo cuerpo ({casos}). '
                f'La fecha real se publicará más adelante en el BOE.</small></p>')
    return ""


# Numeración al principio de una frase literal («4.1.», «1.-», «a)», «•»): no se enseña.
NUMERACION_RX = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s*[-–.]?|[A-Za-z]\)|[-–•])\s*")


def caja_examen(f: dict) -> str:
    """Temario y examen: número de temas (contado en el programa), fecha del examen y frases literales del BOE."""
    tm, ex, tx, tmin = f.get("temas"), f.get("examen"), f.get("temas_aprox"), f.get("temas_minimo")
    fecha = caja_fecha_examen(f)
    if not tm and not ex and not tx and not tmin and not fecha:
        return ""
    partes = []
    if tm:
        v = tm["valor"]
        bloques = f" en {v['bloques']} bloques" if v.get("bloques", 1) > 1 else ""
        partes.append(f'<p><b>{v["temas"]} temas</b>{bloques} <span class="c ori">Contados en el programa</span></p>')
    elif tx:
        partes.append(f'<p><b>Unos {tx["valor"]} temas</b> <span class="c ori">Aproximado</span><br><small>Dato aproximado '
                      f'procedente de la <a href="{e(tx["url"])}" rel="noopener">convocatoria de {tx["publicado"][:4]}</a> '
                      f'del mismo cuerpo; esta convocatoria no trae el temario en el BOE.</small></p>')
    elif tmin:
        partes.append(f'<p><b>Al menos {tmin["valor"]} temas</b> <span class="c ori">Mínimo legal</span><br><small>Es el mínimo '
                      f'que fija el <a href="{e(tmin["url"])}" rel="noopener">{e(tmin["norma"])}</a> para funcionarios de la '
                      f'Administración local del grupo {e(tmin["grupo"])}. No hemos podido leer el temario de esta convocatoria: '
                      f'consulta las bases.</small></p>')
    if fecha:
        partes.append(fecha)
    if ex:
        frases = "".join(f"<q>{e(NUMERACION_RX.sub('', x))}</q>" for x in ex["valor"])
        resumen_tipos = " · ".join(temario.tipos(ex["valor"]))
        partes.append(f'<p><b>Cómo es el examen</b> <span class="c ver">{e(NOMBRE_FUENTE.get(ex.get("fuente", ""), ex.get("fuente") or "BOE"))}</span>'
                      + (f'<br><small>Pruebas: {e(resumen_tipos)}</small>' if resumen_tipos else "") + '</p>'
                      f'<div class="proof">{frases}</div>')
    return '<section class="box"><h3>Temario y examen</h3>' + "".join(partes) + "</section>"


def pagina_ficha(f: dict, hoy: datetime.date) -> str:
    r = resumen(f, hoy)
    titulo = r["n"]
    lugar = ", ".join(x for x in (f["provincia"], f["ccaa"]) if x)
    desc = (f"{r['l']} plazas de turno libre. " if r["l"] else "") + f"{f['organismo']}. " + \
        (f"Inscripción hasta el {fecha_larga(r['f'])}." if r["f"] else "Plazo según bases.")
    fl = f["fecha_limite"]
    if fl:
        cierre = fecha_larga(fl["valor"])
        if r["d"] is not None and r["d"] < 0:
            cierre_l = "Plazo cerrado"
        elif r["d"] == 0:
            cierre_l = "Cierra hoy"
        else:
            queda = "queda 1 día" if r["d"] == 1 else f"quedan {r['d']} días"
            cierre_l = f"Fecha límite · {queda}"
    else:
        cierre, cierre_l = "Consultar bases", "Fecha límite"
    plazo_txt = ""
    if f["plazo"] and isinstance(f["plazo"]["valor"], dict) and (f["plazo"]["valor"].get("dias") or f["plazo"]["valor"].get("meses")):
        plazo_txt = texto_plazo(f["plazo"]["valor"])
    nota = f.get("tasa_nota")
    disc = sum(p["discapacidad"]["valor"] for p in f["puestos"] if p.get("discapacidad") and p["discapacidad"]["valor"])
    reserva = f"<br>y {miles(disc)} más reservadas a personas con discapacidad" if disc and r["l"] is not None else ""
    tasa = euros(f["tasa"]["valor"], True) if f["tasa"] else ("No figura" if nota else "Consultar bases")
    sueldo = euros(r["su"]) if r["su"] else "Consultar bases"
    sueldo_l = "Sueldo base anual" if r["sb"] else "Salario bruto anual mínimo"

    filas = []
    for p in f["puestos"]:
        g = p.get("grupo")
        filas.append(
            f"<tr><td>{e(p['denominacion'])}{'<br><small>' + e(p['cuerpo']) + '</small>' if p['cuerpo'] and p['cuerpo'] != p['denominacion'] else ''}</td>"
            f"<td class=n>{miles(p['libre']['valor']) if p.get('libre') else '—'}</td>"
            f"<td class=n>{miles(p['discapacidad']['valor']) if p.get('discapacidad') else '—'}</td>"
            f"<td>{e(g['valor']) if g else '—'} {sello(g) if g else ''}</td>"
            f"<td>{e(p['titulacion']['valor']) if p.get('titulacion') else 'Consultar bases'}</td>"
            f"<td class=n>{euros(p['salario']['valor']) if p.get('salario') else (euros(p['sueldo_base']['valor']) + '<br><small>solo sueldo base</small>' if p.get('sueldo_base') else '—')}</td></tr>")
    tabla = ("<table><thead><tr><th>Puesto</th><th>Libre</th><th>Discap.</th><th>Grupo</th><th>Titulación mínima</th>"
             "<th>Salario bruto/año</th></tr></thead><tbody>" + "".join(filas) + "</tbody></table>" + nota_salario(f)) if filas else \
        '<p>El BOE no detalla los puestos. <span class="c bas">Consultar bases</span></p>'

    pruebas = []
    vistos = set()
    for nombre, d in [("Plazas de turno libre", p.get("libre")) for p in f["puestos"]] + \
            [("Grupo", p.get("grupo")) for p in f["puestos"]] + [("Titulación", p.get("titulacion")) for p in f["puestos"]] + \
            [("Plazo de inscripción", f["plazo"]), ("Fecha límite", fl), ("Tasa", f["tasa"]),
             ("Dónde inscribirse", f.get("inscripcion")), ("Fecha del primer examen", f.get("fecha_examen"))]:
        if d and d.get("cita") and d["cita"] not in vistos and d.get("confianza") == "verificado":
            vistos.add(d["cita"])
            fuente = NOMBRE_FUENTE.get(d.get("fuente", ""), d.get("fuente", ""))
            pruebas.append(f"<div><b>{nombre}</b> <small>{e(fuente)} {e(d.get('documento', '') if d.get('fuente') == 'BOE' else '')}</small>"
                           f"<q>{e(d['cita'])}</q></div>")
    if nota:
        pruebas.append(f"<div><b>Tasa</b><small> las bases publicadas en el {e(NOMBRE_FUENTE.get(nota['fuente'], nota['fuente']))} "
                       f"no mencionan tasa ni derechos de examen.</small></div>")
    if fl and fl["confianza"] == "calculado":
        pruebas.append("<div><b>Fecha límite</b><small> calculada desde la fecha de publicación con los festivos "
                       "nacionales; un festivo local o autonómico puede moverla un día.</small></div>")

    docs = "".join(
        f"<li><span><b>{'Ficha del CIDO' if d.get('fuente') == 'CIDO' else NOMBRE_PAPEL.get(d['papel'], d['papel'])}</b> · {fecha_larga(d['fecha_pub'])}"
        f"<small><a href=\"{e(d['url'] or 'https://www.boe.es/diario_boe/txt.php?id=' + d['referencia'])}\" rel=\"noopener\">"
        f"{e(d['referencia'] if d.get('fuente', 'BOE') == 'BOE' else NOMBRE_FUENTE.get(d['fuente'], d['fuente']))}</a></small></span></li>"
        for d in f["documentos"])
    boes = [d for d in f["documentos"] if d.get("fuente", "BOE") == "BOE"]
    ultimo = boes[0] if boes else None
    enlace_boe = ultimo["url"] if ultimo and ultimo["url"] else (
        f"https://www.boe.es/diario_boe/txt.php?id={ultimo['referencia']}" if ultimo else "https://www.boe.es")
    aviso = ('<p class="aviso">Esta convocatoria tiene correcciones o ampliaciones publicadas después. Revisa los '
             'anuncios de la derecha.</p>') if f["avisos"] else ""
    tags = f'<span class="tag amb">{e(f["ambito"])}</span>' + (f'<span class="tag">{e(lugar)}</span>' if lugar else "") + \
        (f'<span class="tag">{e(f["regimen"])}</span>' if f["regimen"] else "") + \
        ('<span class="tag">Plazo cerrado</span>' if r["x"] else "")

    return cabecera(f"{titulo} · {f['organismo']} | OPORADAR", desc, "../") + f"""
<main><a class="back" href="../index.html">← Todas las convocatorias</a>
<section class="dhead"><div class="meta">{tags}</div><h2>{e(titulo)}</h2><div class="org">{e(f['organismo'])}</div>{aviso}
<div class="kpis">
<div class="kpi hot"><span class="v">{miles(r['l'])}</span><span class="l">Plazas de turno libre {sello(f['plazas_libre'])}{reserva}</span></div>
<div class="kpi"><span class="v">{cierre}</span><span class="l">{cierre_l} {sello(fl, calculada=True)}</span></div>
<div class="kpi"><span class="v">{tasa}</span><span class="l">Tasa de examen {sello(f['tasa']) if not nota else '<span class="c ori">Las bases no la mencionan</span>'}</span></div>
<div class="kpi"><span class="v">{sueldo}</span><span class="l">{sueldo_l} {sello({'confianza': 'orientativo'} if r['su'] else None)}</span></div>
{kpi_examen(f)}
</div>{'<small>' + e(plazo_txt) + '</small>' if plazo_txt else ''}</section>
<div class="cols">
<section class="box" style="grid-column:1/-1"><h3>Puestos</h3>{tabla}</section>
{caja_examen(f)}
<section class="box"><h3>De dónde sale cada dato</h3><div class="proof">{''.join(pruebas) or '<p>Sin citas.</p>'}</div></section>
<section class="box"><h3>Anuncios publicados</h3><ol class="tl">{docs}</ol>
<div class="links">{enlace_inscripcion(f)}<a class="{'main' if not f.get('inscripcion') else ''}" href="{e(enlace_boe)}" rel="noopener">Ver en el BOE <span>→</span></a>{'<a href="' + e(f['bases']) + '" rel="noopener">Ver las bases <span>→</span></a>' if f.get('bases') else ''}</div></section>
</div>{PIE}</main></body></html>"""


def pagina_lista(resumenes: list[dict], hoy: datetime.date) -> str:
    datos = json.dumps(resumenes, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return cabecera("OPORADAR · Oposiciones y empleo público abiertos hoy",
                    "Oposiciones y plazas de empleo público del BOE en fichas claras: plazas de turno libre, fecha "
                    "límite, tasa, titulación y sueldo, con la fuente de cada dato.", "") + f"""
<section class="hero"><div><h1>Oposiciones y empleo público abiertos hoy</h1>
<p>Cada ficha muestra las plazas de turno libre, la fecha límite, la tasa, la titulación y el sueldo, con la frase del boletín de la que sale cada dato.</p>
<form class="search" onsubmit="return false"><input id="q" type="search" placeholder="Busca un puesto, organismo o provincia" aria-label="Buscar">
<select id="tit" aria-label="Titulación"><option value="">Cualquier titulación</option></select>
<select id="prov" aria-label="Provincia"><option value="">Toda España</option></select></form>
<div class="chips" id="chips"></div></div></section>
<main><div class="bar"><span class="n" id="count"></span>
<label><input type="checkbox" id="cerr"> Ver también las cerradas</label>
<select id="sort" aria-label="Ordenar"><option value="cierre">Cierran antes</option><option value="plazas">Más plazas</option><option value="recientes">Más recientes</option></select></div>
<div class="legend"><span><span class="c ver">BOE</span> sale literal del boletín</span><span><span class="c ori">Orientativo</span> según el grupo</span><span><span class="c bas">Consultar bases</span> el BOE no lo dice</span></div>
<div class="grid" id="grid"></div>{PIE}</main>
<script>
const D={datos};
const AMB=["Todas","Estatal","Autonómico","Local","Justicia","Universidades"];
let amb="Todas";
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}})[c]);
const eur=v=>v==null?"":Math.round(v).toLocaleString("es-ES")+" €";
const fecha=s=>s?new Date(s+"T12:00").toLocaleDateString("es-ES",{{day:"numeric",month:"short"}}):"";
const fechaA=s=>new Date(s+"T12:00").toLocaleDateString("es-ES",{{day:"numeric",month:"short",year:"numeric"}});
const mes=s=>new Date(s+"-15T12:00").toLocaleDateString("es-ES",{{month:"long",year:"numeric"}});
const norm=s=>String(s||"").normalize("NFD").replace(/[\\u0300-\\u036f]/g,"").toLowerCase();
for(const t of [...new Set(D.map(x=>x.tg).filter(Boolean))].sort()) $("tit").add(new Option(t,t));
for(const p of [...new Set(D.map(x=>x.p).filter(Boolean))].sort((a,b)=>a.localeCompare(b,"es"))) $("prov").add(new Option(p,p));
$("chips").innerHTML=AMB.map(a=>`<button type="button" class="chip" aria-pressed="${{a===amb}}">${{a}}</button>`).join("");
$("chips").onclick=ev=>{{const b=ev.target.closest(".chip");if(!b)return;amb=b.textContent;[...$("chips").children].forEach(c=>c.setAttribute("aria-pressed",c===b));pinta();}};
["q","tit","prov","cerr","sort"].forEach(id=>$(id).addEventListener("input",pinta));
function cierre(x){{if(!x.f)return x.pz?['Plazo',esc(x.pz),'']:['—','Fecha límite en las bases',''];
 if(x.d<0)return[fecha(x.f),'Plazo cerrado',''];if(x.d===0)return['Hoy','Cierra hoy','hot'];
 return[x.d+(x.d===1?' día':' días'),(x.d===1?'Queda':'Quedan')+' · hasta el '+fecha(x.f),x.d<=5?'hot':''];}}
function tarjeta(x){{const [cv,cl,ch]=cierre(x);
 return `<a class="card${{x.x?' closed':''}}" href="o/${{x.s}}.html"><div><div class="meta"><span class="tag amb">${{esc(x.a)}}</span>${{x.p?`<span class="tag">${{esc(x.p)}}</span>`:''}}</div>
 <h3 style="margin-top:8px">${{esc(x.n)}}</h3><div class="org">${{esc(x.o)}}</div></div>
 <div class="big"><div class="hot"><div class="v">${{x.l==null?'—':x.l.toLocaleString("es-ES")}}</div><div class="l">plazas libres</div></div><div class="${{ch}}"><div class="v">${{cv}}</div><div class="l">${{cl}}</div></div></div>
 ${{datos(x)}}</a>`;}}
function datos(x){{const d=[],f=[];
 if(x.t)d.push(['Titulación',esc(x.t)+(x.tc?' <span class="c ver">BOE</span>':' <span class="c ori">Orientativo</span>')]);else f.push('titulación');
 if(x.te)d.push(['Temario',x.te+' temas']);else if(x.tx)d.push(['Temario','unos '+x.tx+' temas <span class="c ori">Aprox.</span>']);else if(x.tm)d.push(['Temario','al menos '+x.tm+' temas <span class="c ori">Mínimo legal</span>']);
 if(x.ej)d.push(['Pruebas',esc(x.ej)]);
 if(x.ex)d.push(['Examen',fechaA(x.ex)+' <span class="c ver">BOE</span>']);else if(x.ep)d.push(['Examen','hacia '+mes(x.ep)+' <span class="c ori">Aprox.</span>']);
 if(x.su)d.push([x.sb?'Sueldo base':'Salario',(x.sb?'':'desde ')+eur(x.su)+'/año <span class="c ori">Aprox.</span>']);else f.push('sueldo');
 if(x.ta!=null)d.push(['Tasa',x.ta.toLocaleString("es-ES",{{minimumFractionDigits:2}})+' € <span class="c ver">'+(x.tf||'BOE')+'</span>']);else if(x.tn)d.push(['Tasa','No figura en las bases']);else f.push('tasa');
 return (d.length?'<dl>'+d.map(([a,b])=>`<dt>${{a}}</dt><dd>${{b}}</dd>`).join('')+'</dl>':'')+
  (f.length?`<p class="falta"><span class="c bas">Consultar bases</span> ${{f.join(', ')}}</p>`:'');}}
function pinta(){{const q=norm($("q").value).split(/\\s+/).filter(Boolean),t=$("tit").value,p=$("prov").value,c=$("cerr").checked;
 let L=D.filter(x=>(amb==="Todas"||x.a===amb)&&(!t||x.tg===t)&&(!p||x.p===p)&&(c||!x.x)&&q.every(w=>norm(x.n+" "+x.o+" "+x.p+" "+x.r).includes(w)));
 const s=$("sort").value;
 L.sort(s==="plazas"?(a,b)=>(b.l??0)-(a.l??0):s==="recientes"?(a,b)=>b.pu.localeCompare(a.pu):(a,b)=>(a.x-b.x)||((a.d??999)-(b.d??999)));
 $("count").textContent=L.length+(L.length===1?" convocatoria":" convocatorias");
 $("grid").innerHTML=L.map(tarjeta).join("")||'<div class="empty">No hay convocatorias con estos filtros.</div>';}}
pinta();
</script></body></html>"""


def generar(fichas_json: str = FICHAS, salida: str = SALIDA, hoy: datetime.date | None = None) -> int:
    with open(fichas_json, encoding="utf-8") as f:
        datos = json.load(f)
    hoy = hoy or datetime.date.today()
    fichas = datos["fichas"]
    if os.path.isdir(os.path.join(salida, "o")):
        shutil.rmtree(os.path.join(salida, "o"))
    os.makedirs(os.path.join(salida, "o"), exist_ok=True)
    with open(os.path.join(salida, "estilo.css"), "w", encoding="utf-8") as f:
        f.write(CSS.strip() + "\n")
    for fi in fichas:
        with open(os.path.join(salida, "o", f"{fi['slug']}.html"), "w", encoding="utf-8") as f:
            f.write(pagina_ficha(fi, hoy))
    with open(os.path.join(salida, "index.html"), "w", encoding="utf-8") as f:
        f.write(pagina_lista([resumen(fi, hoy) for fi in fichas], hoy))
    return len(fichas)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Genera la web nueva desde data/fichas.json")
    ap.add_argument("--fichas", default=FICHAS)
    ap.add_argument("--salida", default=SALIDA)
    ap.add_argument("--hoy", type=datetime.date.fromisoformat)
    a = ap.parse_args(argv)
    n = generar(a.fichas, a.salida, a.hoy)
    print(f"{n} fichas → {a.salida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
