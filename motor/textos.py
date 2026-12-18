"""Utilidades de texto: normalización para comparar citas y lectura de números escritos en letra."""
from __future__ import annotations

import re
import unicodedata

_COMILLAS = str.maketrans({
    "«": '"', "»": '"', "“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "´": "'",
    "–": "-", "—": "-", "‐": "-", "‑": "-", "\u00a0": " ", "\u202f": " ",
})


def normalizar(texto: str) -> str:
    """Forma canónica para comparar una cita con el documento: misma secuencia de palabras,
    sin importar saltos de línea, guiones de corte, tipo de comillas o mayúsculas."""
    t = unicodedata.normalize("NFC", texto or "")
    t = t.replace("\u00ad", "")              # guion blando
    t = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", t)  # palabra cortada a final de línea
    t = t.translate(_COMILLAS)
    t = re.sub(r"\s+", " ", t).strip()
    return t.casefold()


def sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


_UNIDADES = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
    "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13,
    "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17, "dieciocho": 18,
    "diecinueve": 19, "veinte": 20, "veintiun": 21, "veintiuna": 21, "veintiuno": 21,
    "veintidos": 22, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25,
    "veintiseis": 26, "veintisiete": 27, "veintiocho": 28, "veintinueve": 29,
    "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70,
    "ochenta": 80, "noventa": 90, "cien": 100, "ciento": 100, "doscientos": 200,
    "doscientas": 200, "trescientos": 300, "trescientas": 300, "cuatrocientos": 400,
    "cuatrocientas": 400, "quinientos": 500, "quinientas": 500, "seiscientos": 600,
    "seiscientas": 600, "setecientos": 700, "setecientas": 700, "ochocientos": 800,
    "ochocientas": 800, "novecientos": 900, "novecientas": 900,
}
PALABRAS_NUMERO = "|".join(sorted(_UNIDADES, key=len, reverse=True))


def numero_desde_texto(texto: str) -> int | None:
    """«93», «1.140», «Noventa y tres», «una», «mil doscientas» → entero. None si no es un número."""
    t = sin_tildes(texto or "").casefold().strip()
    if not t:
        return None
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+|\d+", t):
        return int(t.replace(".", ""))
    total, actual = 0, 0
    for palabra in t.split():
        if palabra == "y":
            continue
        if palabra == "mil":
            total += (actual or 1) * 1000
            actual = 0
            continue
        if palabra not in _UNIDADES:
            return None
        actual += _UNIDADES[palabra]
    total += actual
    return total or None


def euros_desde_texto(texto: str) -> float | None:
    """«15,57 euros», «32,00 €», «1.200 euros», «41.35€» → importe. None si no hay importe en euros."""
    punto = re.search(r"(?<![\d.,])(\d{1,3})\.(\d{2})\s*(?:euros?|€)", texto or "", re.I)
    if punto:  # punto decimal (frecuente en bases catalanas): «41.35€»
        return round(int(punto.group(1)) + int(punto.group(2)) / 100, 2)
    m = re.search(r"(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d{1,2}))?\.?\s*(?:euros?|€)", texto or "", re.I)
    if not m:
        return None
    entero = int(m.group(1).replace(".", ""))
    dec = m.group(2) or "0"
    return round(entero + int(dec.ljust(2, "0")) / 100, 2)
