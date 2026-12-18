"""Madrid: Boletín Oficial de la Comunidad de Madrid (BOCM). Sumario del día y anuncios en XML."""
from __future__ import annotations

import datetime
import html
import re
from typing import Callable

NOMBRE = "BOCM"
VERSION = "bocm@1"
CCAA = "Comunidad de Madrid"
BOLETIN_RX = r"Bolet[ií]n\s+Oficial\s+de\s+la\s+Comunidad\s+de\s+Madrid"
BASE = "https://www.bocm.es"
DISPOSICION_RX = re.compile(
    r'<organismo nombre="(?P<organismo>[^"]*)">|<identificador>(?P<id>BOCM-\d{8}-\d+)</identificador>'
    r'.*?<titulo>(?P<titulo>[^<]*)</titulo>.*?<url_html>(?P<html>[^<]+)</url_html>\s*<url_xml>(?P<xml>[^<]+)</url_xml>',
    re.S)


def url_sumario(fecha: datetime.date, numero: int) -> str:
    return f"{BASE}/boletin/CM_Boletin_BOCM/{fecha:%Y/%m/%d}/BOCM-{fecha:%Y%m%d}{numero}.xml"


def sumario(fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> str:
    """XML del sumario de ese día. El número que cita el BOE a veces está mal: si falla, se busca
    el del día en el calendario de la portada del BOCM."""
    if numero:
        try:
            x = get(url_sumario(fecha, numero)).decode("utf-8", "replace")
            if f"BOCM-{fecha:%Y%m%d}-" in x:
                return x
        except Exception:  # noqa: BLE001
            pass
    portada = get(BASE + "/").decode("utf-8", "replace")
    m = re.search(rf'"{fecha.day}_{fecha.month}_{fecha.year}":\{{"nid":"(\d+)"', portada)
    if not m:
        return ""
    dia = get(f"{BASE}/node/{m.group(1)}").decode("utf-8", "replace")
    m = re.search(rf"/boletin/CM_Boletin_BOCM/[\d/]+/BOCM-{fecha:%Y%m%d}\d+\.xml", dia)
    return get(BASE + m.group(0)).decode("utf-8", "replace") if m else ""


def disposiciones(xml: str) -> list[dict]:
    out, organismo = [], ""
    for m in DISPOSICION_RX.finditer(xml):
        if m.group("organismo") is not None:
            organismo = html.unescape(m.group("organismo"))
        else:
            out.append({"organismo": organismo, "id": m.group("id"), "titulo": html.unescape(m.group("titulo")).strip(),
                        "url": m.group("html"), "xml": m.group("xml")})
    return out


def anuncios(fecha: datetime.date, numero: int | None, get: Callable[[str], bytes]) -> list[dict]:
    return disposiciones(sumario(fecha, numero, get))


def texto(d: dict, get: Callable[[str], bytes]) -> str:
    m = re.search(r"<texto>(.*?)</texto>", get(d["xml"]).decode("utf-8", "replace"), re.S)
    return html.unescape(m.group(1)).strip() if m else ""
