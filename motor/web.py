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
                 "BOCM": "BOCM (Comunidad de Madrid)", "BOG": "Boletín Oficial de Gipuzkoa", "BOIB": "BOIB (Illes Balears)",
                 "PAG": "Punto de Acceso General (buscador de empleo público)", "BOJA": "BOJA (Junta de Andalucía)",
                 "BOA": "BOA (Aragón)", "BOPA": "BOPA (Principado de Asturias)", "BOC": "BOC (Canarias)",
                 "BOC Cantabria": "BOC (Cantabria)", "BOCYL": "BOCYL (Castilla y León)", "DOCM": "DOCM (Castilla-La Mancha)",
                 "DOGV": "DOGV (Comunitat Valenciana)", "DOE": "DOE (Extremadura)", "DOG": "DOG (Galicia)",
                 "BORM": "BORM (Región de Murcia)", "BON": "BON (Navarra)", "BOPV": "BOPV (País Vasco)",
                 "BOR": "BOR (La Rioja)", "BOCCE": "BOCCE (Ceuta)", "BOME": "BOME (Melilla)"}
FICHA_FUENTE = {"CIDO": "Ficha del CIDO", "PAG": "Ficha del buscador de empleo público"}
NOMBRE_PAPEL = {"extracto": "Convocatoria", "convocatoria": "Convocatoria", "bases": "Bases",
                "correccion": "Corrección", "ampliacion": "Ampliación", "listas": "Listas de admitidos",
                "fechas_examen": "Fecha de examen", "nombramiento": "Aprobados", "otro": "Otro anuncio",
                "oferta": "Oferta de empleo"}

