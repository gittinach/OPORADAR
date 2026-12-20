"""Convocatorias autonómicas desde la exportación XML del buscador de empleo público (PAG).

El fixture copia registros reales de la exportación del 20/12/2026 (Baleares, Canarias, Asturias,
Madrid), recortados a los campos que se usan; el de Melilla está hecho a mano para probar el descarte
de las convocatorias que también salen en el BOE."""
import datetime
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from motor import diario, exportar, registro, web  # noqa: E402
from motor.fuentes import pag  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "pag", "abiertas.xml")


def xml() -> bytes:
    with open(FIXTURE, "rb") as f:
        return f.read()


class LeerTest(unittest.TestCase):
    def test_campos(self):
        regs = {r["id"]: r for r in pag.leer(xml())}
        aux = regs["223622"]
        self.assertEqual((aux["libres"], aux["disc_general"], aux["convocadas"]), (103, 5, 108))
        self.assertEqual(pag.fin_de_plazo(aux), datetime.date(2026, 12, 29))
        self.assertEqual(pag.sigla_boletin(aux["disposiciones"][0]["fuente"]), "BOIB")
        self.assertEqual(regs["223464"]["disposiciones"][0]["fecha"], datetime.date(2026, 11, 30))

    def test_descartes(self):
        motivos = {r["id"]: pag.motivo_descarte(r) for r in pag.leer(xml())}
        self.assertEqual(motivos["223622"], "")
        self.assertEqual(motivos["223464"], "")
        self.assertEqual(motivos["223612"], "contratación temporal")
        self.assertEqual(motivos["223523"], "bolsa de empleo")
        self.assertEqual(motivos["223400"], "publicada también en el BOE")

    def test_siglas(self):
        for nombre, sigla in [("BOLETÍN OFICIAL DE LA JUNTA DE ANDALUCÍA", "BOJA"),
                              ("BOLETÍN OFICIAL DE LA JUNTA DE CASTILLA Y LEÓN", "BOCYL"),
                              ("DIARI OFICIAL DE LA COMUNITAT VALENCIANA", "DOGV"),
                              ("BOLETÍN OFICIAL DEL PAÍS VASCO", "BOPV"), ("BOLETÍN OFICIAL DE CANARIAS", "BOC"),
                              ("BOLETÍN OFICIAL DE CANTABRIA", "BOC Cantabria"), ("BOLETÍN OFICIAL DEL ESTADO", "BOE")]:
            self.assertEqual(pag.sigla_boletin(nombre), sigla)


class FichasTest(unittest.TestCase):
    def setUp(self):
        self.conn = diario.abrir(":memory:")
        self.cuenta = pag.recolectar(self.conn, xml)

    def test_recuento(self):
        c = self.cuenta
        self.assertEqual((c["registros"], c["nuevo"]), (6, 3))
        self.assertEqual(sum(c["descartes"].values()), 3)

    def test_ficha_con_citas(self):
        with tempfile.TemporaryDirectory() as tmp:
            salida = os.path.join(tmp, "fichas.json")
            exportar.exportar(self.conn, salida, datetime.date(2026, 12, 20), direcciones=os.path.join(tmp, "d.json"))
            with open(salida, encoding="utf-8") as f:
                fichas = {x["nombre"]: x for x in json.load(f)["fichas"]}
        f = fichas["Técnicos superiores de administración general"]
        self.assertEqual((f["ambito"], f["ccaa"], f["provincia"], f["regimen"]),
                         ("Autonómico", "Comunidad de Madrid", "Madrid", "Funcionario"))
        self.assertEqual(f["organismo"], "Comunidad de Madrid. Consejería de Economía, Hacienda y Empleo")
        self.assertEqual(f["plazas_libre"]["valor"], 56)
        self.assertEqual(f["plazas_libre"]["fuente"], "PAG")
        self.assertEqual(f["puestos"][0]["discapacidad"]["valor"], 6)
        self.assertEqual(f["puestos"][0]["grupo"]["valor"], "A1")
        self.assertEqual(f["puestos"][0]["grupo"]["confianza"], "verificado")
        self.assertEqual(f["fecha_limite"]["valor"], "2026-12-31")
        self.assertEqual(f["estado"], "abierto")
        self.assertIsNone(f["tasa"])
        self.assertEqual(f["publicado"], "2026-11-30")
        self.assertTrue(f["titulo"].startswith("ORDEN 2523/2026"))
        conv = [d for d in f["documentos"] if d["papel"] == "convocatoria"]
        self.assertEqual(conv[0]["fuente"], "BOCM")
        self.assertTrue(conv[0]["url"].endswith("BOCM-20261130-2.PDF"))
        # Subalterno de Baleares: sin código de grupo en el PAG; titulación vaga, no se da como literal.
        sub = fichas["Subalterno"]
        self.assertNotEqual((sub["puestos"][0].get("titulacion") or {}).get("confianza"), "verificado")
        # Auxiliar de Baleares: grupo orientativo por el nivel de titulación, titulación literal.
        aux = fichas["Auxiliar de administración general"]
        self.assertEqual(aux["puestos"][0]["titulacion"]["confianza"], "verificado")
        self.assertEqual(aux["puestos"][0]["grupo"]["valor"], "C2")
        self.assertEqual(aux["puestos"][0]["grupo"]["confianza"], "orientativo")
        self.assertEqual(aux["ccaa"], "Illes Balears")

    def test_cada_cita_esta_en_su_documento(self):
        for c in self.conn.execute("SELECT c.cita, d.texto FROM campo c JOIN documento d ON d.id=c.documento_id "
                                   "WHERE c.confianza='verificado'"):
            self.assertIn(c["cita"], c["texto"])

    def test_segunda_lectura_no_duplica_y_actualiza(self):
        again = pag.recolectar(self.conn, xml)
        self.assertEqual((again["nuevo"], again["igual"]), (0, 3))
        ampliado = xml().replace(b"<fechafin>31/12/2026</fechafin>", b"<fechafin>15/01/2027</fechafin>")
        r = pag.recolectar(self.conn, lambda: ampliado)
        self.assertEqual((r["nuevo"], r["actualizado"]), (0, 1))
        pid = pag.proceso_de(self.conn, "223464")
        self.assertEqual(registro.campo_vigente(self.conn, pid, "fecha_limite")["valor"], "2027-01-15")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) n FROM proceso").fetchone()["n"], 3)

    def test_web_enlaza_al_boletin(self):
        with tempfile.TemporaryDirectory() as tmp:
            salida = os.path.join(tmp, "fichas.json")
            exportar.exportar(self.conn, salida, datetime.date(2026, 12, 20), direcciones=os.path.join(tmp, "d.json"))
            with open(salida, encoding="utf-8") as fh:
                f = next(x for x in json.load(fh)["fichas"] if x["ccaa"] == "Comunidad de Madrid")
            html = web.pagina_ficha(f, datetime.date(2026, 12, 20))
        self.assertIn("Ver en el BOCM", html)
        self.assertIn("BOCM-20261130-2.PDF", html)
        self.assertIn("Ficha del buscador de empleo público", html)
        self.assertNotIn("Ver en el BOE", html)


