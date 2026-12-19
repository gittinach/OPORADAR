"""Tests del número de temas y del resumen de ejercicios en bases de texto libre
(motor/extractores/temario.py).

Fixtures en tests/fixtures/bases: bases reales de boletines provinciales y del BOIB, tal como salen
del PDF (la primera línea es una cabecera de la sonda: ámbito | organismo | puesto).
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from motor import catalogo  # noqa: E402
from motor.citas import cita_en_texto  # noqa: E402
from motor.extractores import temario  # noqa: E402
from motor.fuentes import bases  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures", "bases")


def texto(nombre: str) -> str:
    with open(os.path.join(FIXTURES, nombre), encoding="utf-8") as f:
        return f.read()


class Temas(unittest.TestCase):
    def test_temario_en_dos_partes(self):
        # Crevillent, TAG: «Tema 1» a «Tema 61» de la parte general y de nuevo «Tema 1» a «Tema 38».
        c = temario.temas(texto("BOPA-8814-2026.txt"))
        self.assertEqual(c.confianza, "calculado")
        self.assertEqual(c.valor, {"temas": 99, "bloques": 2})

    def test_lista_de_meritos_no_es_temario(self):
        # «1. Experiencia en la Administración Pública...: 0,005 puntos por día» tras «materias comunes».
        self.assertIsNone(temario.temas(texto("BOP-LP-2443041.txt")).valor)

    def test_bases_sin_temario(self):
        self.assertIsNone(temario.temas(texto("BOIB-722920.txt")).valor)

    def test_numeracion(self):
        self.assertEqual(temario._bloques([1, 2, 3, 1, 2]), [3, 2])
        self.assertIsNone(temario._bloques([1, 2, 4]))
        self.assertIsNone(temario._bloques([2, 3, 4]))

    def test_minimo_legal(self):
        self.assertEqual(catalogo.TEMAS_MINIMOS_LOCAL["C1"], 40)
        self.assertEqual(catalogo.TEMAS_MINIMOS_LOCAL["A1"], 90)


class Examen(unittest.TestCase):
    def test_tres_ejercicios(self):
        t = texto("BOIB-722920.txt")
        c = temario.examen(t)
        self.assertEqual(c.confianza, "verificado")
        self.assertEqual(len(c.valor), 3)
        self.assertTrue(c.valor[0].startswith("Primer ejercicio"))
        self.assertTrue(all(cita_en_texto(f, t) for f in c.valor))
        self.assertEqual(temario.tipos(c.valor), ["Test", "Supuesto práctico", "Preguntas de desarrollo"])

    def test_descripcion_y_no_reglas_de_calificacion(self):
        # El segundo ejercicio se nombra en «Se corregirá el ejercicio práctico de aquellos aspirantes...»:
        # no es su descripción. El primero es una frase larga: se corta en una coma y sigue siendo literal.
        t = texto("BOP-SE-2026-216017.txt")
        c = temario.examen(t)
        self.assertEqual(len(c.valor), 1)
        self.assertIn("tipo test con 60 preguntas", c.valor[0])
        self.assertTrue(c.valor[0].endswith("…"))
        self.assertTrue(cita_en_texto(c.valor[0], t))

    def test_test_y_supuesto(self):
        c = temario.examen(texto("BOP-LP-2443041.txt"))
        self.assertIn("80 preguntas tipo test", c.valor[0])
        self.assertEqual(temario.tipos(c.valor), ["Test", "Supuesto práctico"])

    def test_recortar_guarda_la_descripcion(self):
        # El registro guarda las bases recortadas: la cita del examen tiene que seguir dentro.
        t = texto("BOIB-722920.txt") * 2  # más de 12.000 caracteres para que recorte
        guardado = bases.recortar(t)
        self.assertLess(len(guardado), len(t))
        self.assertTrue(all(cita_en_texto(f, guardado) for f in temario.examen(t).valor))


if __name__ == "__main__":
    unittest.main()