CSS = """
:root{color-scheme:light;--bg:#f3f6fa;--card:#fff;--ink:#16202e;--mute:#566275;--line:#dbe2ec;--pri:#0b5cad;--prid:#0a3a6b;--pris:#e7f0fb;
--hot:#c2410c;--hots:#fff1e7;--ok:#1d7a46;--oks:#e6f4ec;--sh:0 1px 2px rgba(16,32,56,.06),0 2px 8px rgba(16,32,56,.05)}
*{box-sizing:border-box;min-width:0}html,body{margin:0}
body{background:var(--bg);color:var(--ink);font:16px/1.5 "Public Sans",system-ui,-apple-system,"Segoe UI",sans-serif;overflow-x:clip}
a{color:var(--pri)}button,input,select{font:inherit;color:inherit}
:focus-visible{outline:3px solid #f2b400;outline-offset:2px}
header{background:var(--card);border-top:4px solid var(--pri);border-bottom:1px solid var(--line);padding:12px max(4vw,16px)}
.top{max-width:1240px;margin:auto;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.logo{font-weight:800;font-size:20px;letter-spacing:.01em;display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--prid)}
.logo small{display:block;font-weight:500;font-size:12px;letter-spacing:0;color:var(--mute);line-height:1.1}
.note{margin-left:auto;font-size:13px;color:var(--mute);display:flex;align-items:center;gap:6px}
.note:before{content:"";width:8px;height:8px;border-radius:50%;background:var(--ok)}
.hero{background:linear-gradient(180deg,#e4eefa 0%,#f3f6fa 100%);padding:26px max(4vw,16px) 22px;border-bottom:1px solid var(--line)}
.hero>div{max-width:1240px;margin:auto}
h1{font-size:clamp(28px,4vw,40px);line-height:1.1;margin:0 0 8px;font-weight:700;letter-spacing:-.015em;color:var(--prid)}
.hero p{margin:0 0 18px;color:var(--mute);max-width:66ch}
.search{display:flex;gap:8px;flex-wrap:wrap;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:6px;box-shadow:var(--sh);max-width:860px}
.search input{flex:1 1 260px;height:48px;border:0;padding:0 12px 0 42px;font-size:17px;background:transparent url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='20' height='20' fill='none' stroke='%23566275' stroke-width='2'%3E%3Ccircle cx='8.5' cy='8.5' r='6'/%3E%3Cpath d='m13 13 5 5'/%3E%3C/svg%3E") no-repeat 12px center}
.search input:focus{outline:none}.search:focus-within{border-color:var(--pri);box-shadow:0 0 0 3px var(--pris)}
.search button{height:48px;padding:0 22px;border:0;border-radius:10px;background:var(--pri);color:#fff;font-weight:600;cursor:pointer}
.quick{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px;align-items:center;font-size:14px;color:var(--mute)}
.chip{min-height:36px;padding:0 14px;border-radius:999px;border:1px solid var(--line);background:var(--card);cursor:pointer;font-size:14px;display:inline-flex;align-items:center;gap:6px}
.chip:hover{border-color:var(--pri)}.chip[aria-pressed=true]{background:var(--pri);border-color:var(--pri);color:#fff}
main{max-width:1240px;margin:auto;padding:22px max(4vw,16px) 56px}
.layout{display:grid;grid-template-columns:290px minmax(0,1fr);gap:24px;align-items:start}
.filtros{background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--sh);position:sticky;top:12px;max-height:calc(100vh - 24px);display:flex;flex-direction:column}
.fhead{display:flex;align-items:center;justify-content:space-between;padding:14px 16px;border-bottom:1px solid var(--line)}
.fhead h2{margin:0;font-size:17px;font-weight:700;color:var(--prid)}
.fbody{overflow:auto;padding:4px 16px 12px}
.fg{border:0;margin:0;padding:12px 0;border-bottom:1px solid var(--line)}.fg:last-child{border-bottom:0}
.fg legend,.fg>.t{padding:0;margin-bottom:8px;font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;color:var(--mute);float:left;width:100%}
.fg legend+*,.fg>.t+*{clear:both}
.opt{display:flex;align-items:center;gap:10px;min-height:34px;padding:3px 0;font-size:15px;cursor:pointer}
.opt input{width:18px;height:18px;accent-color:var(--pri);margin:0;flex:none}
.opt .k{margin-left:auto;font-size:12.5px;color:var(--mute);font-variant-numeric:tabular-nums;background:var(--bg);border-radius:999px;padding:0 8px}
.opt.cero{color:#9aa4b2}.opt small{color:var(--mute);font-size:12.5px;display:block;line-height:1.2}
.dot{width:10px;height:10px;border-radius:50%;flex:none}
.fg select{width:100%;height:42px;border-radius:10px;border:1px solid var(--line);background:var(--card);padding:0 10px;font-size:15px;margin-bottom:8px}
.seg{display:flex;flex-wrap:wrap;gap:6px}
.seg label{position:relative}.seg input{position:absolute;opacity:0;pointer-events:none}
.seg span{display:inline-flex;align-items:center;min-height:34px;padding:0 12px;border-radius:999px;border:1px solid var(--line);font-size:14px;cursor:pointer;background:var(--card)}
.seg input:checked+span{background:var(--pris);border-color:var(--pri);color:var(--prid);font-weight:600}
.seg input:focus-visible+span{outline:3px solid #f2b400;outline-offset:2px}
.link{background:none;border:0;color:var(--pri);cursor:pointer;font-size:14px;padding:4px;text-decoration:underline}
.ffoot{display:none}
.abrir{display:none}
.bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px}.bar .n{font-weight:700;font-size:18px;color:var(--prid)}
.bar select{height:42px;border-radius:10px;border:1px solid var(--line);background:var(--card);padding:0 10px;margin-left:auto;font-size:15px}
.activos{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:12px}.activos:empty{display:none}
.activos button{min-height:32px;padding:0 6px 0 12px;border-radius:999px;border:1px solid #b9d0ee;background:var(--pris);color:var(--prid);font-size:13.5px;cursor:pointer;display:inline-flex;align-items:center;gap:4px}
.activos button:after{content:"×";font-size:18px;line-height:1;width:20px;text-align:center}
.activos button.todo{background:none;border-color:transparent;color:var(--pri);text-decoration:underline;padding:0 8px}.activos button.todo:after{content:none}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--mute);margin-bottom:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr));gap:14px}
.card{--a:var(--pri);--as:var(--pris);text-decoration:none;color:inherit;background:var(--card);border-radius:14px;padding:16px 18px 18px;display:flex;flex-direction:column;gap:14px;border:1px solid var(--line);border-top:4px solid var(--a);box-shadow:var(--sh);transition:box-shadow .15s,transform .15s}
.card:hover{box-shadow:0 6px 18px rgba(16,32,56,.12);transform:translateY(-1px)}
:is(.card,.dhead).a-estatal{--a:#0b5cad;--as:#e7f0fb}:is(.card,.dhead).a-autonomico{--a:#0e7c86;--as:#e2f4f5}:is(.card,.dhead).a-local{--a:#2e8540;--as:#e7f4ea}
:is(.card,.dhead).a-justicia{--a:#6b3fb6;--as:#efe9fa}:is(.card,.dhead).a-universidades{--a:#b45f06;--as:#fdf1e0}
.meta{display:flex;gap:6px;flex-wrap:wrap;font-size:13px}
.tag{padding:2px 10px;border-radius:999px;background:var(--bg);color:var(--mute);border:1px solid var(--line)}
.tag.amb{background:var(--as);color:var(--a);border-color:transparent;font-weight:600}
.card h3{margin:0;font-size:18.5px;line-height:1.25;font-weight:700;color:var(--ink)}
.org{color:var(--mute);font-size:14px;margin-top:2px}
.big{display:flex;gap:10px}.big>div{flex:1;border-radius:10px;padding:10px 12px;background:var(--bg)}
.big .v{font-size:24px;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums}.big .l{font-size:13px;color:var(--mute)}
.big .pl{background:var(--as)}.big .pl .v{color:var(--a)}
.big .hot{background:var(--hots)}.big .hot .v{color:var(--hot)}
dl{margin:0;display:grid;grid-template-columns:auto minmax(0,1fr);gap:6px 12px;font-size:14.5px}
dt{color:var(--mute)}dd{margin:0;display:flex;gap:6px;align-items:baseline;flex-wrap:wrap}
.falta{margin:10px 0 0;font-size:13px;color:var(--mute)}
.c{font-size:11.5px;font-weight:600;padding:1px 7px;border-radius:6px;white-space:nowrap;letter-spacing:.01em}
.c.ver{background:var(--prid);color:#fff}.c.ori{border:1px dashed #8a96a8;color:var(--mute);font-weight:500}.c.bas{border:1px solid var(--hot);color:var(--hot)}
.closed{opacity:.6;border-top-color:#a7b0bd}
.sin{margin:0 0 12px;padding:10px 14px;border-radius:10px;background:var(--hots);border:1px solid #f5d3bd;font-size:14px}.sin[hidden]{display:none}
.viejo{margin:0 0 14px;padding:10px 14px;border-radius:10px;background:var(--hots);border-left:4px solid var(--hot);font-size:14px}.viejo[hidden]{display:none}
.note.mal:before{background:var(--hot)}
.empty{padding:40px;text-align:center;color:var(--mute);background:var(--card);border-radius:14px;border:1px dashed var(--line)}
.back{display:inline-block;margin-bottom:12px;color:var(--pri);text-decoration:none;font-weight:500}
.dhead{--a:var(--pri);--as:var(--pris);background:var(--card);border-radius:16px;padding:22px;display:grid;gap:14px;border:1px solid var(--line);border-top:5px solid var(--a);box-shadow:var(--sh)}
.dhead h2{margin:0;font-size:clamp(25px,3.4vw,34px);line-height:1.12;letter-spacing:-.01em;font-weight:700;color:var(--prid)}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:10px}
.kpi{border-radius:12px;padding:12px 14px;background:var(--bg);display:grid;gap:4px;align-content:start}
.kpi .v{font-size:22px;font-weight:700;line-height:1.15}.kpi .l{font-size:13px;color:var(--mute)}
.kpi.hot{background:var(--as)}.kpi.hot .v{color:var(--a)}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:14px;margin-top:14px}
.box{background:var(--card);border-radius:16px;padding:20px;border:1px solid var(--line);box-shadow:var(--sh)}.box h3{margin:0 0 12px;font-size:17px;font-weight:700;color:var(--prid)}
table{width:100%;border-collapse:collapse;font-size:14.5px}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--mute);font-weight:600;font-size:13px;background:var(--bg)}td.n{text-align:right;font-variant-numeric:tabular-nums}
.proof{display:grid;gap:12px;font-size:14.5px}.proof q{quotes:none;display:block;border-left:3px solid var(--pri);background:var(--pris);padding:6px 10px;border-radius:0 8px 8px 0;margin-top:4px}
.proof small{color:var(--mute)}.proof q{overflow-wrap:anywhere}
ol.tl{list-style:none;margin:0;padding:0}
ol.tl li{display:grid;grid-template-columns:16px minmax(0,1fr);gap:12px;padding-bottom:14px;position:relative}
ol.tl li:before{content:"";width:12px;height:12px;border-radius:50%;background:var(--card);border:2px solid var(--pri);margin-top:5px}
ol.tl li:not(:last-child):after{content:"";position:absolute;left:6px;top:20px;bottom:0;width:2px;background:var(--line)}
ol.tl small{display:block;color:var(--mute)}
.links{display:grid;gap:8px}
.links a{display:flex;justify-content:space-between;align-items:center;min-height:48px;padding:0 14px;border-radius:10px;background:var(--bg);border:1px solid var(--line);text-decoration:none;font-weight:600;color:var(--prid)}
.links a.main{background:var(--pri);border-color:var(--pri);color:#fff}
.box>p{margin:0 0 10px}
.foot{font-size:13px;color:var(--mute);margin-top:22px;max-width:80ch}
.aviso{background:var(--hots);border-left:4px solid var(--hot);border-radius:8px;padding:10px 14px;font-size:14px}
.nota{font-size:13px;color:var(--mute);margin-top:10px;line-height:1.5}
@media (max-width:900px){
.layout{grid-template-columns:minmax(0,1fr)}
.abrir{display:inline-flex;align-items:center;gap:8px;height:42px;padding:0 16px;border-radius:10px;border:1px solid var(--pri);background:var(--card);color:var(--pri);font-weight:600;cursor:pointer}
.abrir b{background:var(--pri);color:#fff;border-radius:999px;font-size:12px;min-width:20px;padding:0 6px;text-align:center}
.filtros{display:none;position:fixed;inset:0;z-index:20;border-radius:0;max-height:none;border:0}
.filtros.open{display:flex}
.ffoot{display:flex;gap:8px;padding:12px 16px;border-top:1px solid var(--line)}
.ffoot button{flex:1;height:48px;border-radius:10px;border:0;background:var(--pri);color:#fff;font-weight:700;cursor:pointer}
.ffoot .link{flex:none;background:none;color:var(--pri)}
.bar select{margin-left:0}
}
@media (max-width:560px){.search button{display:none}.search input{flex-basis:100%}}
"""

