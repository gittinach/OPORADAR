"""Número de temas y resumen de los ejercicios en unas bases de texto libre (boletines provinciales y
autonómicos, normalmente un PDF convertido a texto).

- Temas: se cuentan en el temario («Tema 1.», «Tema 2.»... o una lista numerada tras «TEMARIO» o
  «PROGRAMA»). La numeración puede empezar de nuevo en cada parte (general y específica); si no es
  correlativa, no se da número. Es un dato calculado: el número no aparece escrito como tal.
- Examen: la primera frase de cada ejercicio («Primer ejercicio: ...», «Segundo ejercicio...»),
  literal y comprobada en el texto.
"""
from __future__ import annotations

import re

from ..citas import Campo, validar

VERSION = "regla:temario@1"

MAX_TEMAS = 250
MAX_BLOQUES = 8

INICIO_TEMARIO_RX = re.compile(r"(?im)^\s*(?:anexo\s+[ivxl\d]+\s*[.:\-–—]?\s*)?(?:temario|programa|temari|programa\s+de\s+materias|"
                               r"relaci[oó]n\s+de\s+temas|materias?\s+(?:comunes|espec[ií]ficas))\b")
TEMA_RX = re.compile(r"(?im)^\s*(?:tema|tema\s+n[º°o]\.?)\s+(\d{1,3})\b")
NUMERADO_RX = re.compile(r"(?m)^\s*(\d{1,3})\s*[.\-–—)]\s+(?=[A-ZÁÉÍÓÚÑÀÈÒÇ¿«\"“])")
BAREMO_RX = re.compile(r"\bpuntos?\b|\bexperiencia\b|\bm[eé]ritos?\b|\bpor\s+(?:cada\s+)?(?:mes|a[nñ]o|d[ií]a)\b", re.I)
FIN_TEMARIO_RX = re.compile(r"(?im)^\s*anexo\s+[ivxl\d]+\b(?!.*(?:temario|programa|temari))")


def _bloques(numeros: list[int]) -> list[int] | None:
    """Tamaño de cada bloque de una numeración que empieza en 1 y avanza de uno en uno (puede volver
    a empezar en 1). None si se salta números o retrocede."""
    if not numeros or numeros[0] != 1:
        return None
    bloques, anterior = [], 0
    for n in numeros:
        if n == anterior + 1:
            anterior = n
        elif n == 1 and anterior >= 2:
            bloques.append(anterior)
            anterior = 1
        else:
            return None
    bloques.append(anterior)
    return bloques


def _tramo_temario(texto: str) -> str:
    m = INICIO_TEMARIO_RX.search(texto)
    if not m:
        return ""
    resto = texto[m.end():]
    fin = FIN_TEMARIO_RX.search(resto)
    return resto[:fin.start()] if fin else resto


def temas(texto: str, version: str = VERSION) -> Campo:
    tramo = _tramo_temario(texto)
    if not tramo:
        return Campo.vacio("temas", "las bases no traen temario", version)
    numeros = [int(m.group(1)) for m in TEMA_RX.finditer(tramo)]
    if len(numeros) < 3:
        items = list(NUMERADO_RX.finditer(tramo))
        lineas = [tramo[m.start():tramo.find("\n", m.end())] for m in items]
        # Una lista numerada de méritos o de requisitos no es un temario.
        if sum(bool(BAREMO_RX.search(l)) for l in lineas) > len(lineas) * 0.2:
            return Campo.vacio("temas", "no se distinguen los temas", version)
        numeros = [int(m.group(1)) for m in items]
    if len(numeros) < 3:
        return Campo.vacio("temas", "no se distinguen los temas", version)
    bloques = _bloques(numeros)
    if not bloques or len(bloques) > MAX_BLOQUES or sum(bloques) > MAX_TEMAS:
        return Campo.vacio("temas", "numeración de temas irregular", version)
    return Campo("temas", {"temas": sum(bloques), "bloques": len(bloques)}, "calculado", "", version,
                 [f"contados en el temario de las bases ({' + '.join(map(str, bloques))})" if len(bloques) > 1
                  else "contados en el temario de las bases"])


