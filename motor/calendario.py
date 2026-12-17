"""Cálculo de plazos administrativos (Ley 39/2015, art. 30).

- Días hábiles: se excluyen sábados, domingos y festivos.
- Días naturales: cuentan todos.
- Si el último día es inhábil, el plazo termina el primer día hábil siguiente.

Solo se conocen aquí los festivos nacionales. Los autonómicos y locales pueden alargar el plazo,
por eso una fecha calculada se marca como «calculado» y nunca como «verificado».
"""
from __future__ import annotations

import datetime

FESTIVOS_FIJOS = {"01-01", "01-06", "05-01", "08-15", "10-12", "11-01", "12-06", "12-08", "12-25"}


def domingo_de_pascua(anio: int) -> datetime.date:
    a = anio % 19
    b, c = divmod(anio, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    mes, dia = divmod(h + l_ - 7 * m + 114, 31)
    return datetime.date(anio, mes, dia + 1)


def es_festivo(dia: datetime.date, extra: frozenset = frozenset()) -> bool:
    if dia.strftime("%m-%d") in FESTIVOS_FIJOS or dia in extra:
        return True
    return dia == domingo_de_pascua(dia.year) - datetime.timedelta(days=2)  # Viernes Santo


def es_habil(dia: datetime.date, extra: frozenset = frozenset()) -> bool:
    return dia.weekday() < 5 and not es_festivo(dia, extra)


def fin_de_plazo(publicacion: datetime.date, dias: int, tipo: str,
                 extra: frozenset = frozenset()) -> datetime.date:
    """Último día para presentar la solicitud, contando desde el día siguiente a la publicación."""
    if tipo not in ("hábiles", "naturales"):
        raise ValueError(f"tipo de plazo desconocido: {tipo}")
    dia = publicacion
    if tipo == "naturales":
        dia += datetime.timedelta(days=dias)
    else:
        cuenta = 0
        while cuenta < dias:
            dia += datetime.timedelta(days=1)
            if es_habil(dia, extra):
                cuenta += 1
    while not es_habil(dia, extra):
        dia += datetime.timedelta(days=1)
    return dia


def fin_de_plazo_meses(publicacion: datetime.date, meses: int,
                       extra: frozenset = frozenset()) -> datetime.date:
    """Plazo en meses (Ley 39/2015, art. 30.4): termina el mismo día del mes de vencimiento que el de
    la publicación, o el último día de ese mes si no existe; si es inhábil, el siguiente hábil."""
    total = publicacion.month - 1 + meses
    anio, mes = publicacion.year + total // 12, total % 12 + 1
    siguiente = datetime.date(anio + (mes == 12), mes % 12 + 1, 1)
    dia = min(publicacion.day, (siguiente - datetime.timedelta(days=1)).day)
    fin = datetime.date(anio, mes, dia)
    while not es_habil(fin, extra):
        fin += datetime.timedelta(days=1)
    return fin