LOGO = ('<svg width="34" height="34" viewBox="0 0 34 34" aria-hidden="true"><rect width="34" height="34" rx="8" fill="#0b5cad"/>'
        '<circle cx="17" cy="17" r="10.5" fill="none" stroke="#fff" stroke-width="1.6"/><circle cx="17" cy="17" r="5.5" fill="none" '
        'stroke="#9cc3ee" stroke-width="1.6"/><path d="M17 17L25 10.5" stroke="#f2b400" stroke-width="2.4" stroke-linecap="round"/>'
        '<circle cx="17" cy="17" r="2" fill="#f2b400"/></svg>')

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


TIPO_IDIOMA = {"requisito": "requisito", "mérito": "cuenta como mérito", "posible": "consultar bases"}


def etiqueta_idioma(d: dict | None) -> str:
    """«Valenciano: requisito» si el anuncio lo dice; «Catalán: consultar bases» si solo se sabe por la comunidad."""
    if not d:
        return ""
    v = d["valor"]
    lengua = v["lengua"][:1].upper() + v["lengua"][1:]
    titulo = e(" ".join(d.get("nota", [])) or d.get("cita", ""))
    return f'<span class="tag" title="{titulo}">{e(lengua)}: {e(TIPO_IDIOMA.get(v["tipo"], v["tipo"]))}</span>'


def kpi_plazas(f: dict, r: dict, reserva: str) -> str:
    """Plazas de turno libre; si el BOE solo da el total, el total con la etiqueta «Total»; si no hay
    cifra, el motivo y dónde mirarla."""
    pl = f.get("plazas_libre")
    if r["l"] is not None:
        notas = [n for n in (pl or {}).get("nota", []) if n != "suma de los puestos"]
        nota = "<br><small>" + e(" · ".join(notas)) + "</small>" if notas else ""
        return (f'<div class="kpi hot"><span class="v">{miles(r["l"])}</span><span class="l">Plazas de turno libre '
                f'{sello(pl)}{reserva}{nota}</span></div>')
    tot = f.get("plazas_total")
    if tot:
        return (f'<div class="kpi hot"><span class="v">{miles(tot["valor"])}</span><span class="l">Plazas en total '
                f'<span class="c ori">Total</span><br><small>Cifra del resumen oficial del BOE: incluye la reserva para personas '
                f'con discapacidad; las bases dicen cuántas son de turno libre.</small></span></div>')
    motivo = f.get("plazas_motivo") or "el anuncio no da la cifra"
    return (f'<div class="kpi hot"><span class="v">Ver bases</span><span class="l">Plazas de turno libre {sello(None)}'
            f'<br><small>{e(motivo[:1].upper() + motivo[1:])}. Las cifras están en las bases (enlace abajo).</small></span></div>')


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
        # Total del resumen del BOE cuando no separa turnos (incluye la reserva de discapacidad).
        "lt": (f.get("plazas_total") or {}).get("valor"),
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
        # Para el buscador: todos los puestos (la tarjeta solo nombra tres), su cuerpo del catálogo y el título del BOE.
        "k": " ".join(dict.fromkeys(x for p in f["puestos"] for x in (p["denominacion"], p.get("cuerpo") or "", p.get("area") or "") if x))
             + " " + f["titulo"],
    }


