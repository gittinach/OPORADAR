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
.c.ver,.c.of{background:#1d7a46;color:#fff}.c.ca{background:#0b5cad;color:#fff}
.c.ori,.c.ap{background:#fff3d6;color:#7a4d00;border:1px solid #f0c977}.c.bas,.c.sd{background:#eef1f5;color:#566275;border:1px solid #d3dae4}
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
.barra{position:sticky;top:0;z-index:15;background:rgba(243,246,250,.97);border-bottom:1px solid var(--line);padding:10px max(4vw,16px)}
.barra-in{max-width:1240px;margin:auto;display:grid;gap:10px}
.tabs{display:flex;gap:6px;flex-wrap:wrap}
.tabs button{min-height:42px;padding:0 16px;border-radius:10px;border:1px solid var(--line);background:var(--card);font-weight:600;cursor:pointer;display:inline-flex;align-items:center;gap:8px;color:var(--prid)}
.tabs button b{font-size:12.5px;background:var(--bg);color:var(--mute);border-radius:999px;padding:0 8px;font-variant-numeric:tabular-nums}
.tabs button[aria-selected=true]{background:var(--pri);border-color:var(--pri);color:#fff}.tabs button[aria-selected=true] b{background:rgba(255,255,255,.2);color:#fff}
.fbar{display:flex;gap:8px;flex-wrap:wrap;align-items:stretch}
.dd{position:relative}
.ddb{min-height:48px;padding:4px 34px 4px 14px;border-radius:12px;border:1px solid var(--line);background:var(--card);cursor:pointer;text-align:left;display:grid;line-height:1.2;position:relative;box-shadow:var(--sh)}
.ddb:after{content:"";position:absolute;right:14px;top:50%;width:7px;height:7px;border-right:2px solid var(--mute);border-bottom:2px solid var(--mute);transform:translateY(-70%) rotate(45deg)}
.ddb .t{font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;color:var(--mute)}
.ddb .val{font-size:15px;font-weight:600;color:var(--ink)}.ddb .val:empty{display:none}
.ddb.on{border-color:var(--pri);background:var(--pris)}.ddb.on .val{color:var(--prid)}
.ddb.mas{box-shadow:none;background:none;border-style:dashed}
.pop{position:absolute;top:calc(100% + 6px);left:0;z-index:30;width:min(360px,92vw);background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:0 12px 32px rgba(16,32,56,.18);padding:12px 16px;display:grid;gap:4px}
.pop[hidden]{display:none}.pop.der{left:auto;right:0}
.pop .ph{display:grid;margin-bottom:6px}.pop .ph small{color:var(--mute);font-size:13px}
.pop select{width:100%;height:44px;border-radius:10px;border:1px solid var(--line);background:var(--card);padding:0 10px;font-size:15px;margin-bottom:8px}
.pf{display:flex;gap:8px;justify-content:flex-end;margin-top:8px;padding-top:10px;border-top:1px solid var(--line)}
.pf .ok{height:44px;padding:0 18px;border-radius:10px;border:0;background:var(--pri);color:#fff;font-weight:700;cursor:pointer}
.card h3{margin-top:8px}
.tag.rg{background:#fff;color:var(--prid);border-color:#b9d0ee;font-weight:600}.tag.idi{background:#fff3d6;color:#7a4d00;border-color:#f0c977}
.cas{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.cs{border-radius:10px;padding:8px 10px 10px;background:var(--bg);display:grid;align-content:start;gap:1px;position:relative;min-height:92px}
.cs .ck{font-size:11.5px;font-weight:700;text-transform:uppercase;letter-spacing:.03em;color:var(--mute);padding-right:4px}
.cs .cv{font-size:18px;font-weight:700;line-height:1.2;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.cs .cl{font-size:12.5px;color:var(--mute);line-height:1.3}
.cs .c{justify-self:start;margin-top:4px}
.cs:first-child{background:var(--as)}.cs:first-child .cv{color:var(--a);font-size:22px}
.cs.s-sd .cv{color:var(--mute);font-weight:600;font-size:16px}
.cs.urge{background:var(--hots)}.cs.urge .cv,.cs.urge .cl{color:var(--hot)}
.grid{grid-template-columns:repeat(auto-fill,minmax(min(100%,370px),1fr))}
.casillas{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px}
.casillas .cs{min-height:112px;padding:12px 14px}.casillas .cv{font-size:22px}.casillas .cs:first-child .cv{font-size:28px}
details.como{margin-top:4px;font-size:14px}details.como summary{cursor:pointer;color:var(--pri);font-weight:600}
details.como dl{margin-top:10px;grid-template-columns:minmax(120px,auto) minmax(0,1fr)}
.acciones{display:flex;gap:10px;flex-wrap:wrap}
.acciones a{display:inline-flex;align-items:center;gap:8px;min-height:48px;padding:0 18px;border-radius:10px;border:1px solid var(--pri);background:var(--card);color:var(--pri);font-weight:700;text-decoration:none}
.acciones a.main{background:var(--pri);color:#fff}
@media (max-width:700px){
.cas,.casillas{grid-template-columns:repeat(2,minmax(0,1fr))}
.tabs{flex-wrap:nowrap;overflow-x:auto}.tabs button{min-height:38px;padding:0 12px;flex:none;font-size:15px}
.legend{gap:4px 10px;font-size:12px}.hero p{display:none}.hero{padding:18px 16px 16px}
.fbar{flex-wrap:nowrap;overflow-x:auto;padding-bottom:2px}.dd{position:static;flex:none}
.ddb{min-height:44px}
.pop,.pop.der{position:fixed;left:0;right:0;bottom:0;top:auto;width:auto;max-height:80vh;overflow:auto;border-radius:16px 16px 0 0;padding:16px 18px calc(16px + env(safe-area-inset-bottom))}
body.hoja:before{content:"";position:fixed;inset:0;background:rgba(16,32,56,.35);z-index:25}body.hoja .barra{z-index:40}
.pf .ok{flex:1}
}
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


# ---------------------------------------------------------------------------------------------
# Las seis casillas fijas de cada ficha (lista y página): siempre en el mismo orden y siempre
# rellenas, con el dato, con un dato aproximado marcado como tal o con el motivo de que falte.
# Sello: of = literal del boletín (verde) · ca = calculado o total (azul) · ap = aproximado (ámbar)
# · sd = sin dato (gris). «x» es la explicación que se despliega en la ficha.
# ---------------------------------------------------------------------------------------------

CASILLAS = ["Plazas", "Fin de inscripción", "Grupo y titulación", "Salario", "Tasa", "Temario y examen"]


def _cas(v: str, l: str, s: str, st: str, x: str = "") -> dict:
    return {"v": v, "l": l, "s": s, "st": st, "x": x}


def _fuente(d: dict | None) -> str:
    return (d or {}).get("fuente") or "BOE"


def es_laboral(f: dict) -> bool:
    regs = f.get("regimenes") or ([f["regimen"]] if f.get("regimen") else [])
    return bool(regs) and all(r == "Laboral" for r in regs)


def tipos_personal(f: dict) -> list[str]:
    """Pestañas en las que sale la ficha: «opo» (funcionarios y estatutarios) y «lab» (personal laboral).
    Un anuncio mixto sale en las dos. Sin dato se toma como oposición, salvo que el título diga laboral."""
    regs = set(f.get("regimenes") or ([f["regimen"]] if f.get("regimen") else []))
    if not regs and re.search(r"personal\s+laboral|laboral\s+fij", f.get("titulo", ""), re.I):
        regs = {"Laboral"}
    out = []
    if not regs or regs & {"Funcionario", "Estatutario"}:
        out.append("opo")
    if "Laboral" in regs:
        out.append("lab")
    return out


def casilla_plazas(f: dict) -> dict:
    pl, tot = f.get("plazas_libre"), f.get("plazas_total")
    disc = sum(p["discapacidad"]["valor"] for p in f["puestos"] if p.get("discapacidad") and p["discapacidad"]["valor"])
    if pl and pl["valor"] is not None:
        notas = [n for n in pl.get("nota", []) if n != "suma de los puestos"]
        if pl["valor"] == 0 and disc:
            return _cas(miles(disc), "reservadas a personas con discapacidad", "of", _fuente(pl),
                        "Todas las plazas de esta convocatoria son del turno reservado a personas con discapacidad.")
        linea = "de turno libre" + (f" + {miles(disc)} de reserva" if disc else "")
        if notas:
            return _cas(miles(pl["valor"]), linea, "ca", "Calculado", "; ".join(notas)[:1].upper() + "; ".join(notas)[1:] + ".")
        x = "Cifra del boletín" + (" (suma de los puestos de la convocatoria)" if pl["confianza"] == "calculado" else "") + \
            (f"; además hay {miles(disc)} plazas reservadas a personas con discapacidad." if disc else ".")
        return _cas(miles(pl["valor"]), linea, "of", _fuente(pl), x)
    if tot:
        return _cas(miles(tot["valor"]), "en total, incluye la reserva", "ca", "Total",
                    "Total del resumen oficial del BOE, que no separa el turno libre de la reserva para personas con "
                    "discapacidad. Las bases dicen cuántas son de cada turno.")
    motivo = f.get("plazas_motivo") or "el anuncio no da la cifra"
    if "varias plazas" in motivo:
        return _cas("Varias", "plazas por especialidad; ver bases", "sd", "Sin dato",
                    "El BOE dice «varias plazas» y reparte las cifras en un anexo de las bases. Consulta las bases.")
    return _cas("Ver bases", "el anuncio no da la cifra", "sd", "Sin dato",
                f"{motivo[:1].upper() + motivo[1:]}. Las cifras están en las bases (enlace en esta ficha).")


def casilla_fin(f: dict, hoy: datetime.date) -> dict:
    fl = f.get("fecha_limite")
    if fl:
        d = (datetime.date.fromisoformat(fl["valor"]) - hoy).days
        linea = "plazo cerrado" if d < 0 else "cierra hoy" if d == 0 else ("queda 1 día" if d == 1 else f"quedan {d} días")
        if fl["confianza"] == "calculado":
            plazo = f" ({texto_plazo(f['plazo']['valor'])})" if f.get("plazo") and isinstance(f["plazo"].get("valor"), dict) \
                and (f["plazo"]["valor"].get("dias") or f["plazo"]["valor"].get("meses")) else ""
            return _cas(fecha_larga(fl["valor"]), linea, "ca", "Calculado",
                        f"Contado desde la fecha de publicación{plazo} con los festivos nacionales; un festivo local o "
                        "autonómico puede moverla un día.")
        return _cas(fecha_larga(fl["valor"]), linea, "of", _fuente(fl), "Fecha que da el propio boletín.")
    v = (f.get("plazo") or {}).get("valor")
    if isinstance(v, dict) and (v.get("dias") or v.get("meses")):
        return _cas(texto_plazo(v, corto=True).split(" desde")[0], "desde que se publique en el otro boletín", "sd", "Sin fecha",
                    "El plazo empieza a contar cuando se publica el extracto en otro boletín (provincial o autonómico) "
                    "o en la sede del organismo. Consulta las bases.")
    if f.get("estado") == "cerrado":
        return _cas("Cerrado", "sin fecha publicada", "sd", "Sin dato",
                    "El boletín no da la fecha y el último anuncio tiene más de 45 días.")
    return _cas("Ver bases", "fecha en las bases", "sd", "Sin dato", "El anuncio no dice el plazo. Consulta las bases.")


def casilla_grupo(f: dict) -> dict:
    grupos = sorted({p["grupo"]["valor"] for p in f["puestos"] if p.get("grupo")})
    p0 = next((p for p in f["puestos"] if p.get("titulacion")), {})
    tit = p0.get("titulacion")
    if grupos:
        v = " · ".join(grupos)
        if tit and tit["confianza"] == "verificado":
            return _cas(v, tit["valor"], "of", _fuente(tit), "Titulación copiada literalmente del boletín.")
        linea = catalogo.titulacion_orientativa(grupos[0]) if len(grupos) == 1 else "varios grupos; ver la tabla de puestos"
        return _cas(v, linea or "titulación en las bases", "ap", "Aprox.",
                    "Titulación mínima que exige la ley para el grupo (Estatuto Básico del Empleado Público, art. 76); "
                    "las bases pueden pedir una concreta.")
    if es_laboral(f):
        return _cas("Laboral", "categoría de convenio; titulación en las bases", "sd", "Sin dato",
                    "El personal laboral se clasifica por categorías del convenio, no por los grupos de funcionario. "
                    "La titulación exigida está en las bases.")
    return _cas("Ver bases", "el anuncio no dice el grupo", "sd", "Sin dato", "El anuncio no indica el grupo. Consulta las bases.")


def casilla_salario(f: dict) -> dict:
    salarios = [p["salario"] for p in f["puestos"] if p.get("salario")]
    sueldos = [p["sueldo_base"]["valor"] for p in f["puestos"] if p.get("sueldo_base")]
    if salarios:
        s = min(salarios, key=lambda x: x["valor"])
        return _cas("desde " + euros(s["valor"]), "bruto al año", "ap", "Aprox.",
                    f"Sueldo base con dos pagas extra ({euros(s['sueldo'])}) más el complemento de destino del nivel "
                    f"{s['nivel']}, el más bajo del grupo {s['grupo']}, en 14 pagas ({euros(s['destino'])}). Tablas de "
                    "Hacienda de 2026; no incluye complemento específico ni trienios, así que el salario real es mayor.")
    if es_laboral(f):
        return _cas("Según convenio", "lo fija el convenio del organismo", "sd", "Sin dato",
                    "El personal laboral cobra según el convenio colectivo de cada organismo; el salario está en las bases o en el convenio.")
    if sueldos:
        return _cas(euros(min(sueldos)), "sueldo base al año", "ap", "Aprox.",
                    "Solo el sueldo base del grupo (tablas de Hacienda de 2026), sin complementos.")
    return _cas("Ver bases", "el anuncio no indica el grupo", "sd", "Sin dato",
                "Sin grupo conocido no se puede estimar el salario. Consulta las bases.")


def casilla_tasa(f: dict) -> dict:
    t = f.get("tasa")
    if t:
        return _cas(euros(t["valor"], True), "derechos de examen", "of", _fuente(t), "Importe general que fija la convocatoria; "
                    "suele haber reducciones (familia numerosa, desempleo, discapacidad).")
    if f.get("tasa_nota"):
        return _cas("No figura", "las bases no fijan tasa", "of", f["tasa_nota"]["fuente"], "Las bases publicadas no mencionan tasa ni derechos de examen.")
    if f["ambito"] == "Local":
        return _cas("Ver bases", "la fija la ordenanza municipal", "sd", "Sin dato",
                    "En los ayuntamientos la tasa la fija la ordenanza fiscal y suele estar en las bases del boletín provincial.")
    return _cas("Ver bases", "el anuncio no la indica", "sd", "Sin dato", "El anuncio no dice la tasa o da varios importes. Consulta las bases.")


def casilla_temario(f: dict) -> dict:
    tm, tx, tmin = f.get("temas"), f.get("temas_aprox"), f.get("temas_minimo")
    fx, pr = f.get("fecha_examen"), f.get("prevision_examen")
    examen = f"examen el {fecha_larga(fx['valor'])}" if fx else (f"examen hacia {mes_largo(pr['mes'])} (aprox.)" if pr else "")
    tipos = " · ".join(temario.tipos((f.get("examen") or {}).get("valor") or []))
    linea = examen or (tipos.lower() if tipos else "fecha de examen aún sin fijar")
    if tm:
        return _cas(f"{tm['valor']['temas']} temas", linea, "of", _fuente(tm), "Temas contados en el programa publicado en el boletín.")
    if tx:
        return _cas(f"unos {tx['valor']} temas", linea, "ap", "Aprox.",
                    f"Número de temas de la convocatoria de {tx['publicado'][:4]} del mismo cuerpo; esta no trae el temario en el BOE.")
    if tmin:
        return _cas(f"al menos {tmin['valor']}", "temas; " + linea, "ap", "Mínimo legal",
                    f"Mínimo que fija el {tmin['norma']} para funcionarios locales del grupo {tmin['grupo']}.")
    if fx:
        return _cas(fecha_larga(fx["valor"]), "primer examen", "of", "BOE", "Fecha anunciada en el BOE.")
    if pr:
        return _cas(f"hacia {mes_largo(pr['mes'])}", "primer examen", "ap", "Aprox.",
                    "Según el tiempo que pasó entre convocatoria y examen en convocatorias anteriores del mismo cuerpo.")
    return _cas("Ver bases", "temario en las bases", "sd", "Sin dato", "El anuncio no trae el temario. Consulta las bases.")


def casillas(f: dict, hoy: datetime.date) -> list[dict]:
    return [casilla_plazas(f), casilla_fin(f, hoy), casilla_grupo(f), casilla_salario(f), casilla_tasa(f), casilla_temario(f)]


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
    cs = casillas(f, hoy)
    idi = f.get("idioma") or {}
    return {
        # Casillas 1 y 3-6 ya redactadas (la 2, fin de inscripción, se cuenta en el navegador).
        "c": [[c["v"], c["l"], c["s"], c["st"]] for i, c in enumerate(cs) if i != 1],
        "tp": tipos_personal(f),
        "rg": "Mixto" if len(f.get("regimenes") or []) > 1 else (f.get("regimen") or ""),
        "id": ((idi.get("valor") or {}).get("lengua", "") + ":" + (idi.get("valor") or {}).get("tipo", "")) if idi else "",
        "fc": 1 if (f.get("fecha_limite") or {}).get("confianza") == "calculado" else 0,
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
       'Sellos: verde («BOE», «CIDO», «BOPB»...), el dato aparece literalmente en esa fuente; azul («Calculado», «Total»), '
       'se calcula a partir del boletín (fecha límite con los festivos nacionales, total que incluye la reserva); ámbar '
       '(«Aprox.», «Mínimo legal»), se estima con tablas oficiales (titulación mínima del grupo, salario de entrada 2026 de Hacienda '
       'sin complemento específico) o con convocatorias anteriores; gris («Sin dato»), el boletín no lo dice y la casilla explica dónde mirarlo. Comprueba '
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


def bloque_casillas(f: dict, hoy: datetime.date) -> str:
    """Las seis casillas en grande y, plegado, cómo se obtiene cada dato de esta ficha."""
    cs = casillas(f, hoy)
    fl = f.get("fecha_limite")
    celdas = []
    for i, (nombre, c) in enumerate(zip(CASILLAS, cs)):
        cl = f'<span class="cl" id="queda" data-f="{e(fl["valor"])}">{e(c["l"])}</span>' if i == 1 and fl else f'<span class="cl">{e(c["l"])}</span>'
        urge = " urge" if i == 1 and fl and 0 <= (datetime.date.fromisoformat(fl["valor"]) - hoy).days <= 6 else ""
        celdas.append(f'<div class="cs s-{c["s"]}{urge}"><span class="ck">{nombre}</span><span class="cv">{e(c["v"])}</span>{cl}'
                      f'<span class="c {c["s"]}">{e(c["st"])}</span></div>')
    como = "".join(f'<dt>{nombre} <span class="c {c["s"]}">{e(c["st"])}</span></dt><dd>{e(c["x"])}</dd>'
                   for nombre, c in zip(CASILLAS, cs) if c["x"])
    return (f'<div class="casillas">{"".join(celdas)}</div>'
            f'<details class="como"><summary>¿Cómo obtenemos estos datos?</summary><dl>{como}</dl></details>')


def botones(f: dict, enlace_boe: str, texto_enlace: str) -> str:
    """Dos botones fijos: inscribirse (formulario oficial si lo tenemos; si no, el anuncio) y ver las bases."""
    d = f.get("inscripcion")
    if d and str(d.get("valor", "")).startswith(("https://", "http://")):
        insc = f'<a class="main" href="{e(d["valor"])}" rel="noopener">Inscribirse →</a>'
    else:
        insc = f'<a class="main" href="{e(enlace_boe)}" rel="noopener">{e(texto_enlace)} →</a>'
    bases = f'<a href="{e(f["bases"])}" rel="noopener">Ver las bases →</a>' if f.get("bases") else ""
    return insc + bases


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
        (f'<span class="tag rg">{e("Laboral fijo" if r["rg"] == "Laboral" else r["rg"])}</span>' if r["rg"] else "") + \
        ('<span class="tag">Plazo cerrado</span>' if r["x"] else "") + etiqueta_idioma(f.get("idioma"))

    return cabecera(f"{titulo} · {f['organismo']} | OPORADAR", desc, "../") + f"""
<main><a class="back" href="../index.html">← Todas las convocatorias</a>
<section class="dhead {clase_ambito(f['ambito'])}"><div class="meta">{tags}</div><h2>{e(titulo)}</h2><div class="org">{e(f['organismo'])}</div>{aviso}
{bloque_casillas(f, hoy)}
<div class="acciones">{botones(f, enlace_boe, texto_enlace)}</div></section>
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
q.textContent=d<0?"plazo cerrado":d===0?"cierra hoy":d===1?"queda 1 día":"quedan "+d+" días";
q.parentNode.classList.toggle("urge",d>=0&&d<=6);})();</script>"""


GRUPOS = ["A1", "A2", "B", "C1", "C2", "AP"]
AMBITOS = ["Estatal", "Autonómico", "Local", "Justicia", "Universidades"]


def clase_ambito(a: str) -> str:
    """a-estatal, a-autonomico...: el color de cada administración."""
    return "a-" + re.sub(r"[^a-z]", "", html.unescape(a).lower().translate(str.maketrans("áéíóú", "aeiou")))


def pagina_lista(resumenes: list[dict], hoy: datetime.date) -> str:
    datos = json.dumps(resumenes, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return cabecera("OPORADAR · Oposiciones y empleo público abiertos hoy",
                    "Oposiciones y plazas de empleo público del BOE en fichas claras: plazas, fecha límite, grupo y "
                    "titulación, salario, tasa y temario, con la fuente de cada dato.", "") + f"""
<section class="hero"><div><h1>Oposiciones y empleo público abiertos hoy</h1>
<p>Cada ficha tiene las mismas seis casillas: plazas, fin de inscripción, grupo y titulación, salario, tasa y temario. Un sello dice de dónde sale cada dato.</p>
<form class="search" role="search" onsubmit="return false"><input id="q" type="search" placeholder="Busca un puesto, organismo, municipio o provincia" aria-label="Buscar" autocomplete="off">
<button type="submit">Buscar</button></form></div></section>
<div class="barra" id="barra"><div class="barra-in">
<div class="tabs" role="tablist" aria-label="Tipo de personal" id="tabs">
<button type="button" role="tab" data-t="todas">Todas <b></b></button><button type="button" role="tab" data-t="opo">Oposiciones <b></b></button><button type="button" role="tab" data-t="lab">Personal laboral <b></b></button></div>
<div class="fbar">
<div class="dd"><button type="button" class="ddb" aria-expanded="false" aria-controls="p-tit"><span class="t">Grupo y titulación</span><span class="val" id="v-tit"></span></button>
<div class="pop" id="p-tit" hidden><div class="ph"><b>¿Qué titulación tienes?</b><small>Se muestran también los grupos inferiores, porque puedes presentarte a ellos.</small></div><div id="f-tit"></div>
<div class="pf"><button type="button" class="ok">Ver resultados</button></div></div></div>
<div class="dd"><button type="button" class="ddb" aria-expanded="false" aria-controls="p-lug"><span class="t">Lugar</span><span class="val" id="v-lug"></span></button>
<div class="pop" id="p-lug" hidden><div class="ph"><b>¿Dónde?</b></div><select id="f-ccaa" aria-label="Comunidad autónoma"></select><select id="f-prov" aria-label="Provincia"></select>
<label class="opt"><input type="checkbox" id="f-est"> Incluir las estatales (plazas en toda España)<span class="k" id="k-est"></span></label>
<div class="pf"><button type="button" class="ok">Ver resultados</button></div></div></div>
<div class="dd"><button type="button" class="ddb" aria-expanded="false" aria-controls="p-plazo"><span class="t">Plazo de inscripción</span><span class="val" id="v-plazo"></span></button>
<div class="pop" id="p-plazo" hidden><div id="f-plazo"></div><div class="pf"><button type="button" class="ok">Ver resultados</button></div></div></div>
<div class="dd"><button type="button" class="ddb mas" aria-expanded="false" aria-controls="p-mas"><span class="t">Más filtros</span><span class="val" id="v-mas"></span></button>
<div class="pop der" id="p-mas" hidden>
<fieldset class="fg"><legend>Administración</legend><div id="f-amb"></div></fieldset>
<fieldset class="fg"><legend>Plazas</legend><div class="seg" id="f-plz"></div></fieldset>
<div class="fg"><span class="t">Salario y tasa</span><select id="f-sal" aria-label="Salario mínimo"></select><select id="f-tasa" aria-label="Tasa máxima"></select></div>
<fieldset class="fg"><legend>Idioma</legend><label class="opt"><input type="checkbox" id="f-idi"> Sin requisito de lengua cooficial<span class="k" id="k-idi"></span></label></fieldset>
<div class="pf"><button type="button" class="link" id="limpiar">Borrar filtros</button><button type="button" class="ok">Ver resultados</button></div></div></div>
</div></div></div>
<main>
<div class="bar"><span class="n" id="count" aria-live="polite"></span>
<select id="sort" aria-label="Ordenar"><option value="cierre">Cierran antes</option><option value="plazas">Más plazas</option><option value="recientes">Más recientes</option><option value="salario">Mejor pagadas</option><option value="tasa">Tasa más baja</option></select></div>
<div class="activos" id="activos"></div>
<p class="viejo" id="viejo" hidden></p>
<p class="sin" id="sin" hidden></p>
<div class="legend"><span><span class="c of">BOE</span> literal del boletín</span><span><span class="c ca">Calculado</span> o <span class="c ca">Total</span> a partir del boletín</span><span><span class="c ap">Aprox.</span> tablas oficiales o convocatorias anteriores</span><span><span class="c sd">Sin dato</span> el boletín no lo dice: la casilla explica dónde mirarlo</span></div>
<div class="grid" id="grid"></div>{PIE}</main>
<script>
const D={datos};
const GEN="{hoy.isoformat()}";
const AMB={json.dumps(AMBITOS, ensure_ascii=False)};
""" + JS_LISTA + "</script></body></html>"


# El buscador, las pestañas y los filtros de la lista. Sin dependencias; el estado va en la dirección
# (?q=...&tp=lab&tit=C1...) para poder compartir o guardar una búsqueda.
JS_LISTA = r"""
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"})[c]);
const fecha=s=>s?new Date(s+"T12:00").toLocaleDateString("es-ES",{day:"numeric",month:"short",year:"numeric"}):"";
const norm=s=>String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
const cls=a=>"a-"+norm(a).replace(/[^a-z]/g,"");
const COLOR={"Estatal":"#0b5cad","Autonómico":"#0e7c86","Local":"#2e8540","Justicia":"#6b3fb6","Universidades":"#b45f06"};
const HOY=new Date();HOY.setHours(12,0,0,0);
// Los días que quedan se cuentan con la fecha de quien mira la página, no con la del día en que se generó.
for(const x of D){x.txt=norm([x.n,x.o,x.p,x.r,x.a,x.t,(x.g||[]).join(" "),x.k].join(" "));
 if(x.f){x.d=Math.round((new Date(x.f+"T12:00")-HOY)/864e5);x.x=x.d<0;}}
const VIEJO=Math.round((HOY-new Date(GEN+"T12:00"))/864e5);
$("note").textContent="Datos del "+new Date(GEN+"T12:00").toLocaleDateString("es-ES",{day:"numeric",month:"long"})+" · cada dato con su fuente";
if(VIEJO>2){$("note").classList.add("mal");$("viejo").hidden=false;$("viejo").textContent="Aviso: esta página lleva "+VIEJO+" días sin actualizarse. Puede faltar alguna convocatoria reciente; los plazos sí están calculados con la fecha de hoy.";}

// Titulación que tiene el usuario → grupos a los que puede presentarse (el suyo y los inferiores).
const TIT=[["","Cualquier titulación",[]],["A1","Grado universitario o máster","A1 A2 B C1 C2 AP"],["B","Técnico superior de FP","B C1 C2 AP"],
 ["C1","Bachillerato o Técnico de FP (grado medio)","C1 C2 AP"],["C2","ESO o equivalente","C2 AP"],["AP","Sin titulación","AP"]].map(([v,t,g])=>[v,t,v?g.split(" "):[]]);
const PLAZO=[["abiertas","Abierto ahora"],["7","Cierra en 7 días"],["cerradas","Cerrado (en curso)"],["todas","Todas"]];
const PLZ=[["0","Cualquiera"],["5","5 o más"],["20","20 o más"],["100","100 o más"]];
const SAL=[["0","Cualquier salario"],["18000","Desde 18.000 €/año"],["22000","Desde 22.000 €/año"],["26000","Desde 26.000 €/año"],["32000","Desde 32.000 €/año"]];
const TASA=[["","Cualquier tasa"],["0","Sin tasa"],["15","Hasta 15 €"],["30","Hasta 30 €"],["50","Hasta 50 €"]];
const DEF={q:"",tp:"todas",tit:"",ccaa:"",prov:"",est:true,plazo:"abiertas",amb:[],plz:"0",sal:"0",tasa:"",idi:false,inc:false,sort:"cierre"};
let F=JSON.parse(JSON.stringify(DEF));
const plazas=x=>x.l??x.lt;
const nacional=x=>!x.r;

const PRUEBA={
 q:(x,v)=>{const w=norm(v).split(/\s+/).filter(Boolean);return w.every(p=>x.txt.includes(p));},
 tp:(x,v)=>v==="todas"||(x.tp||[]).includes(v),
 // Con F.inc también pasan las convocatorias cuyo boletín no da ese dato (no se sabe si cumplen).
 tit:(x,v)=>{if(!v)return true;const g=TIT.find(t=>t[0]===v)[2];return (x.g||[]).length?x.g.some(y=>g.includes(y)):F.inc;},
 ccaa:(x,v)=>!v||x.r===v||(F.est&&nacional(x)),
 prov:(x,v)=>!v||x.p===v||(F.est&&nacional(x)),
 est:()=>true,
 plazo:(x,v)=>v==="todas"||(v==="cerradas"?!!x.x:(!x.x&&(v!=="7"||(x.d!=null&&x.d<=7)))),
 amb:(x,v)=>!v.length||v.includes(x.a),
 plz:(x,v)=>v==="0"||(plazas(x)!=null?plazas(x)>=+v:F.inc),
 sal:(x,v)=>v==="0"||(x.su!=null?x.su>=+v:F.inc),
 tasa:(x,v)=>v===""||(x.ta!=null?x.ta<=+v:(x.tn===1||F.inc)),
 idi:(x,v)=>!v||!/:requisito$/.test(x.id||""),
};
const pasa=(x,salvo)=>Object.keys(PRUEBA).every(k=>k===salvo||PRUEBA[k](x,F[k]));
const cuenta=(k,v)=>{const g=F[k];F[k]=v;const n=D.filter(x=>pasa(x)).length;F[k]=g;return n;};

// Controles.
const radios=(id,k,ops)=>{$(id).innerHTML=ops.map(([v,t])=>`<label class="opt"><input type="radio" name="${k}" value="${v}"><span>${t}</span><span class="k"></span></label>`).join("");
 $(id).addEventListener("change",ev=>{F[k]=ev.target.value;cambia();});};
radios("f-tit","tit",TIT);radios("f-plazo","plazo",PLAZO);
$("f-plz").innerHTML=PLZ.map(([v,t])=>`<label><input type="radio" name="plz" value="${v}"><span>${t}</span></label>`).join("");
$("f-plz").addEventListener("change",ev=>{F.plz=ev.target.value;cambia();});
const ambs=AMB.filter(a=>D.some(x=>x.a===a));
$("f-amb").innerHTML=ambs.map(a=>`<label class="opt"><input type="checkbox" value="${esc(a)}"><span class="dot" style="background:${COLOR[a]||"#888"}"></span>${esc(a)}<span class="k"></span></label>`).join("");
$("f-amb").addEventListener("change",()=>{F.amb=[...$("f-amb").querySelectorAll("input:checked")].map(i=>i.value);cambia();});
const sel=(id,k,ops)=>{$(id).innerHTML=ops.map(([v,t])=>`<option value="${v}">${t}</option>`).join("");$(id).addEventListener("change",()=>{F[k]=$(id).value;if(k==="ccaa")F.prov="";cambia();});};
sel("f-sal","sal",SAL);sel("f-tasa","tasa",TASA);
const CCAA=[...new Set(D.map(x=>x.r).filter(Boolean))].sort((a,b)=>a.localeCompare(b,"es"));
sel("f-ccaa","ccaa",[["","Toda España"],...CCAA.map(c=>[esc(c),esc(c)])]);
$("f-prov").addEventListener("change",()=>{F.prov=$("f-prov").value;cambia();});
$("f-est").addEventListener("change",()=>{F.est=$("f-est").checked;cambia();});
$("f-idi").addEventListener("change",()=>{F.idi=$("f-idi").checked;cambia();});
$("sort").addEventListener("change",()=>{F.sort=$("sort").value;cambia();});
$("tabs").addEventListener("click",ev=>{const b=ev.target.closest("button");if(b){F.tp=b.dataset.t;cambia();}});
let tq;$("q").addEventListener("input",()=>{clearTimeout(tq);tq=setTimeout(()=>{F.q=$("q").value;cambia();},120);});
const limpiar=()=>{const s=F.sort,t=F.tp;F=JSON.parse(JSON.stringify(DEF));F.sort=s;F.tp=t;cambia();};
$("limpiar").onclick=limpiar;

// Desplegables de la barra: uno abierto a la vez; en el móvil se abren como hoja desde abajo.
const dds=[...document.querySelectorAll(".ddb")];
function cierra(salvo){for(const b of dds)if(b!==salvo){b.setAttribute("aria-expanded","false");$(b.getAttribute("aria-controls")).hidden=true;}
 document.body.classList.toggle("hoja",!!salvo&&matchMedia("(max-width:700px)").matches);}
for(const b of dds)b.addEventListener("click",()=>{const p=$(b.getAttribute("aria-controls")),abre=p.hidden;cierra(abre?b:null);
 p.hidden=!abre;b.setAttribute("aria-expanded",abre);});
document.addEventListener("click",ev=>{if(ev.target.closest(".ok")||!ev.target.closest(".dd"))cierra(null);});
document.addEventListener("keydown",ev=>{if(ev.key==="Escape")cierra(null);});

// Dirección <-> estado.
const LISTAS=["amb"],BOOL=["est","idi","inc"];
function leeURL(){const u=new URLSearchParams(location.search);for(const k in DEF){if(!u.has(k))continue;const v=u.get(k);
 F[k]=LISTAS.includes(k)?v.split(",").filter(Boolean):BOOL.includes(k)?v==="1":v;}}
function escribeURL(){const u=new URLSearchParams();for(const k in DEF){const v=F[k],d=DEF[k];
 if(JSON.stringify(v)===JSON.stringify(d))continue;u.set(k,LISTAS.includes(k)?v.join(","):BOOL.includes(k)?(v?"1":"0"):v);}
 const s=u.toString();history.replaceState(null,"",s?"?"+s:location.pathname);}

const lab=(ops,v)=>(ops.find(o=>o[0]===v)||[])[1];
function etiquetas(){const t=[];
 if(F.q)t.push(["q","«"+F.q+"»"]);
 if(F.tit)t.push(["tit",lab(TIT,F.tit)]);
 if(F.prov)t.push(["prov",F.prov]);else if(F.ccaa)t.push(["ccaa",F.ccaa]);
 if((F.ccaa||F.prov)&&!F.est)t.push(["est","Sin estatales"]);
 if(F.plazo!==DEF.plazo)t.push(["plazo",lab(PLAZO,F.plazo)]);
 for(const a of F.amb)t.push(["amb:"+a,a]);
 if(F.plz!=="0")t.push(["plz","Plazas: "+lab(PLZ,F.plz)]);
 if(F.sal!=="0")t.push(["sal",lab(SAL,F.sal)]);if(F.tasa!=="")t.push(["tasa",lab(TASA,F.tasa)]);
 if(F.idi)t.push(["idi","Sin requisito de idioma"]);return t;}
$("activos").addEventListener("click",ev=>{const b=ev.target.closest("button");if(!b)return;const k=b.dataset.k;
 if(k==="*")return limpiar();const [c,v]=k.split(":");
 F[c]=v!=null?F[c].filter(x=>x!==v):JSON.parse(JSON.stringify(DEF[c]));if(c==="ccaa"||c==="prov"){F.prov="";if(c==="ccaa")F.ccaa="";}cambia();});

function pintaControles(){
 $("q").value!==F.q&&($("q").value=F.q);
 for(const b of $("tabs").querySelectorAll("button")){const on=b.dataset.t===F.tp;b.setAttribute("aria-selected",on);b.querySelector("b").textContent=cuenta("tp",b.dataset.t).toLocaleString("es-ES");}
 for(const [k,ops] of [["tit",TIT],["plazo",PLAZO]])for(const i of document.getElementsByName(k)){i.checked=i.value===F[k];
  const n=cuenta(k,i.value);i.parentNode.querySelector(".k").textContent=n;i.parentNode.classList.toggle("cero",!n&&!i.checked);}
 for(const i of document.getElementsByName("plz"))i.checked=i.value===F.plz;
 for(const i of $("f-amb").querySelectorAll("input")){i.checked=F.amb.includes(i.value);
  const n=cuenta("amb",[i.value]);i.parentNode.querySelector(".k").textContent=n;i.parentNode.classList.toggle("cero",!n&&!i.checked);}
 const g={ccaa:F.ccaa,prov:F.prov,est:F.est};F.est=false;F.prov="";
 for(const o of $("f-ccaa").options)if(o.value){F.ccaa=o.value;o.textContent=o.value+" ("+D.filter(x=>pasa(x)).length+")";}
 F.ccaa=g.ccaa;$("f-ccaa").value=F.ccaa;
 const P=[...new Set(D.filter(x=>!F.ccaa||x.r===F.ccaa).map(x=>x.p).filter(Boolean))].sort((a,b)=>a.localeCompare(b,"es"));
 $("f-prov").innerHTML=`<option value="">Todas las provincias</option>`+P.map(p=>{F.prov=p;return `<option value="${esc(p)}">${esc(p)} (${D.filter(x=>pasa(x)).length})</option>`;}).join("");
 Object.assign(F,g);$("f-prov").value=F.prov;$("f-prov").disabled=!P.length;
 $("f-est").checked=F.est;$("k-est").textContent=D.filter(x=>nacional(x)&&pasa(x,"ccaa")).length;
 $("f-sal").value=F.sal;$("f-tasa").value=F.tasa;$("f-idi").checked=F.idi;$("k-idi").textContent=cuenta("idi",true);$("sort").value=F.sort;
 $("v-tit").textContent=F.tit?TIT.find(t=>t[0]===F.tit)[2].join(" · "):"Todos";
 $("v-lug").textContent=F.prov||F.ccaa||"Toda España";
 $("v-plazo").textContent=lab(PLAZO,F.plazo);
 const nm=F.amb.length+(F.plz!=="0")+(F.sal!=="0")+(F.tasa!=="")+F.idi;$("v-mas").textContent=nm?nm+" activos":"";
 for(const b of dds){const id=b.getAttribute("aria-controls");b.classList.toggle("on",
  id==="p-tit"?!!F.tit:id==="p-lug"?!!(F.ccaa||F.prov):id==="p-plazo"?F.plazo!==DEF.plazo:!!nm);}
 const et=etiquetas();
 $("activos").innerHTML=et.map(([k,t])=>`<button type="button" data-k="${esc(k)}" aria-label="Quitar filtro ${esc(t)}">${esc(t)}</button>`).join("")+(et.length>1?'<button type="button" class="todo" data-k="*">Borrar todo</button>':"");
}

// Filtros que dejan fuera las convocatorias sin ese dato: se dice cuántas son y se pueden incluir.
const CON_DATO=[["tit",x=>(x.g||[]).length,"el grupo"],["plz",x=>plazas(x)!=null,"las plazas"],["sal",x=>x.su!=null,"el salario"],["tasa",x=>x.ta!=null||x.tn===1,"la tasa"]];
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

// Casilla 2, fin de inscripción: se cuenta con la fecha de hoy.
function fin(x){
 if(x.f){const d=x.d,l=d<0?"plazo cerrado":d===0?"cierra hoy":d===1?"queda 1 día":"quedan "+d+" días";
  return [fecha(x.f),l,x.fc?"ca":"of",x.fc?"Calculado":"BOE",d>=0&&d<=6?" urge":""];}
 if(x.x)return ["Cerrado","sin fecha publicada","sd","Sin dato",""];
 if(x.pz)return [x.pz.split(" desde")[0],"desde que se publique en el otro boletín","sd","Sin fecha",""];
 return ["Ver bases","fecha en las bases","sd","Sin dato",""];}
const NOMBRES=["Plazas","Fin de inscripción","Grupo y titulación","Salario","Tasa","Temario y examen"];
function casilla(i,[v,l,s,st,extra]){return `<div class="cs s-${s}${extra||""}"><span class="ck">${NOMBRES[i]}</span><span class="cv">${esc(v)}</span><span class="cl">${esc(l)}</span><span class="c ${s}">${esc(st)}</span></div>`;}
const IDI={"requisito":"requisito","mérito":"mérito"};
function tarjeta(x){const c=[x.c[0],fin(x),...x.c.slice(1)];
 const [len,tipo]=(x.id||":").split(":");
 return `<a class="card ${cls(x.a)}${x.x?' closed':''}" href="o/${x.s}.html"><div><div class="meta"><span class="tag amb">${esc(x.a)}</span>${x.rg?`<span class="tag rg">${esc(x.rg==="Laboral"?"Laboral fijo":x.rg)}</span>`:''}${x.p?`<span class="tag">${esc(x.p)}</span>`:''}${IDI[tipo]?`<span class="tag idi">${esc(len)}: ${IDI[tipo]}</span>`:''}</div>
 <h3>${esc(x.n)}</h3><div class="org">${esc(x.o)}</div></div>
 <div class="cas">${c.map((z,i)=>casilla(i,z)).join("")}</div></a>`;}
const ORDEN={plazas:(a,b)=>(plazas(b)??-1)-(plazas(a)??-1),recientes:(a,b)=>b.pu.localeCompare(a.pu),
 salario:(a,b)=>(b.su??-1)-(a.su??-1),tasa:(a,b)=>(a.ta??9e9)-(b.ta??9e9),
 cierre:(a,b)=>(a.x-b.x)||((a.d??999)-(b.d??999))};
let max=60;
function pinta(){const L=D.filter(x=>pasa(x)).sort(ORDEN[F.sort]||ORDEN.cierre);
 const t=L.length.toLocaleString("es-ES")+(L.length===1?" convocatoria":" convocatorias");
 $("count").textContent=t;for(const b of document.querySelectorAll(".ok"))b.textContent="Ver "+t;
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
