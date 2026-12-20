"""Fase 1 de la hoja de ruta (diciembre de 2026): ninguna ficha sin plazas por un fallo evitable,
tipo de personal por puesto, convocatorias de Justicia con una ficha por cuerpo y aviso de idioma.

Muestras reales del BOE en tests/fixtures/fase1 (la de Justicia recortada a las bases y el anexo I)."""
import datetime
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from motor import diario, exportar, web  # noqa: E402
from motor.extractores import boe  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures", "fase1")
HOY = datetime.date(2026, 12, 20)


def xml(ident: str) -> str:
    with open(os.path.join(FIXTURES, f"{ident}.xml"), encoding="utf-8") as f:
        return f.read()


def fichas(*refs: str) -> list[dict]:
    conn = diario.abrir(":memory:")
    for r in refs:
        diario.procesar(conn, xml(r), hoy=HOY)
    return [exportar.ficha(conn, p, HOY) for p in conn.execute("SELECT * FROM proceso ORDER BY id")]


class TestPlazas(unittest.TestCase):
    def test_misma_plaza_laboral_y_funcionario_no_se_pierde(self):
        # Getafe: 10 de personal laboral y 1 de funcionario con la misma denominación.
        res = boe.extraer(xml("BOE-A-2026-24343"))
        self.assertEqual(res.plazas_libre.valor, 11)
        self.assertEqual(sorted((p.regimen, p.libre.valor) for p in res.puestos), [("Funcionario", 1), ("Laboral", 10)])
        self.assertTrue(all(p.libre.confianza == "verificado" for p in res.puestos))

    def test_varios_parrafos_por_puesto(self):
        # La Safor: Auxiliar Administrativo laboral (7 + 2 reserva) y funcionario (1); Asesor jurídico 2 + 1.
        res = boe.extraer(xml("BOE-A-2026-24544"))
        self.assertEqual((res.plazas_libre.valor, res.plazas_discapacidad.valor), (10, 3))
        self.assertFalse(res.revision)

    def test_misma_plaza_escrita_con_y_sin_tilde(self):
        res = boe.extraer(xml("BOE-A-2026-23458"))  # Sarria
        self.assertEqual(res.plazas_libre.valor, 15)

    def test_conflicto_con_las_notas_da_los_parrafos_y_avisa(self):
        # Melilla: los párrafos convocan 3 + 1 plazas; el resumen del BOE solo nombra 3.
        res = boe.extraer(xml("BOE-A-2026-17210"))
        self.assertEqual((res.plazas_libre.valor, res.plazas_libre.confianza), (4, "calculado"))
        self.assertTrue(res.revision)

    def test_solo_reserva_de_discapacidad(self):
        res = boe.extraer(xml("BOE-A-2026-23563"))
        self.assertEqual(res.plazas_libre.valor, 0)
        self.assertIn("solo hay plazas reservadas a personas con discapacidad", res.plazas_libre.notas)
        self.assertEqual(res.plazas_discapacidad.valor, 1)

    def test_solo_promocion_interna_en_el_resumen_se_descarta(self):
        for ref in ("BOE-A-2026-25790", "BOE-A-2026-23643"):  # Ferrol, Torrejón de Ardoz
            res = boe.extraer(xml(ref))
            self.assertFalse(res.abierta, ref)
            self.assertEqual(res.motivo, "solo promoción interna o movilidad")

    def test_total_del_resumen_con_etiqueta(self):
        res = boe.extraer(xml("BOE-A-2026-25209"))  # «Convocatoria. 204 plazas»
        self.assertEqual(res.plazas_libre.confianza, "sin_dato")
        self.assertEqual((res.plazas_total.valor, res.plazas_total.confianza), (204, "calculado"))
        res = boe.extraer(xml("BOE-A-2026-24538"))  # «Convocatoria. 1.374 plazas»
        self.assertEqual(res.plazas_total.valor, 1374)

    def test_varias_plazas_explica_el_motivo(self):
        res = boe.extraer(xml("BOE-A-2026-26512"))  # «Turno libre: Varias plazas»
        self.assertIsNone(res.plazas_total)
        self.assertIn("varias plazas", res.plazas_libre.notas[0])

    def test_la_web_ensena_el_total_o_el_motivo(self):
        f = fichas("BOE-A-2026-25209")[0]
        self.assertEqual(f["plazas_total"]["valor"], 204)
        pagina = web.pagina_ficha(f, HOY)
        self.assertIn("Plazas en total", pagina)
        self.assertIn(">Total<", pagina)
        self.assertEqual(web.resumen(f, HOY)["lt"], 204)
        f = fichas("BOE-A-2026-26512")[0]
        self.assertIn("varias plazas", f["plazas_motivo"])
        self.assertIn("varias plazas", web.pagina_ficha(f, HOY))