def cabecera(titulo: str, descripcion: str, raiz: str, canonical: str = "") -> str:
    can = f'<link rel="canonical" href="{e(canonical)}">' if canonical else ""
    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)}</title><meta name="description" content="{e(descripcion)}">{can}
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Public+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{raiz}estilo.css"></head><body>
<header><div class="top"><a class="logo" href="{raiz}index.html">{LOGO}<span>OPORADAR<small>Oposiciones y empleo público</small></span></a>
<span class="note" id="note">Actualizado cada día · cada dato con su fuente</span></div></header>"""


PIE = ('<p class="foot">Los datos salen del Boletín Oficial del Estado; las oposiciones de las comunidades autónomas, del '
       'buscador de empleo público del Punto de Acceso General (Ministerio para la Transformación Digital y de la Función '
       'Pública, sello «PAG»), que las recoge de cada boletín autonómico; en Cataluña, también del CIDO de la Diputació de '
       'Barcelona (datos abiertos, CC BY 4.0) y de las bases publicadas en los boletines catalanes, el BOCM (Madrid), el BOIB (Illes Balears) y los boletines provinciales de Sevilla, Granada, A Coruña, Toledo, Gipuzkoa, Cáceres, Huelva, Ciudad Real, Alicante, Valencia, Castellón, Las Palmas y Santa Cruz de Tenerife. Se actualizan cada día. '
       'Un sello azul oscuro («BOE», «CIDO», «BOPB»...) indica que el dato aparece literalmente en esa fuente; «Orientativo», que sale de tablas generales por grupo (titulación mínima y '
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
            f"<tr><td>{e(p['denominacion'])}{'<br><small>' + e(p['cuerpo']) + '</small>' if p['cuerpo'] and p['cuerpo'] != p['denominacion'] else ''}"
            f"{'<br><small>' + e(p['regimen']) + '</small>' if len(f.get('regimenes') or []) > 1 and p.get('regimen') else ''}</td>"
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
             ("Dónde inscribirse", f.get("inscripcion")), ("Fecha del primer examen", f.get("fecha_examen")),
             ("Idioma", f.get("idioma"))]:
        if d and d.get("cita") and d["cita"] not in vistos and d.get("confianza") == "verificado":
            vistos.add(d["cita"])
            fuente = NOMBRE_FUENTE.get(d.get("fuente", ""), d.get("fuente", ""))
            pruebas.append(f"<div><b>{nombre}</b> <small>{e(fuente)} {e(d.get('documento', '') if d.get('fuente') == 'BOE' else '')}</small>"
                           f"<q>{e(d['cita'])}</q></div>")
    if nota:
        pruebas.append(f"<div><b>Tasa</b><small> las bases publicadas en el {e(NOMBRE_FUENTE.get(nota['fuente'], nota['fuente']))} "
                       f"no mencionan tasa ni derechos de examen.</small></div>")
    for nombre, d in (("Plazas en total", f.get("plazas_total")), ("Plazas de turno libre", f.get("plazas_libre"))):
        notas = [n for n in (d or {}).get("nota", []) if n != "suma de los puestos"]
        if d and d.get("confianza") != "verificado" and notas:
            cita = f"<q>{e(d['cita'])}</q>" if d.get("cita") else ""
            pruebas.append(f"<div><b>{nombre}</b><small> {e('; '.join(notas))}.</small>{cita}</div>")
    if fl and fl["confianza"] == "calculado":
        pruebas.append("<div><b>Fecha límite</b><small> calculada desde la fecha de publicación con los festivos "
                       "nacionales; un festivo local o autonómico puede moverla un día.</small></div>")

    docs = "".join(
        f"<li><span><b>{FICHA_FUENTE.get(d.get('fuente', ''), '') or NOMBRE_PAPEL.get(d['papel'], d['papel'])}</b> · {fecha_larga(d['fecha_pub'])}"
        f"<small><a href=\"{e(d['url'] or 'https://www.boe.es/diario_boe/txt.php?id=' + d['referencia'])}\" rel=\"noopener\">"
        f"{e(d['referencia'] if d.get('fuente', 'BOE') == 'BOE' else NOMBRE_FUENTE.get(d['fuente'], d['fuente']))}</a></small></span></li>"
        for d in f["documentos"])
    boes = [d for d in f["documentos"] if d.get("fuente", "BOE") == "BOE"]
    ultimo = boes[0] if boes else None
    enlace_boe = ultimo["url"] if ultimo and ultimo["url"] else (
        f"https://www.boe.es/diario_boe/txt.php?id={ultimo['referencia']}" if ultimo else "https://www.boe.es")
    texto_enlace = "Ver en el BOE"
    if not boes:
        # Convocatoria autonómica: la disposición en el boletín de la comunidad.
        conv = next((d for d in f["documentos"] if d["papel"] in ("convocatoria", "extracto") and d.get("url")), None)
        if conv:
            enlace_boe, texto_enlace = conv["url"], f"Ver en el {conv['fuente']}"
    aviso = ('<p class="aviso">Esta convocatoria tiene correcciones o ampliaciones publicadas después. Revisa los '
             'anuncios de la derecha.</p>') if f["avisos"] else ""
    tags = f'<span class="tag amb">{e(f["ambito"])}</span>' + (f'<span class="tag">{e(lugar)}</span>' if lugar else "") + \
        (f'<span class="tag">{e(f["regimen"])}</span>' if f["regimen"] else "") + \
        ('<span class="tag">Plazo cerrado</span>' if r["x"] else "") + etiqueta_idioma(f.get("idioma"))

    return cabecera(f"{titulo} · {f['organismo']} | OPORADAR", desc, "../") + f"""
