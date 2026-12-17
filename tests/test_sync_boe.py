"""Tests del recolector con XML reales del BOE.  Ejecutar con:  python -m unittest discover -s tests"""
import datetime
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import sync_boe as s  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures", "boe")
TODAY = datetime.date(2026, 12, 17)


def load(ident: str) -> dict:
    with open(os.path.join(FIXTURES, f"{ident}.xml"), encoding="utf-8") as f:
        return s.parse_detail_xml(f.read())


def entry(ident: str):
    doc = load(ident)
    pub = datetime.datetime.strptime(doc["fecha_publicacion"], "%Y%m%d").date()
    raw = {"id": ident, "title": doc["titulo"], "dep_name": doc["departamento"], "pub_date": pub,
           "url_html": "", "url_xml": "", "epigrafe": ""}
    return s.build_entry(raw, TODAY, doc)


# id: (plazas acceso libre, grupo, provincia, ccaa, puesto contiene)
EXPECTED = {
    "BOE-A-2026-24649": (2, "A2", "Madrid", "Comunidad de Madrid", "Ingeniero/a Industrial"),
    "BOE-A-2026-26436": (93, "Sin especificar", "Alicante", "Comunitat Valenciana", "Bombero/a"),
    "BOE-A-2026-23055": (3, "A1", "A Coruña", "Galicia", "Técnico/a de administración general"),
    "BOE-A-2026-23212": (2, "C2", "Asturias", "Principado de Asturias", "Auxiliar Administrativo/a"),
    "BOE-A-2026-23308": (9, "Varios", "Barcelona", "Cataluña", "Administrativo/a"),
    "BOE-A-2026-23041": (8, "AP", "Málaga", "Andalucía", "Subalterno/a"),
    "BOE-A-2026-23045": (5, "C1", "Tarragona", "Cataluña", "Administrativo/a"),
    "BOE-A-2026-23058": (3, "Varios", "Granada", "Andalucía", "Arquitecto/a"),
    "BOE-A-2026-23040": (12, "A1", "Madrid", "Comunidad de Madrid", "Técnico/a de Administración General"),
    "BOE-A-2026-23429": (70, "C1", "Valencia", "Comunitat Valenciana", "Policía Local"),
    "BOE-A-2026-24346": (1, "A1", "Las Palmas", "Canarias", "Médico/a de empresa"),
    "BOE-A-2026-23050": (1, "Sin especificar", "Santa Cruz de Tenerife", "Canarias", "Dinamizador/a de Bibliotecas"),
    "BOE-A-2026-23196": (2, "Sin especificar", "Nacional", "Nacional", "Oficial/Oficiala Tercera"),
    "BOE-A-2026-23545": (1, "A1", "Nacional", "Nacional", "Ingeniero/a Superior"),
    "BOE-A-2026-24147": (1140, "Varios", "Cataluña", "Cataluña", "enseñanza secundaria"),
    "BOE-A-2026-24148": (34, "A1", "Comunidad de Madrid", "Comunidad de Madrid", "Catedráticos de Música"),
}

DESCARTADAS = {
    "BOE-A-2026-23046": "promoción interna",   # solo promoción interna
    "BOE-A-2026-23154": "acto posterior",      # corrige errores
    "BOE-A-2026-23059": "acto posterior",      # amplía plazo
    "BOE-A-2026-23063": "acto posterior",      # lista de admitidos
    "BOE-A-2026-23131": "provisión de puestos",  # concurso de traslados (alerta 141)
    "BOE-A-2026-23028": "provisión de puestos",  # libre designación, sin alertas
    "BOE-A-2026-23060": "excluida por título",   # catedráticos de universidad
}


class TestFixtures(unittest.TestCase):
    def test_all_fixtures_are_covered(self):
        ids = {f[:-4] for f in os.listdir(FIXTURES) if f.endswith(".xml")}
        self.assertEqual(ids, set(EXPECTED) | set(DESCARTADAS))

    def test_convocatorias(self):
        for ident, (plazas, grupo, provincia, ccaa, puesto) in EXPECTED.items():
            with self.subTest(ident=ident):
                e, motivo = entry(ident)
                self.assertIsNotNone(e, motivo)
                self.assertEqual(e["plazas"], plazas)
                self.assertEqual(e["grupo"], grupo)
                self.assertEqual(e["provincia"], provincia)
                self.assertEqual(e["ccaa"], ccaa)
                self.assertIn(puesto, e["titulo"])
                self.assertTrue(e["esTurnoLibre"])
                self.assertTrue(e["detalleOk"])

    def test_descartadas(self):
        for ident, motivo_esperado in DESCARTADAS.items():
            with self.subTest(ident=ident):
                e, motivo = entry(ident)
                self.assertIsNone(e)
                self.assertIn(motivo_esperado, motivo)