ORDINALES = (
    ("único", r"ejercicio\s+[uú]nico|[uú]nico\s+ejercicio|exercici\s+[uú]nic|exercicio\s+[uú]nico"),
    ("1", r"primer(?:o|a)?\s+(?:ejercicio|exercici|exercicio|prueba|prova|proba)"),
    ("2", r"segund[oa]\s+(?:ejercicio|exercicio|prueba|proba)|segon\s+exercici|segona\s+prova"),
    ("3", r"tercer(?:o|a)?\s+(?:ejercicio|exercici|exercicio|prueba|prova|proba)"),
    ("4", r"cuart[oa]\s+(?:ejercicio|prueba)|quart\s+exercici|cuarto\s+exercicio"),
    ("5", r"quint[oa]\s+(?:ejercicio|exercici|prueba)"),
)
# Dentro de la frase tiene que decir en qué consiste: no vale «El primer ejercicio será eliminatorio».
CONSISTE_RX = re.compile(r"consist|cuestionario|test|pregunta|preguntas|supuesto|caso|pr[aá]ctic|te[oó]ric|tema|"
                         r"desarroll|redact|escrito|oral|f[ií]sic|prueba|q[üu]estionari|qüestions|exposici|"
                         r"entrevista|psicot[eé]cnic|minutos|horas|idioma|inform[aá]tic|conducci", re.I)
FRASE_FIN_RX = re.compile(r"(?<=[a-záéíóúñ)\d»])\.(?=\s+[A-ZÁÉÍÓÚÑ¿«(]|\s*$|\s*\n\s*\n)")


def _frase_desde(texto: str, inicio: int, maximo: int = 450) -> str:
    """Desde el inicio hasta el final de la primera frase que dice en qué consiste el ejercicio (el
    encabezado «SEGUNDO EJERCICIO: SUPUESTO PRÁCTICO.» suele ir antes)."""
    trozo = texto[inicio:inicio + maximo + 200]
    for m in FRASE_FIN_RX.finditer(trozo):
        if m.end() > maximo:
            break
        if CONSISTE_RX.search(trozo[:m.end()]) and m.end() >= 30:
            return re.sub(r"\s+", " ", trozo[:m.end()]).strip()
    # Frase muy larga: se corta en la última coma antes del límite (el texto sigue siendo literal).
    corte = max(trozo.rfind(",", 0, maximo), trozo.rfind(";", 0, maximo))
    if corte >= 80 and CONSISTE_RX.search(trozo[:corte]):
        return re.sub(r"\s+", " ", trozo[:corte]).strip() + "…"
    return ""


# Encabezado de la descripción: el ordinal al principio de línea seguido de «:», «.», «-» o «(», o
# «El primer ejercicio consistirá / será / tendrá...».
def _rx_ordinal(rx: str) -> re.Pattern:
    return re.compile(rf"(?im)(?:^[ \t]*(?:[a-z\d]\)\s*|[-–•]\s*|\d+(?:\.\d+)*\.?\s*[-–.]?\s*)?(?:{rx})\b\s*(?:\([^)\n]{{0,60}}\)\s*)?(?:[:.\-–(]|[ \t]*$|tipo\s+test)"
                      rf"|\b(?:el|la|l'|o|a)\s+(?:{rx})\b[^.\n]{{0,40}}?\b(?:consistir|ser[aá]\s+(?:de|un|una|tipo)|"
                      rf"tendr[aá]\s+car[aá]cter|constar[aá]|versar[aá]|consistent))")


# Cabeceras y pies de página que el PDF mete en medio de una frase: la frase se corta antes.
RUIDO_RX = re.compile(r"p[aá]gina\s+\d+\s+de\s+\d+|documento\s+consta|N[ºo°]\s*\d+\s*-\s*\w+\s+\d+\s+de|"
                      r"verificaci[oó]n\s*:|https?://|\bCSV\b|c[oó]digo\s+seguro|documento\s+firmado|firmado\s+electr[oó]nicamente|"
                      r"espublico|\bIlmo\b|\bIltmo\b|\bSr\.\s+Alcalde|\bBOP\b|bolet[ií]n\s+oficial\s+de\s+la\s+provincia", re.I)


def _sin_ruido(frase: str) -> str:
    m = RUIDO_RX.search(frase)
    if not m:
        return frase
    corte = frase[:m.start()].rstrip(" -–:;,")
    return corte if len(corte) >= 40 and CONSISTE_RX.search(corte) else ""