<main><a class="back" href="../index.html">← Todas las convocatorias</a>
<section class="dhead {clase_ambito(f['ambito'])}"><div class="meta">{tags}</div><h2>{e(titulo)}</h2><div class="org">{e(f['organismo'])}</div>{aviso}
<div class="kpis">
{kpi_plazas(f, r, reserva)}
<div class="kpi"><span class="v">{cierre}</span><span class="l"><span id="queda" data-f="{e(fl['valor']) if fl else ''}">{cierre_l}</span> {sello(fl, calculada=True)}</span></div>
<div class="kpi"><span class="v">{tasa}</span><span class="l">Tasa de examen {sello(f['tasa']) if not nota else '<span class="c ori">Las bases no la mencionan</span>'}</span></div>
<div class="kpi"><span class="v">{sueldo}</span><span class="l">{sueldo_l} {sello({'confianza': 'orientativo'} if r['su'] else None)}</span></div>
{kpi_examen(f)}
</div>{'<small>' + e(plazo_txt) + '</small>' if plazo_txt else ''}</section>
<div class="cols">
<section class="box" style="grid-column:1/-1"><h3>Puestos</h3>{tabla}</section>
{caja_examen(f)}
<section class="box"><h3>De dónde sale cada dato</h3><div class="proof">{''.join(pruebas) or '<p>Sin citas.</p>'}</div></section>
<section class="box"><h3>Anuncios publicados</h3><ol class="tl">{docs}</ol>
<div class="links">{enlace_inscripcion(f)}<a class="{'main' if not f.get('inscripcion') else ''}" href="{e(enlace_boe)}" rel="noopener">{e(texto_enlace)} <span>→</span></a>{'<a href="' + e(f['bases']) + '" rel="noopener">Ver las bases <span>→</span></a>' if f.get('bases') else ''}</div></section>
</div>{PIE}</main>{JS_FICHA}</body></html>"""


# Los días que quedan se cuentan con la fecha de quien mira la ficha, no con la del día en que se generó.
JS_FICHA = """<script>(function(){var q=document.getElementById("queda"),f=q&&q.dataset.f;if(!f)return;
var h=new Date();h.setHours(12,0,0,0);var d=Math.round((new Date(f+"T12:00")-h)/864e5);
q.textContent=d<0?"Plazo cerrado":d===0?"Cierra hoy":"Fecha límite · "+(d===1?"queda 1 día":"quedan "+d+" días");})();</script>"""


GRUPOS = ["A1", "A2", "B", "C1", "C2", "AP"]
AMBITOS = ["Estatal", "Autonómico", "Local", "Justicia", "Universidades"]


def clase_ambito(a: str) -> str:
    """a-estatal, a-autonomico...: el color de cada administración."""
    return "a-" + re.sub(r"[^a-z]", "", html.unescape(a).lower().translate(str.maketrans("áéíóú", "aeiou")))


def pagina_lista(resumenes: list[dict], hoy: datetime.date) -> str:
    datos = json.dumps(resumenes, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    grupos = json.dumps({g: catalogo.titulacion_orientativa(g) for g in GRUPOS}, ensure_ascii=False)
    return cabecera("OPORADAR · Oposiciones y empleo público abiertos hoy",
                    "Oposiciones y plazas de empleo público del BOE en fichas claras: plazas de turno libre, fecha "
                    "límite, tasa, titulación y sueldo, con la fuente de cada dato.", "") + f"""
<section class="hero"><div><h1>Oposiciones y empleo público abiertos hoy</h1>
<p>Cada ficha muestra las plazas de turno libre, la fecha límite, la tasa, la titulación y el sueldo, con la frase del boletín de la que sale cada dato.</p>
<form class="search" role="search" onsubmit="return false"><input id="q" type="search" placeholder="Busca un puesto, organismo, municipio o provincia" aria-label="Buscar" autocomplete="off">
<button type="submit">Buscar</button></form>
<div class="quick" id="quick"><span>Atajos:</span></div></div></section>
<main><div class="layout">
<aside class="filtros" id="filtros" aria-label="Filtros">
<div class="fhead"><h2>Filtrar</h2><button type="button" class="link" id="limpiar">Borrar filtros</button></div>
<div class="fbody">
<fieldset class="fg"><legend>Plazo de inscripción</legend><div class="seg" id="f-plazo"></div></fieldset>
<fieldset class="fg"><legend>Administración</legend><div id="f-amb"></div></fieldset>
<div class="fg"><span class="t">Lugar</span><select id="f-ccaa" aria-label="Comunidad autónoma"></select><select id="f-prov" aria-label="Provincia"></select></div>
<fieldset class="fg"><legend>Grupo y titulación</legend><div id="f-grp"></div></fieldset>
<fieldset class="fg"><legend>Plazas de turno libre</legend><div class="seg" id="f-plz"></div></fieldset>
<div class="fg"><span class="t">Salario y tasa</span><select id="f-sal" aria-label="Salario mínimo"></select><select id="f-tasa" aria-label="Tasa máxima"></select></div>
<fieldset class="fg"><legend>Temario</legend><div class="seg" id="f-tem"></div></fieldset>
<fieldset class="fg"><legend>Publicada</legend><div class="seg" id="f-pub"></div></fieldset>
<fieldset class="fg"><legend>Examen</legend><label class="opt"><input type="checkbox" id="f-exa"> Con fecha o previsión de examen<span class="k" id="k-exa"></span></label></fieldset>
</div>
<div class="ffoot"><button type="button" class="link" id="limpiar2">Borrar</button><button type="button" id="cerrar">Ver resultados</button></div>
</aside>
<div><div class="bar"><button type="button" class="abrir" id="abrir" aria-controls="filtros" aria-expanded="false">Filtros <b id="nact" hidden></b></button>
<span class="n" id="count" aria-live="polite"></span>
<select id="sort" aria-label="Ordenar"><option value="cierre">Cierran antes</option><option value="plazas">Más plazas</option><option value="recientes">Más recientes</option><option value="salario">Mejor pagadas</option><option value="tasa">Tasa más baja</option></select></div>
<div class="activos" id="activos"></div>
<p class="viejo" id="viejo" hidden></p>
<p class="sin" id="sin" hidden></p>
<div class="legend"><span><span class="c ver">BOE</span> sale literal del boletín</span><span><span class="c ori">Orientativo</span> según el grupo</span><span><span class="c bas">Consultar bases</span> el boletín no lo dice</span></div>
<div class="grid" id="grid"></div></div></div>{PIE}</main>
<script>
const D={datos};
const GEN="{hoy.isoformat()}";
const GT={grupos};
const AMB={json.dumps(AMBITOS, ensure_ascii=False)};
""" + JS_LISTA + "</script></body></html>"


# El buscador y los filtros de la lista. Sin dependencias; el estado va en la dirección (?q=...&amb=...)
# para poder compartir o guardar una búsqueda.
JS_LISTA = r"""
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"})[c]);
const eur=v=>v==null?"":Math.round(v).toLocaleString("es-ES")+" €";
const fecha=s=>s?new Date(s+"T12:00").toLocaleDateString("es-ES",{day:"numeric",month:"short"}):"";
const fechaA=s=>new Date(s+"T12:00").toLocaleDateString("es-ES",{day:"numeric",month:"short",year:"numeric"});
const mes=s=>new Date(s+"-15T12:00").toLocaleDateString("es-ES",{month:"long",year:"numeric"});
const norm=s=>String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
const cls=a=>"a-"+norm(a).replace(/[^a-z]/g,"");
const COLOR={"Estatal":"#0b5cad","Autonómico":"#0e7c86","Local":"#2e8540","Justicia":"#6b3fb6","Universidades":"#b45f06"};
const HOY=new Date();HOY.setHours(12,0,0,0);
const hace=n=>{const d=new Date(HOY);d.setDate(d.getDate()-n);return d.toISOString().slice(0,10);};
// Los días que quedan se cuentan con la fecha de quien mira la página, no con la del día en que se generó.
for(const x of D){x.temas=x.te||x.tx||x.tm||null;x.txt=norm([x.n,x.o,x.p,x.r,x.a,x.t,(x.g||[]).join(" "),x.k].join(" "));
 if(x.f){x.d=Math.round((new Date(x.f+"T12:00")-HOY)/864e5);x.x=x.d<0;}}
