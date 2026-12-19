"""Validador de citas: ningún dato llega a la ficha sin una frase del boletín que lo pruebe.

Un extractor (regla fija o modelo de IA) devuelve para cada campo un valor y la cita literal
de la que lo saca. El validador comprueba dos cosas:

1. Que la cita existe tal cual en el documento original (tras normalizar espacios y comillas).
2. Que el valor se puede leer en la cita (el número de plazas o el importe aparecen en ella).

Si falla cualquiera de las dos, el dato se descarta y la ficha muestra «Consultar bases».
"""
from __future__ import annotations

import datetime
import re
from dataclasses import dataclass, field

from .textos import PALABRAS_NUMERO, euros_desde_texto, normalizar, numero_desde_texto, sin_tildes

CONFIANZAS = ("verificado", "calculado", "orientativo", "sin_dato")


@dataclass
class Campo:
    nombre: str
    valor: object
    confianza: str
    cita: str = ""
    extractor: str = ""
    notas: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.confianza not in CONFIANZAS:
            raise ValueError(f"confianza desconocida: {self.confianza}")

    @classmethod
    def vacio(cls, nombre: str, motivo: str, extractor: str = "") -> "Campo":
        return cls(nombre, None, "sin_dato", "", extractor, [motivo])


def cita_en_texto(cita: str, texto: str) -> bool:
    """La cita aparece literalmente en el texto (sin distinguir espacios, comillas ni mayúsculas)."""
    c = normalizar(cita).strip(' ."…')
    return bool(c) and c in normalizar(texto)


_NUM_RX = re.compile(rf"\b(\d{{1,3}}(?:\.\d{{3}})+|\d+|(?:(?:{PALABRAS_NUMERO}|mil)(?:\s+(?:y\s+)?)?)+)\b", re.I)


def numeros_en(texto: str) -> set[int]:
    """Todos los números que aparecen en un texto, en cifra o en letra."""
    out = set()
    for m in _NUM_RX.finditer(sin_tildes(texto)):
        n = numero_desde_texto(m.group(1).strip())
        if n is not None:
            out.add(n)
    return out


def valor_en_cita(nombre: str, valor: object, cita: str) -> bool:
    """El valor se puede leer en la cita. Para campos de texto libre basta con que la cita exista."""
    if valor is None:
        return True
    if nombre in ("plazas_libre", "plazas_discapacidad"):
        return int(valor) in numeros_en(cita)
    if nombre == "tasa":
        return euros_desde_texto(cita) == round(float(valor), 2)
    if nombre == "plazo":
        if not isinstance(valor, dict):
            return False
        n = valor.get("dias", valor.get("meses"))
        return n is not None and n in numeros_en(cita)
    if nombre == "sueldo":
        return euros_desde_texto(cita) is not None
    if nombre in ("titulacion", "grupo"):
        return bool(normalizar(str(valor)))
    if nombre == "fecha_limite":
        return True  # una fecha explícita se comprueba en fechas_en_cita; una calculada no es literal
    if nombre == "inscripcion":
        return str(valor).split("://", 1)[-1].rstrip("/").lower() in cita.lower()
    if nombre == "fecha_examen":
        d = datetime.date.fromisoformat(str(valor))
        return any(int(m.group(1)) == d.day and m.group(2).lower() == MESES[d.month - 1]
                   and (not m.group(3) or int(m.group(3)) == d.year) for m in _FECHA_RX.finditer(cita))
    if nombre == "examen":
        return isinstance(valor, list) and bool(valor) and normalizar(valor[0]) in normalizar(cita)
    return False


def validar(campo: Campo, texto_documento: str) -> Campo:
    """Devuelve el campo tal cual si supera la validación, o un campo vacío que explica por qué no."""
    if campo.confianza != "verificado":
        return campo
    if not campo.cita:
        return Campo.vacio(campo.nombre, "verificado sin cita", campo.extractor)
    if not cita_en_texto(campo.cita, texto_documento):
        return Campo.vacio(campo.nombre, "la cita no aparece en el documento", campo.extractor)
    if not valor_en_cita(campo.nombre, campo.valor, campo.cita):
        return Campo.vacio(campo.nombre, "el valor no se lee en la cita", campo.extractor)
    if campo.nombre == "examen" and not all(cita_en_texto(f, texto_documento) for f in campo.valor):
        return Campo.vacio(campo.nombre, "alguna frase del examen no aparece en el documento", campo.extractor)
    if campo.nombre == "fecha_limite" and isinstance(campo.valor, str):
        if campo.valor not in fechas_en_cita(campo.cita):
            return Campo.vacio(campo.nombre, "la fecha no se lee en la cita", campo.extractor)
    return campo


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
_FECHA_RX = re.compile(r"(\d{1,2})\s+de\s+(" + "|".join(MESES) + r")(?:\s+de\s+(\d{4}))?", re.I)


def fechas_en_cita(cita: str) -> set[str]:
    """Fechas «2 de diciembre de 2026» de la cita, en ISO. Una fecha sin año toma el de la siguiente."""
    encontradas = list(_FECHA_RX.finditer(cita))
    out, anio = set(), None
    for m in reversed(encontradas):
        anio = int(m.group(3)) if m.group(3) else anio
        if anio:
            mes = MESES.index(m.group(2).lower()) + 1
            out.add(datetime.date(anio, mes, int(m.group(1))).isoformat())
    return out
