"""Tests de la fecha de examen en actos posteriores y del histórico (motor/historico.py).

Fixtures en tests/fixtures/posteriores: resoluciones reales del BOE sin tablas ni listas de nombres.
"""
import datetime
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from motor import historico  # noqa: E402
from motor.citas import Campo, validar  # noqa: E402
from motor.extractores import boe, posteriores  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures", "posteriores")


def xml(ident: str) -> str:
    with open(os.path.join(FIXTURES, f"{ident}.xml"), encoding="utf-8") as f:
        return f.read()


def fecha(ident: str) -> Campo:
    raw = xml(ident)
    return posteriores.fecha_examen(boe.leer(raw), boe.extraer(raw).fecha_pub)


class FechaExamen(unittest.TestCase):
    def test_frase_del_ejercicio_unico(self):
        c = fecha("BOE-A-2026-23351")
        self.assertEqual(c.valor, "2026-11-28")
        self.assertEqual(c.confianza, "verificado")
        self.assertIn("28 de noviembre de 2026", c.cita)

    def test_anexo_de_fechas_al_que_remite_el_texto(self):
        # «...en el lugar, fecha y hora que se indica en el anexo III» y en el anexo «Fecha: 27 de noviembre de 2026.»
        c = fecha("BOE-A-2026-23352")
        self.assertEqual(c.valor, "2026-11-27")
        self.assertTrue(c.cita.startswith("Fecha:"))

    def test_primer_ejercicio(self):
        c = fecha("BOE-A-2026-25949")
        self.assertEqual(c.valor, "2027-01-17")
        self.assertIn("primer ejercicio", c.cita)

    def test_fecha_que_se_publicara_mas_adelante(self):
        # «La fecha y hora concreta de celebración del ejercicio se publicará en la resolución...»
        self.assertIsNone(fecha("BOE-A-2026-25126").valor)

    def test_recuerda_un_anuncio_anterior(self):
        # Corrección que menciona que otra resolución «se anuncia fecha, hora y lugar»: no trae fecha.
        self.assertIsNone(fecha("BOE-A-2026-26385").valor)

    def test_solo_segundo_ejercicio_no_cuenta(self):
        doc = {"parrafos": ["El segundo ejercicio se celebrará el 1 de marzo de 2027."],
               "texto": "El segundo ejercicio se celebrará el 1 de marzo de 2027."}
        self.assertIsNone(posteriores.fecha_examen(doc, datetime.date(2026, 12, 1)).valor)

    def test_fecha_sin_anio(self):
        frase = "El primer ejercicio se celebrará el día 10 de enero, a las 10:00 horas."
        c = posteriores.fecha_examen({"parrafos": [frase], "texto": frase}, datetime.date(2026, 12, 1))
        self.assertEqual(c.valor, "2027-01-10")

    def test_validador_rechaza_fecha_que_no_esta_en_la_cita(self):
        c = Campo("fecha_examen", "2027-01-11", "verificado", "El primer ejercicio se celebrará el día 10 de enero de 2027.")
        self.assertEqual(validar(c, c.cita).confianza, "sin_dato")

    def test_fecha_por_cuerpo_en_el_anexo(self):
        # INAP: anexo XI con «– Ejercicios únicos del Cuerpo General Auxiliar ..., del Cuerpo General
        # Administrativo ...: 23 de mayo de 2026.» y otra línea para los cuerpos de Gestión.
        raw = xml("BOE-A-2026-6249")
        todas = posteriores.fechas_examen(boe.leer(raw), boe.extraer(raw).fecha_pub)
        self.assertEqual({c.valor for c in todas}, {"2026-05-23"})
        self.assertEqual(len(todas), 2)
        self.assertTrue(any("General Administrativo" in c.cita for c in todas))

    def test_tipo_por_titulo(self):
        self.assertEqual(posteriores.tipo("por la que se aprueba la relación provisional de personas admitidas y excluidas"), "admitidos")
        self.assertEqual(posteriores.tipo("por la que se publica la relación de plazas correspondientes al ámbito de Cataluña"), "destinos")