const VIEJO=Math.round((HOY-new Date(GEN+"T12:00"))/864e5);
$("note").textContent="Datos del "+new Date(GEN+"T12:00").toLocaleDateString("es-ES",{day:"numeric",month:"long"})+" · cada dato con su fuente";
if(VIEJO>2){$("note").classList.add("mal");$("viejo").hidden=false;$("viejo").textContent="Aviso: esta página lleva "+VIEJO+" días sin actualizarse. Puede faltar alguna convocatoria reciente; los plazos sí están calculados con la fecha de hoy.";}

// Cada filtro: valor por defecto, cómo se comprueba y cómo se describe en las etiquetas de filtros activos.
const SEG={
 plazo:[["abiertas","Abiertas"],["7","Cierran en 7 días"],["todas","Todas"]],
 plz:[["0","Cualquiera"],["5","5 o más"],["20","20 o más"],["100","100 o más"]],
 tem:[["0","Cualquiera"],["40","Hasta 40 temas"],["60","Hasta 60"],["90","Hasta 90"]],
 pub:[["0","Cuando sea"],["7","Última semana"],["30","Último mes"]],
};
const SAL=[["0","Cualquier salario"],["18000","Desde 18.000 €/año"],["22000","Desde 22.000 €/año"],["26000","Desde 26.000 €/año"],["32000","Desde 32.000 €/año"]];
const TASA=[["","Cualquier tasa"],["0","Sin tasa"],["15","Hasta 15 €"],["30","Hasta 30 €"],["50","Hasta 50 €"]];
const DEF={q:"",plazo:"abiertas",amb:[],ccaa:"",prov:"",grp:[],plz:"0",sal:"0",tasa:"",tem:"0",pub:"0",exa:false,inc:false,sort:"cierre"};
let F=JSON.parse(JSON.stringify(DEF));

const PRUEBA={
 q:(x,v)=>{const w=norm(v).split(/\s+/).filter(Boolean);return w.every(p=>x.txt.includes(p));},
 plazo:(x,v)=>v==="todas"||(!x.x&&(v!=="7"||(x.d!=null&&x.d<=7))),
 amb:(x,v)=>!v.length||v.includes(x.a),
 ccaa:(x,v)=>!v||x.r===v,
 prov:(x,v)=>!v||x.p===v,
 // Con F.inc también pasan las convocatorias cuyo boletín no da ese dato (no se sabe si cumplen).
 grp:(x,v)=>!v.length||((x.g||[]).length?x.g.some(g=>v.includes(g)):F.inc),
 plz:(x,v)=>v==="0"||((x.l??x.lt)!=null?(x.l??x.lt)>=+v:F.inc),
 sal:(x,v)=>v==="0"||(x.su!=null?x.su>=+v:F.inc),
 tasa:(x,v)=>v===""||(x.ta!=null?x.ta<=+v:(x.tn===1||F.inc)),
 tem:(x,v)=>v==="0"||(x.temas!=null?x.temas<=+v:F.inc),
 pub:(x,v)=>v==="0"||x.pu>=hace(+v),
 exa:(x,v)=>!v||!!(x.ex||x.ep),
};
const pasa=(x,salvo)=>Object.keys(PRUEBA).every(k=>k===salvo||PRUEBA[k](x,F[k]));
const cuenta=(k,v)=>{const g=F[k];F[k]=v;const n=D.filter(x=>pasa(x)).length;F[k]=g;return n;};

// Construcción de los controles (una sola vez).
function seg(id,k){$(id).innerHTML=SEG[k].map(([v,t])=>`<label><input type="radio" name="${k}" value="${v}"><span>${t}</span></label>`).join("");
 $(id).addEventListener("change",ev=>{F[k]=ev.target.value;cambia();});}
seg("f-plazo","plazo");seg("f-plz","plz");seg("f-tem","tem");seg("f-pub","pub");
const ambs=AMB.filter(a=>D.some(x=>x.a===a));
$("f-amb").innerHTML=ambs.map(a=>`<label class="opt"><input type="checkbox" value="${esc(a)}"><span class="dot" style="background:${COLOR[a]||"#888"}"></span>${esc(a)}<span class="k"></span></label>`).join("");
$("f-amb").addEventListener("change",()=>{F.amb=[...$("f-amb").querySelectorAll("input:checked")].map(i=>i.value);cambia();});
const grps=Object.keys(GT).filter(g=>D.some(x=>(x.g||[]).includes(g)));
const NG=g=>g==="AP"?"Agrup. profesionales":"Grupo "+g;
$("f-grp").innerHTML=grps.map(g=>`<label class="opt"><input type="checkbox" value="${g}"><span>${NG(g)}<small>${esc(GT[g])}</small></span><span class="k"></span></label>`).join("");
$("f-grp").addEventListener("change",()=>{F.grp=[...$("f-grp").querySelectorAll("input:checked")].map(i=>i.value);cambia();});
const sel=(id,k,ops)=>{$(id).innerHTML=ops.map(([v,t])=>`<option value="${v}">${t}</option>`).join("");$(id).addEventListener("change",()=>{F[k]=$(id).value;if(k==="ccaa")F.prov="";cambia();});};
sel("f-sal","sal",SAL);sel("f-tasa","tasa",TASA);
const CCAA=[...new Set(D.map(x=>x.r).filter(Boolean))].sort((a,b)=>a.localeCompare(b,"es"));
sel("f-ccaa","ccaa",[["","Todas las comunidades"],...CCAA.map(c=>[esc(c),esc(c)])]);
$("f-prov").addEventListener("change",()=>{F.prov=$("f-prov").value;cambia();});
$("f-exa").addEventListener("change",()=>{F.exa=$("f-exa").checked;cambia();});
$("sort").addEventListener("change",()=>{F.sort=$("sort").value;cambia();});
let tq;$("q").addEventListener("input",()=>{clearTimeout(tq);tq=setTimeout(()=>{F.q=$("q").value;cambia();},120);});
const limpiar=()=>{const s=F.sort;F=JSON.parse(JSON.stringify(DEF));F.sort=s;cambia();};
$("limpiar").onclick=limpiar;$("limpiar2").onclick=limpiar;
const panel=a=>{$("filtros").classList.toggle("open",a);$("abrir").setAttribute("aria-expanded",a);document.body.style.overflow=a?"hidden":"";};
$("abrir").onclick=()=>panel(true);$("cerrar").onclick=()=>panel(false);
document.addEventListener("keydown",ev=>{if(ev.key==="Escape")panel(false);});