class FichaDelBoeTest(unittest.TestCase):
    def test_completa_la_ficha_del_boe_en_vez_de_duplicar(self):
        from motor.citas import Campo
        conn = diario.abrir(":memory:")
        doc = registro.guardar_documento(conn, "BOE", "BOE-A-2026-99001", "2026-11-29",
                                         "Orden por la que se convocan pruebas selectivas.",
                                         titulo="Orden de 12 de noviembre de 2026, por la que se convocan pruebas selectivas "
                                                "para el ingreso en el Cuerpo de Técnicos Superiores de Administración General.")
        pid = registro.crear_proceso(conn, "Consejería de Economía, Hacienda y Empleo", "Autonómico",
                                     "Técnicos Superiores", 2026, ccaa="Comunidad de Madrid")
        # Mismo cuerpo, otro órgano: no es la misma convocatoria.
        otro = registro.guardar_documento(conn, "BOE", "BOE-A-2026-99002", "2026-11-29", "x",
                                          titulo="Orden por la que se convoca el Cuerpo de Técnicos Superiores de "
                                                 "Administración General de la Agencia de Vivienda Social.")
        pid2 = registro.crear_proceso(conn, "Agencia de Vivienda Social", "Autonómico", "Técnicos Superiores", 2026,
                                      ccaa="Comunidad de Madrid")
        conn.execute("INSERT INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,'extracto')", (pid2, otro))
        conn.execute("INSERT INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,'extracto')", (pid, doc))
        conn.execute("INSERT INTO puesto (proceso_id, denominacion) VALUES (?, 'Cuerpo de Técnicos Superiores de Administración General')", (pid,))
        registro.guardar_campo(conn, pid, Campo.vacio("fecha_limite", "remite al BOCM"), None)
        c = pag.recolectar(conn, xml)
        self.assertEqual((c["nuevo"], c["completado"]), (2, 1))
        self.assertEqual(registro.campo_vigente(conn, pid, "fecha_limite")["valor"], "2026-12-31")
        self.assertEqual(registro.campo_vigente(conn, pid, "plazas_libre")["valor"], 56)
        self.assertEqual(conn.execute("SELECT COUNT(*) n FROM proceso").fetchone()["n"], 4)
        self.assertIsNone(registro.campo_vigente(conn, pid2, "fecha_limite"))
        # La segunda lectura no crea la ficha que antes se evitó.
        again = pag.recolectar(conn, xml)
        self.assertEqual((again["nuevo"], again["igual"]), (0, 3))
        with tempfile.TemporaryDirectory() as tmp:
            salida = os.path.join(tmp, "fichas.json")
            exportar.exportar(conn, salida, datetime.date(2026, 12, 20), direcciones=os.path.join(tmp, "d.json"))
            with open(salida, encoding="utf-8") as fh:
                f = next(x for x in json.load(fh)["fichas"] if x["slug"].startswith("tecnicos-superiores-consejeria"))
        self.assertTrue(f["bases"].endswith("BOCM-20261130-2.PDF"))
        self.assertEqual(f["estado"], "abierto")


class VigilanteTest(unittest.TestCase):
    def test_comprobar(self):
        self.assertEqual(pag.comprobar(xml)["estado"], "ok")
        self.assertEqual(pag.comprobar(lambda: b"<convocatorias/>")["estado"], "fallo")


if __name__ == "__main__":
    unittest.main()