class TestRegimen(unittest.TestCase):
    def test_regimen_por_puesto_y_por_ficha(self):
        f = fichas("BOE-A-2026-24343")[0]
        self.assertEqual(f["regimenes"], ["Funcionario", "Laboral"])
        self.assertEqual(f["regimen"], "")
        self.assertEqual({p["regimen"] for p in f["puestos"]}, {"Funcionario", "Laboral"})
        # El personal laboral cobra por convenio: sin salario orientativo de funcionario.
        self.assertTrue(all(p["salario"] is None for p in f["puestos"] if p["regimen"] == "Laboral"))
        f = fichas("BOE-A-2026-23563")[0]
        self.assertEqual(f["regimen"], "Funcionario")

    def test_regimen_desde_el_titulo(self):
        self.assertEqual(boe.regimen_de_texto("Resolución ... para proveer plazas de personal laboral fijo"), "Laboral")
        self.assertEqual(boe.regimen_de_texto("plazas de personal estatutario fijo de Enfermería"), "Estatutario")
        self.assertEqual(boe.regimen_de_texto("ingreso en el Cuerpo de Gestión"), "Funcionario")
        self.assertEqual(boe.regimen_de_texto("convocatoria de plazas"), "")


class TestJusticia(unittest.TestCase):
    def test_una_ficha_por_cuerpo_con_cupo_general(self):
        res = boe.extraer(xml("BOE-A-2025-27053"))
        self.assertTrue(res.por_cuerpo)
        datos = [(p.denominacion, p.libre.valor, p.libre.confianza, p.discapacidad.valor) for p in res.puestos]
        self.assertEqual(datos, [
            ("Cuerpo de Gestión Procesal y Administrativa", 652, "verificado", 73),
            ("Cuerpo de Tramitación Procesal y Administrativa", 1039, "verificado", 116),
            ("Cuerpo de Auxilio Judicial", 382, "verificado", 43),
        ])
        tasas = [p.extra["tasa"].valor for p in res.puestos]
        self.assertEqual(tasas, [23.33, 15.57, 11.66])
        self.assertEqual(res.puestos[1].extra["titulacion"].valor, "Bachillerato")
        self.assertEqual(res.plazo.valor, {"dias": 20, "tipo": "hábiles", "desde": "BOE"})

    def test_fichas_de_justicia(self):
        fs = fichas("BOE-A-2025-27053")
        self.assertEqual([f["ambito"] for f in fs], ["Justicia"] * 3)
        self.assertEqual([f["plazas_libre"]["valor"] for f in fs], [652, 1039, 382])
        self.assertEqual([f["puestos"][0]["grupo"]["valor"] for f in fs], ["A2", "C1", "C2"])
        # La lengua oficial propia puntúa como mérito en algunos territorios.
        self.assertEqual(fs[0]["idioma"]["valor"]["tipo"], "mérito")

    def test_forenses_y_toxicologia_son_justicia(self):
        base = {"departamento": "Ministerio de la Presidencia, Justicia y Relaciones con las Cortes", "origen": "Estatal"}
        for titulo in ("Orden por la que se convoca proceso selectivo para ingreso en el Cuerpo de Médicos Forenses",
                       "Orden por la que se convoca proceso selectivo para ingreso en el Cuerpo de Facultativos del "
                       "Instituto Nacional de Toxicología y Ciencias Forenses"):
            self.assertEqual(diario.ambito({**base, "titulo": titulo}), "Justicia")


class TestIdioma(unittest.TestCase):
    def test_perfil_linguistico_en_el_texto(self):
        f = fichas("BOE-A-2026-24538")[0]
        self.assertEqual(f["idioma"]["confianza"], "verificado")
        self.assertEqual(f["idioma"]["valor"]["tipo"], "requisito")
        self.assertIn("perfil lingüístico", f["idioma"]["cita"])

    def test_comunidad_con_lengua_cooficial_sin_mencion(self):
        f = fichas("BOE-A-2026-24544")[0]  # La Safor (Valencia)
        self.assertEqual((f["idioma"]["valor"]["lengua"], f["idioma"]["confianza"]), ("valenciano", "orientativo"))
        self.assertIn("Valenciano: consultar bases", web.pagina_ficha(f, HOY))

    def test_sin_lengua_cooficial(self):
        self.assertIsNone(fichas("BOE-A-2026-24343")[0]["idioma"])  # Getafe