// Atajos: búsquedas frecuentes con un clic.
const ATAJOS=[["Cierran esta semana",{plazo:"7"}],["Sin carrera (C1, C2, AP)",{grp:["C1","C2","AP"]}],["Estatales",{amb:["Estatal"]}],["Más de 20 plazas",{plz:"20"}],["Publicadas esta semana",{pub:"7"}]];
$("quick").insertAdjacentHTML("beforeend",ATAJOS.map(([t],i)=>`<button type="button" class="chip" data-i="${i}">${t}</button>`).join(""));
$("quick").addEventListener("click",ev=>{const b=ev.target.closest(".chip");if(!b)return;const [,c]=ATAJOS[b.dataset.i];
 const on=b.getAttribute("aria-pressed")==="true";for(const k in c)F[k]=on?JSON.parse(JSON.stringify(DEF[k])):JSON.parse(JSON.stringify(c[k]));cambia();});

// Dirección <-> estado.
const LISTAS=["amb","grp"],BOOL=["exa","inc"];
function leeURL(){const u=new URLSearchParams(location.search);for(const k in DEF){if(!u.has(k))continue;const v=u.get(k);
 F[k]=LISTAS.includes(k)?v.split(",").filter(Boolean):BOOL.includes(k)?v==="1":v;}}
function escribeURL(){const u=new URLSearchParams();for(const k in DEF){const v=F[k],d=DEF[k];
 if(JSON.stringify(v)===JSON.stringify(d))continue;u.set(k,LISTAS.includes(k)?v.join(","):BOOL.includes(k)?"1":v);}
 const s=u.toString();history.replaceState(null,"",s?"?"+s:location.pathname);}

function etiquetas(){const t=[],lab=(k,ops)=>ops.find(o=>o[0]===F[k])?.[1];
 if(F.q)t.push(["q","«"+F.q+"»"]);
 if(F.plazo!==DEF.plazo)t.push(["plazo",lab("plazo",SEG.plazo)]);
 for(const a of F.amb)t.push(["amb:"+a,a]);
 if(F.ccaa)t.push(["ccaa",F.ccaa]);if(F.prov)t.push(["prov",F.prov]);
 for(const g of F.grp)t.push(["grp:"+g,NG(g)]);
 for(const [k,ops] of [["plz",SEG.plz],["tem",SEG.tem],["pub",SEG.pub],["sal",SAL],["tasa",TASA]])if(F[k]!==DEF[k])t.push([k,(k==="plz"?"Plazas: ":k==="pub"?"Publicada: ":"")+lab(k,ops)]);
 if(F.exa)t.push(["exa","Con examen"]);return t;}
$("activos").addEventListener("click",ev=>{const b=ev.target.closest("button");if(!b)return;const k=b.dataset.k;
 if(k==="*")return limpiar();const [c,v]=k.split(":");
 F[c]=v!=null?F[c].filter(x=>x!==v):JSON.parse(JSON.stringify(DEF[c]));if(c==="ccaa")F.prov="";cambia();});

function pintaControles(){
 $("q").value!==F.q&&($("q").value=F.q);
 for(const k in SEG)for(const i of document.getElementsByName(k)){i.checked=i.value===F[k];}
 for(const i of $("f-amb").querySelectorAll("input")){i.checked=F.amb.includes(i.value);
  const n=cuenta("amb",[i.value]);i.parentNode.querySelector(".k").textContent=n;i.parentNode.classList.toggle("cero",!n&&!i.checked);}
 for(const i of $("f-grp").querySelectorAll("input")){i.checked=F.grp.includes(i.value);
  const n=cuenta("grp",[i.value]);i.parentNode.querySelector(".k").textContent=n;i.parentNode.classList.toggle("cero",!n&&!i.checked);}
 const conCcaa=D.filter(x=>pasa(x,"ccaa")&&PRUEBA.prov(x,""));
 for(const o of $("f-ccaa").options)if(o.value){const n=conCcaa.filter(x=>x.r===o.value).length;o.textContent=o.value+" ("+n+")";}
 $("f-ccaa").value=F.ccaa;
 const base=D.filter(x=>pasa(x,"prov"));
 const P=[...new Set(D.filter(x=>!F.ccaa||x.r===F.ccaa).map(x=>x.p).filter(Boolean))].sort((a,b)=>a.localeCompare(b,"es"));
 $("f-prov").innerHTML=`<option value="">${F.ccaa?"Todas las provincias":"Todas las provincias"}</option>`+P.map(p=>`<option value="${esc(p)}">${esc(p)} (${base.filter(x=>x.p===p).length})</option>`).join("");
 $("f-prov").value=F.prov;
 $("f-sal").value=F.sal;$("f-tasa").value=F.tasa;$("f-exa").checked=F.exa;$("k-exa").textContent=cuenta("exa",true);$("sort").value=F.sort;
 const et=etiquetas();
 $("activos").innerHTML=et.map(([k,t])=>`<button type="button" data-k="${esc(k)}" aria-label="Quitar filtro ${esc(t)}">${esc(t)}</button>`).join("")+(et.length>1?'<button type="button" class="todo" data-k="*">Borrar todo</button>':"");
 const n=et.filter(([k])=>k!=="q").length;$("nact").hidden=!n;$("nact").textContent=n;
 for(const b of $("quick").querySelectorAll(".chip")){const [,c]=ATAJOS[b.dataset.i];b.setAttribute("aria-pressed",Object.keys(c).every(k=>JSON.stringify(F[k])===JSON.stringify(c[k])));}
}