NO_ES_DESCRIPCION_RX = re.compile(r"tendr[aá]\s+un\s+valor|valor\s+del\s+\(?\d|ponderaci|se\s+corregir|puntuaci[oó]n\s+m[ií]nima|puntuaci[oó]n\s+final|nota\s+final|transcurrir|plazo\s+m[ií]nimo|tabl[oó]n|empate|desempate|dispondr[aá]n|"
                                  r"calificaci[oó]n\s+final|se\s+anunciar|se\s+publicar|lugar,?\s+d[ií]a|"
                                  r"orden\s+de\s+actuaci", re.I)


def examen(texto: str, version: str = VERSION) -> Campo:
    """Una frase por ejercicio, en orden, con lo que consiste cada uno: la primera descripción de cada
    ejercicio en las bases."""
    cuerpo = texto
    elegidas: list[tuple[str, str]] = []
    for orden, rx in ORDINALES:
        for m in _rx_ordinal(rx).finditer(cuerpo):
            frase = _sin_ruido(_frase_desde(cuerpo, m.start() + (len(m.group(0)) - len(m.group(0).lstrip()))))
            if frase and not NO_ES_DESCRIPCION_RX.search(frase):
                elegidas.append((orden, frase[0].upper() + frase[1:]))
                break
    if "único" in {o for o, _ in elegidas}:
        elegidas = [e for e in elegidas if e[0] == "único"]
    if not elegidas:
        return Campo.vacio("examen", "las bases no describen los ejercicios", version)
    frases = [f for _, f in elegidas][:5]
    c = Campo("examen", frases, "verificado", frases[0], version)
    return validar(c, texto)


TIPOS = (
    ("Test", r"tipo\s+test|cuestionario|preguntas\s+(?:con|de)\s+(?:respuestas?\s+)?(?:alternativas|m[uú]ltiples)|q[üu]estionari|\btest\b"),
    ("Supuesto práctico", r"supuestos?\s+pr[aá]ctic|casos?\s+pr[aá]ctic|ejercicio\s+pr[aá]ctico|prueba\s+pr[aá]ctica|"
                          r"car[aá]cter\s+pr[aá]ctico|naturaleza\s+pr[aá]ctica|supòsit|suposto|proba\s+pr[aá]ctica|:\s*pr[aá]ctico\b|"
                          r"examen\s+pr[aá]ctico"),
    ("Preguntas de desarrollo", r"cuestiones\s+(?:de\s+car[aá]cter\s+)?te[oó]ric|preguntas\s+(?:cortas|de\s+desarrollo|abiertas)|"
                                r"q[üu]estions\s+(?:curtes|te[oò]riques)"),
    ("Desarrollo de temas", r"desarroll\w*\s+(?:por\s+escrito\s+)?(?:de\s+)?(?:uno\s+|dos\s+|tres\s+|un\s+)?tema|redacci[oó]n[^.]{0,40}tema|"
                            r"tema\s+de\s+composici|exposici[oó]n\s+(?:oral|escrita)?[^.]{0,30}tema|desenvolver[^.]{0,30}tema"),
    ("Teórico", r"examen\s+te[oó]rico|ejercicio\s+te[oó]rico|\bte[oó]rico\.\s*$|:\s*te[oó]rico\b"),
    ("Prueba física", r"prueba\w*\s+f[ií]sic|aptitud\s+f[ií]sica|pruebas\s+de\s+aptitud"),
    ("Oral", r"\boral\b|entrevista|lectura\s+(?:p[uú]blica|en\s+voz)"),
    ("Idioma", r"euskera|valenciano|catal[aà]n?|gallego|galego|ingl[eé]s|idioma"),
    ("Psicotécnico", r"psicot[eé]cnic|personalidad"),
    ("Reconocimiento médico", r"reconocimiento\s+m[eé]dico|examen\s+m[eé]dico"),
)
_TIPOS_RX = [(n, re.compile(rx, re.I)) for n, rx in TIPOS]


def tipos(frases: list[str]) -> list[str]:
    """Tipos de prueba que se mencionan en las frases del examen, en el orden de la lista TIPOS.
    Es un resumen para la tarjeta; la ficha enseña las frases literales."""
    texto = " ".join(frases)
    return [n for n, rx in _TIPOS_RX if rx.search(texto)]