class TestDetalles(unittest.TestCase):
    def test_desglose_por_turno(self):
        e, _ = entry("BOE-A-2026-26436")
        self.assertEqual((e["plazasLibres"], e["plazasMovilidad"], e["plazasTotales"]), (93, 47, 140))
        e, _ = entry("BOE-A-2026-23212")
        self.assertEqual((e["plazasLibres"], e["plazasDiscapacidad"], e["plazasInternas"]), (1, 1, 1))
        e, _ = entry("BOE-A-2026-23055")
        self.assertEqual((e["plazasLibres"], e["plazasInternas"]), (3, 1))

    def test_boletin_de_bases(self):
        e, _ = entry("BOE-A-2026-24649")
        self.assertEqual(e["boletinBases"], "Boletín Oficial de la Comunidad de Madrid")
        self.assertIn("núm. 277", e["basesEn"])
        self.assertTrue(e["esExtractoLocal"])

    def test_organismo_y_municipio(self):
        e, _ = entry("BOE-A-2026-24649")
        self.assertEqual(e["organismo"], "Ayuntamiento de Alcalá de Henares")
        self.assertEqual(e["municipio"], "Alcalá de Henares")
        e, _ = entry("BOE-A-2026-23055")
        self.assertEqual(e["organismo"], "Diputación Provincial de A Coruña")

    def test_puestos_con_escala(self):
        e, _ = entry("BOE-A-2026-24649")
        p = e["puestos"][0]
        self.assertEqual((p["subescala"], p["clase"], p["grupo"], p["grupoOrigen"]), ("Técnica", "Media", "A2", "tabla"))
        e, _ = entry("BOE-A-2026-23058")
        regimenes = [p["regimen"] for p in e["puestos"]]
        self.assertEqual(regimenes, ["FUNCIONARIO", "LABORAL", "LABORAL"])

    def test_plazos(self):
        e, _ = entry("BOE-A-2026-24649")  # 20 días naturales desde el 24/11/2026
        self.assertEqual(e["fechaFin"], "2026-12-14")
        self.assertFalse(e["plazoIncierto"])
        e, _ = entry("BOE-A-2026-26436")  # 10 días hábiles desde el 17/12/2026 (25/12 y 1/1 festivos)
        self.assertEqual(e["fechaFin"], "2027-01-04")
        e, _ = entry("BOE-A-2026-23045")  # cuenta desde la última publicación
        self.assertTrue(e["plazoIncierto"])
        e, _ = entry("BOE-A-2026-24147")  # rango de fechas explícito
        self.assertEqual(e["fechaFin"], "2026-12-02")

    def test_area(self):
        self.assertEqual(entry("BOE-A-2026-23429")[0]["area"], "Seguridad y Emergencias")
        self.assertEqual(entry("BOE-A-2026-23308")[0]["area"], "Administración General")
        self.assertEqual(entry("BOE-A-2026-24649")[0]["area"], "Ingeniería y Arquitectura")


class TestUtilidades(unittest.TestCase):
    def test_parse_number(self):
        cases = {"Una": 1, "Noventa y tres": 93, "Cuarenta y siete": 47, "veintitrés": 23,
                 "1.140": 1140, "doscientas quince": 215, "mil doscientos": 1200, "varias": None}
        for txt, val in cases.items():
            self.assertEqual(s.parse_number(txt), val, txt)

    def test_provincias(self):
        self.assertEqual(s.lookup_provincia("Alicante/Alacant"), "Alicante")
        self.assertEqual(s.lookup_provincia("Valencia/València"), "Valencia")
        self.assertEqual(s.lookup_provincia("Castellón/Castelló"), "Castellón")
        self.assertEqual(s.lookup_provincia("Las Palmas"), "Las Palmas")
        self.assertEqual(s.lookup_provincia("Illes Balears"), "Illes Balears")
        self.assertEqual(s.lookup_provincia("Palma"), "")

    def test_las_palmas_no_es_baleares(self):
        ent = s.parse_entidad("Resolución de 1 de diciembre de 2026, del Ayuntamiento de La Oliva (Las Palmas), referente a la convocatoria para proveer una plaza.")
        self.assertEqual(s.detect_geo_local("", ent, {})[:2], ("Las Palmas", "Canarias"))
        ent = s.parse_entidad("Resolución de 1 de diciembre de 2026, del Ayuntamiento de Palma (Illes Balears), referente a la convocatoria para proveer una plaza.")
        self.assertEqual(s.detect_geo_local("", ent, {})[:2], ("Illes Balears", "Illes Balears"))

    def test_notas(self):
        p = s.parse_notas_plazas(["Turno libre: Arquitecto/a 1 plaza. Monitor/a cultural: Pintura 1 plaza. Monitor/a cultural: Actividades Escénicas 1 plaza"])
        self.assertEqual([(x["denominacion"], x["plazas"], x["turno"]) for x in p], [
            ("Arquitecto/a", 1, "libre"), ("Monitor/a cultural: Pintura", 1, "libre"),
            ("Monitor/a cultural: Actividades Escénicas", 1, "libre")])
        p = s.parse_notas_plazas(["Bombero/a: Turno de movilidad 47 plazas. Turno libre 93 plazas"])
        self.assertEqual([(x["denominacion"], x["plazas"], x["turno"]) for x in p], [
            ("Bombero/a", 47, "movilidad"), ("Bombero/a", 93, "libre")])
        p = s.parse_notas_plazas(["Convocatoria. Subgrupo A1 2 plazas"])
        self.assertEqual((p[0]["plazas"], p[0]["grupo"]), (2, "A1"))
        p = s.parse_notas_plazas(["Convocatoria. Turno libre 2 plazas. Promoción interna 3 plazas"])
        self.assertEqual([(x["plazas"], x["turno"]) for x in p], [(2, "libre"), (3, "promocion_interna")])

    def test_semana_santa(self):
        self.assertTrue(s.is_holiday(datetime.date(2027, 3, 26)))  # Viernes Santo 2027
        self.assertTrue(s.is_holiday(datetime.date(2027, 3, 25)))  # Jueves Santo 2027

    def test_plazo_natural_que_acaba_en_inhabil(self):
        # 20 días naturales desde el 22/11/2026 acaban el sábado 12/12: pasa al lunes 14/12
        end, _, _ = s.infer_deadline(datetime.date(2026, 11, 22), "El plazo de presentación de solicitudes será de veinte días naturales")
        self.assertEqual(end, datetime.date(2026, 12, 14))


if __name__ == "__main__":
    unittest.main()