// Filtros que dejan fuera las convocatorias sin ese dato: se dice cuántas son y se pueden incluir.
const CON_DATO=[["grp",x=>(x.g||[]).length,"el grupo"],["plz",x=>x.l!=null||x.lt!=null,"las plazas"],["sal",x=>x.su!=null,"el salario"],["tasa",x=>x.ta!=null||x.tn===1,"la tasa"],["tem",x=>x.temas!=null,"el número de temas"]];
function avisoSinDato(){const act=CON_DATO.filter(([k])=>JSON.stringify(F[k])!==JSON.stringify(DEF[k]));
 if(!act.length){$("sin").hidden=true;return;}
 const g=F.inc;F.inc=true;const con=D.filter(x=>pasa(x));F.inc=g;
 const n=con.filter(x=>act.some(([,tiene])=>!tiene(x))).length;
 if(!n){$("sin").hidden=true;return;}
 const que=act.map(a=>a[2]).join(", ").replace(/, ([^,]*)$/," ni $1");
 $("sin").hidden=false;
 $("sin").innerHTML=(F.inc?`Se incluyen <b>${n}</b> ${n===1?"convocatoria cuyo boletín no indica":"convocatorias cuyo boletín no indica"} ${que}.`:
  `Hay <b>${n}</b> ${n===1?"convocatoria más que cumple":"convocatorias más que cumplen"} lo demás, pero su boletín no indica ${que} y no se ${n===1?"muestra":"muestran"}.`)+
  ` <button type="button" class="link" id="inc">${F.inc?"Ocultarlas":"Mostrarlas también"}</button>`;}
$("sin").addEventListener("click",ev=>{if(ev.target.id==="inc"){F.inc=!F.inc;cambia();}});

function cierre(x){if(!x.f)return x.x?['—','Sin fecha publicada; plazo probablemente cerrado','']:x.pz?['Plazo',esc(x.pz),'']:['—','Fecha límite en las bases',''];
 if(x.d<0)return[fecha(x.f),'Plazo cerrado',''];if(x.d===0)return['Hoy','Cierra hoy','hot'];
 return[x.d+(x.d===1?' día':' días'),(x.d===1?'Queda':'Quedan')+' · hasta el '+fecha(x.f),x.d<=5?'hot':''];}
function tarjeta(x){const [cv,cl,ch]=cierre(x);
 return `<a class="card ${cls(x.a)}${x.x?' closed':''}" href="o/${x.s}.html"><div><div class="meta"><span class="tag amb">${esc(x.a)}</span>${x.p?`<span class="tag">${esc(x.p)}</span>`:''}${(x.g||[]).length?`<span class="tag">${x.g.join(" · ")}</span>`:''}</div>
 <h3 style="margin-top:8px">${esc(x.n)}</h3><div class="org">${esc(x.o)}</div></div>
 <div class="big"><div class="pl"><div class="v">${x.l!=null?x.l.toLocaleString("es-ES"):x.lt!=null?x.lt.toLocaleString("es-ES"):'—'}</div><div class="l">${x.l==null&&x.lt!=null?'plazas en total':x.l==null?'plazas: ver bases':'plazas libres'}</div></div><div class="${ch}"><div class="v">${cv}</div><div class="l">${cl}</div></div></div>
 ${datos(x)}</a>`;}
function datos(x){const d=[],f=[];
 if(x.t)d.push(['Titulación',esc(x.t)+(x.tc?' <span class="c ver">BOE</span>':' <span class="c ori">Orientativo</span>')]);else f.push('titulación');
 if(x.te)d.push(['Temario',x.te+' temas']);else if(x.tx)d.push(['Temario','unos '+x.tx+' temas <span class="c ori">Aprox.</span>']);else if(x.tm)d.push(['Temario','al menos '+x.tm+' temas <span class="c ori">Mínimo legal</span>']);
 if(x.ej)d.push(['Pruebas',esc(x.ej)]);
 if(x.ex)d.push(['Examen',fechaA(x.ex)+' <span class="c ver">BOE</span>']);else if(x.ep)d.push(['Examen','hacia '+mes(x.ep)+' <span class="c ori">Aprox.</span>']);
 if(x.su)d.push([x.sb?'Sueldo base':'Salario',(x.sb?'':'desde ')+eur(x.su)+'/año <span class="c ori">Aprox.</span>']);else f.push('sueldo');
 if(x.ta!=null)d.push(['Tasa',x.ta.toLocaleString("es-ES",{minimumFractionDigits:2})+' € <span class="c ver">'+esc(x.tf||'BOE')+'</span>']);else if(x.tn)d.push(['Tasa','No figura en las bases']);else f.push('tasa');
 return (d.length?'<dl>'+d.map(([a,b])=>`<dt>${a}</dt><dd>${b}</dd>`).join('')+'</dl>':'')+
  (f.length?`<p class="falta"><span class="c bas">Consultar bases</span> ${f.join(', ')}</p>`:'');}
const ORDEN={plazas:(a,b)=>(b.l??-1)-(a.l??-1),recientes:(a,b)=>b.pu.localeCompare(a.pu),
 salario:(a,b)=>(b.su??-1)-(a.su??-1),tasa:(a,b)=>(a.ta??9e9)-(b.ta??9e9),
 cierre:(a,b)=>(a.x-b.x)||((a.d??999)-(b.d??999))};
let max=60;
function pinta(){const L=D.filter(x=>pasa(x)).sort(ORDEN[F.sort]||ORDEN.cierre);
 $("count").textContent=L.length.toLocaleString("es-ES")+(L.length===1?" convocatoria":" convocatorias");
 $("cerrar").textContent="Ver "+L.length.toLocaleString("es-ES")+(L.length===1?" convocatoria":" convocatorias");
 $("grid").innerHTML=L.slice(0,max).map(tarjeta).join("")||'<div class="empty">No hay convocatorias con estos filtros. Prueba a quitar alguno.</div>';
 if(L.length>max)$("grid").insertAdjacentHTML("beforeend",`<button type="button" class="chip" id="mas" style="grid-column:1/-1;justify-self:center;height:44px">Ver ${Math.min(60,L.length-max)} más de ${L.length-max}</button>`);}
$("grid").addEventListener("click",ev=>{if(ev.target.id==="mas"){max+=60;pinta();}});
function cambia(){max=60;escribeURL();pintaControles();pinta();avisoSinDato();}
leeURL();pintaControles();pinta();avisoSinDato();
"""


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