if __name__ == "__main__":
    unittest.main()


class TestWebFase2(unittest.TestCase):
    """Pestañas Oposiciones / Personal laboral, barra con tres filtros y seis casillas fijas."""

    def test_pestanas_por_tipo_de_personal(self):
        f = fichas("BOE-A-2026-24343")[0]  # Getafe: mixta
        self.assertEqual(web.tipos_personal(f), ["opo", "lab"])
        self.assertEqual(web.tipos_personal({"regimenes": ["Laboral"], "regimen": "Laboral", "titulo": ""}), ["lab"])
        self.assertEqual(web.tipos_personal({"regimenes": ["Estatutario"], "regimen": "Estatutario", "titulo": ""}), ["opo"])
        self.assertEqual(web.tipos_personal({"regimenes": [], "regimen": "", "titulo": "plazas de personal laboral fijo"}), ["lab"])

    def test_seis_casillas_siempre_rellenas(self):
        for ref in ("BOE-A-2026-24343", "BOE-A-2026-25209", "BOE-A-2026-26512", "BOE-A-2025-27053"):
            for f in fichas(ref):
                cs = web.casillas(f, HOY)
                self.assertEqual(len(cs), 6)
                for c in cs:
                    self.assertTrue(c["v"] and c["l"] and c["st"], (ref, c))
                    self.assertIn(c["s"], ("of", "ca", "ap", "sd"))
                    self.assertTrue(c["x"], (ref, c))  # siempre se explica de dónde sale o por qué falta

    def test_laboral_sin_salario_de_funcionario(self):
        f = fichas("BOE-A-2026-24544")[0]  # La Safor: laboral y funcionario
        laboral = dict(f, regimenes=["Laboral"], regimen="Laboral",
                       puestos=[dict(p, salario=None, sueldo_base=None) for p in f["puestos"]])
        self.assertEqual(web.casilla_salario(laboral)["v"], "Según convenio")

    def test_pagina_lista_y_ficha(self):
        f = fichas("BOE-A-2025-27053")[0]
        r = web.resumen(f, HOY)
        self.assertEqual(len(r["c"]), 5)
        lista = web.pagina_lista([r], HOY)
        for texto in ('data-t="opo"', 'data-t="lab"', "Grupo y titulación", "Lugar", "Plazo de inscripción", "Más filtros"):
            self.assertIn(texto, lista)
        pagina = web.pagina_ficha(f, HOY)
        self.assertIn("¿Cómo obtenemos estos datos?", pagina)
        self.assertEqual(pagina.count('class="cs s-'), 6)


class TestJusticiaAntiguas(unittest.TestCase):
    """Convocatorias de 2024 que se colaban por la oferta de destinos a los aprobados (dic 2026)."""

    def test_organismo_no_es_la_fecha(self):
        doc = {"titulo": "Orden PJC/64/2024, de 25 de enero, por la que se convocan procesos selectivos para ingreso, "
                         "por el sistema general de acceso libre, mediante oposición, a los Cuerpos de Gestión Procesal y "
                         "Administrativa, Tramitación Procesal y Administrativa y Auxilio Judicial de la Administración de Justicia.",
               "departamento": "Ministerio de la Presidencia, Justicia y Relaciones con las Cortes", "notas": [], "parrafos": [],
               "origen": "Estatal"}
        organismo, _, _ = diario.organismo_y_lugar(doc)
        self.assertNotIn("25 de enero", organismo)
        self.assertIn("Justicia", organismo)

    def test_oferta_de_destinos_no_abre_plazo(self):
        destinos = {"titulo": "Orden de 6 de noviembre de 2026, del Departamento de Justicia y Derechos Humanos, por la que se "
                              "publica la relación de plazas correspondientes al ámbito de la Comunidad Autónoma del País Vasco, "
                              "que se ofrecen a las personas aprobadas en el proceso selectivo"}
        self.assertFalse(diario.abre_inscripcion(destinos))
        self.assertTrue(diario.abre_inscripcion({"titulo": "Anuncio de rectificación de las bases. Se abre un nuevo plazo"}))