class Historico(unittest.TestCase):
    def setUp(self):
        self.conn = historico.abrir(":memory:")
        historico.anotar(self.conn, xml("BOE-A-2026-22468"))   # convocatoria Enfermeros de II.PP.
        historico.anotar(self.conn, xml("BOE-A-2026-25949"))   # admitidos con fecha del primer ejercicio

    def test_fecha_real_enlazada_a_la_convocatoria(self):
        ex = historico.examenes_de(self.conn, "BOE-A-2026-22468")
        self.assertEqual([e.fecha for e in ex], ["2027-01-17"])
        self.assertEqual(ex[0].referencia, "BOE-A-2026-25949")

    def test_cuerpo_y_clave(self):
        fila = self.conn.execute("SELECT * FROM cuerpo WHERE referencia='BOE-A-2026-22468'").fetchone()
        self.assertEqual(fila["clave"], "cuerpo de enfermeros de instituciones penitenciarias")
        self.assertEqual(historico.clave("Las categorías de Técnico/a Superior", "INGESA", "Estatal"), "ingesa|tecnico a superior")
        self.assertEqual(historico.clave("Administrativo", "Ayuntamiento de Ronda", "Local"), "ayuntamiento de ronda|administrativo")
        # Las especialidades de un mismo cuerpo son oposiciones distintas.
        t = "por la que se convoca proceso selectivo ... en el Cuerpo General Administrativo de la Administración del Estado, especialidad de Tráfico."
        self.assertEqual(historico.clave("Cuerpo General Administrativo de la Administración del Estado", "Subsecretaría", "Estatal", t),
                         "cuerpo general administrativo de la administracion del estado|trafico")

    def test_prevision_desde_convocatorias_anteriores(self):
        previas = historico.anteriores(self.conn, "cuerpo de enfermeros de instituciones penitenciarias", "2027-10-01")
        self.assertEqual(len(previas), 1)
        pr = historico.prevision_examen("2027-10-01", previas)
        # convocatoria del 26/10/2026 (aprox.) y examen el 17/1/2027: unos 3 meses
        self.assertEqual(pr["meses"], 3)
        self.assertEqual(pr["mes"][:4], "2027")
        self.assertEqual(pr["segun"][0]["anuncio"], "BOE-A-2026-25949")

    def test_sin_historial_no_hay_prevision(self):
        self.assertIsNone(historico.prevision_examen("2027-10-01", []))

    def test_convocatoria_de_varios_cuerpos(self):
        historico.anotar(self.conn, xml("BOE-A-2026-6249"))
        self.conn.execute("INSERT INTO disposicion VALUES ('BOE-A-2025-26262','2025-12-22','','','Estatal','convocatoria','')")
        for d in ("Cuerpo General Administrativo de la Administración del Estado",
                  "Cuerpo de Gestión de la Administración Civil del Estado", "Cuerpo de Astrónomos"):
            self.conn.execute("INSERT INTO cuerpo VALUES ('BOE-A-2025-26262',?,?,1,1)", (historico.clave(d, "", "Estatal"), d))
        historico.olvidar_indice(self.conn)
        gestion = historico.examenes_de(self.conn, "BOE-A-2025-26262", "Cuerpo de Gestión de la Administración Civil del Estado")
        self.assertEqual([e.fecha for e in gestion], ["2026-05-23"])
        self.assertIn("Gestión Administración Civil", gestion[0].cita)
        self.assertEqual(historico.examenes_de(self.conn, "BOE-A-2025-26262", "Cuerpo de Astrónomos"), [])

    def test_unir(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.sqlite"), os.path.join(d, "b.sqlite")
            ca = historico.abrir(a)
            historico.anotar(ca, xml("BOE-A-2026-23351"))
            ca.commit()
            ca.close()
            historico.unir(b, [a])
            cb = historico.abrir(b)
            self.assertEqual(cb.execute("SELECT fecha FROM examen").fetchone()[0], "2026-11-28")


if __name__ == "__main__":
    unittest.main()
