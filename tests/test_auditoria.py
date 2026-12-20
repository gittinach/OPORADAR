"""Fallos encontrados en la auditoría de diciembre de 2026: disposiciones leídas antes de que el BOE
publique su análisis y anuncios que reabren el plazo de una convocatoria que no está en el registro."""
import datetime
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from motor import diario, exportar  # noqa: E402
from motor.extractores import boe  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures", "boe")
ANALISIS_VACIO = "<analisis><materias/><notas/><referencias><anteriores/><posteriores/></referencias><alertas/></analisis>"


def xml(ident: str) -> str:
    with open(os.path.join(FIXTURES, f"{ident}.xml"), encoding="utf-8") as f:
        return f.read()


def sin_analisis(raw: str) -> str:
    return re.sub(r"<analisis>.*?</analisis>", ANALISIS_VACIO, raw, flags=re.S)


def rectificacion(original: str, ident: str, fecha: str, analisis: str = ANALISIS_VACIO) -> str:
    """Anuncio local que rectifica las bases y reabre el plazo, con la redacción real del BOE
    (BOE-A-2026-25792, Valladolid)."""
    d = boe.leer(original)
    return (f"<documento><metadatos><identificador>{ident}</identificador><origen_legislativo>Local</origen_legislativo>"
            f"<departamento>Administración Local</departamento><titulo>{d['titulo']}</titulo>"
            f"<fecha_publicacion>{fecha}</fecha_publicacion></metadatos>{analisis}<texto>"
            f"<p>En el «Boletín Oficial del Estado» número 262, de 22 de octubre de 2026 ({d['id']}), se ha publicado la "
            "Resolución de 16 de octubre de 2026, referente a la convocatoria para proveer varias plazas, según las bases "
            "publicadas en el «Boletín Oficial de la Provincia» número 197, de 14 de octubre de 2026.</p>"
            "<p>En el «Boletín Oficial de la Provincia» número 225, de 24 de noviembre de 2026, se ha publicado anuncio de "
            "rectificación de dichas bases.</p>"
            "<p>Se abre un nuevo plazo de presentación de instancias, exclusivamente para las plazas o puestos objeto de esta "
            "rectificación, de quince días hábiles a partir del siguiente a la publicación de la presente resolución en el "
            "«Boletín Oficial del Estado».</p></texto></documento>")


def recoger(conn, sumario: dict[str, str], red: dict[str, str]):
    """Recoge las disposiciones de `sumario`; `red` es todo lo que se puede descargar del BOE."""
    dias: dict[datetime.date, list[dict]] = {}
    for ident, raw in sumario.items():
        f = datetime.datetime.strptime(boe.leer(raw)["fecha_publicacion"], "%Y%m%d").date()
        dias.setdefault(f, []).append({"id": ident, "url_xml": ""})
    return diario.recolectar(conn, min(dias), max(dias), lambda d: (dias.get(d, []), True),
                             lambda u: red[u.rsplit("=", 1)[-1]])


class TestPlazoReabierto(unittest.TestCase):
    ORIGINAL = "BOE-A-2026-23040"

    def test_trae_la_convocatoria_original_si_no_esta_en_el_registro(self):
        original = xml(self.ORIGINAL)
        rect = rectificacion(original, "BOE-A-2026-99001", "20261202")
        conn = diario.abrir(":memory:")
        cuenta = recoger(conn, {"BOE-A-2026-99001": rect}, {self.ORIGINAL: original, "BOE-A-2026-99001": rect})
        self.assertEqual((cuenta["posterior"], cuenta["descartado"]), (1, 0))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM proceso").fetchone()[0], 1)
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), datetime.date(2026, 12, 5))
        self.assertEqual(f["plazas_libre"]["valor"], 10)  # las plazas son las de la convocatoria original
        self.assertEqual(f["fecha_limite"]["documento"], "BOE-A-2026-99001")  # el plazo, el reabierto
        self.assertEqual(f["estado"], "abierto")
        self.assertEqual([d["referencia"] for d in f["documentos"]], [self.ORIGINAL, "BOE-A-2026-99001"])

    def test_sin_plazo_nuevo_no_se_trae_nada(self):
        original = xml(self.ORIGINAL)
        rect = rectificacion(original, "BOE-A-2026-99001", "20261202").replace("Se abre un nuevo plazo", "No se abre plazo")
        rect = re.sub(r"<p>No se abre plazo.*?</p>", "", rect)
        conn = diario.abrir(":memory:")
        cuenta = recoger(conn, {"BOE-A-2026-99001": rect}, {"BOE-A-2026-99001": rect})
        self.assertEqual(cuenta["descartado"], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM proceso").fetchone()[0], 0)

    def test_sin_analisis_no_crea_una_ficha_duplicada(self):
        """El día de la publicación el XML aún no enlaza la convocatoria anterior: se deduce del texto."""
        original = xml(self.ORIGINAL)
        fecha = (datetime.datetime.strptime(boe.leer(original)["fecha_publicacion"], "%Y%m%d") + datetime.timedelta(days=20))
        rect = rectificacion(original, "BOE-A-2026-99001", fecha.strftime("%Y%m%d"))
        self.assertEqual(boe.leer(rect)["anteriores"][0]["referencia"], self.ORIGINAL)
        conn = diario.abrir(":memory:")
        red = {self.ORIGINAL: original, "BOE-A-2026-99001": rect}
        cuenta = recoger(conn, red, red)
        self.assertEqual((cuenta["nuevo"], cuenta["posterior"]), (1, 1))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM proceso").fetchone()[0], 1)


class TestSinAnalisis(unittest.TestCase):
    def test_se_vuelve_a_leer_cuando_el_boe_publica_el_analisis(self):
        # Las plazas de esta convocatoria solo están en el resumen (notas) del análisis del BOE.
        with open(os.path.join(ROOT, "motor", "conjunto_prueba", "docs", "BOE-A-2026-21594.xml"), encoding="utf-8") as fh:
            completo = fh.read()
        self.assertFalse(boe.leer(completo)["sin_analisis"])
        temprano = sin_analisis(completo)
        self.assertTrue(boe.leer(temprano)["sin_analisis"])
        conn = diario.abrir(":memory:")
        recoger(conn, {"BOE-A-2026-21594": temprano}, {"BOE-A-2026-21594": temprano})
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM provisional").fetchone()[0], 1)
        antes = [dict(r) for r in conn.execute("SELECT slug FROM proceso")]
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), datetime.date(2026, 10, 20))
        self.assertIsNone(f["plazas_libre"])  # sin el análisis no hay cifra de plazas
        hoy = datetime.datetime.strptime(boe.leer(completo)["fecha_publicacion"], "%Y%m%d").date()
        # Siguiente ejecución, el BOE todavía no lo ha añadido: sigue pendiente.
        self.assertEqual(diario.revisar_provisionales(conn, lambda u: temprano, hoy=hoy), 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM provisional").fetchone()[0], 1)
        # Ya lo trae: se rehace con los datos del análisis y la misma dirección.
        self.assertEqual(diario.revisar_provisionales(conn, lambda u: completo, hoy=hoy), 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM provisional").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM documento WHERE referencia='BOE-A-2026-21594'").fetchone()[0], 1)
        self.assertEqual([dict(r) for r in conn.execute("SELECT slug FROM proceso")], antes)
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), hoy)
        self.assertEqual(f["plazas_libre"]["valor"], 5)

    def test_deja_de_reintentar_a_los_diez_dias(self):
        temprano = sin_analisis(xml("BOE-A-2026-23040"))
        conn = diario.abrir(":memory:")
        recoger(conn, {"BOE-A-2026-23040": temprano}, {"BOE-A-2026-23040": temprano})
        pub = datetime.datetime.strptime(boe.leer(temprano)["fecha_publicacion"], "%Y%m%d").date()
        diario.revisar_provisionales(conn, lambda u: temprano, hoy=pub + datetime.timedelta(days=11))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM provisional").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM proceso").fetchone()[0], 1)  # la ficha se queda


class TestNombresYOrganismo(unittest.TestCase):
    def test_nombre_de_la_ficha_desde_el_titulo(self):
        n = exportar.nombre_desde_titulo
        self.assertEqual(n("Resolución de 2 de noviembre de 2026, de la Universitat de València, por la que se convocan pruebas "
                           "selectivas de acceso, por el sistema general de acceso libre, a la Escala Técnica Superior de "
                           "Ingeniería, Infraestructuras e Instalaciones."),
                         "Escala Técnica Superior de Ingeniería, Infraestructuras e Instalaciones")
        self.assertEqual(n("Resolución de 27 de noviembre de 2026, de la Universidad de Salamanca, por la que se convoca proceso "
                           "selectivo para la provisión, por el sistema general de acceso libre, con reserva de plazas para "
                           "personas con discapacidad, de plazas de personal laboral del Grupo IVA."),
                         "Personal laboral del Grupo IVA")
        self.assertEqual(n("Resolución 430/38471/2026, de 19 de noviembre, de la Subsecretaría, por la que se convoca el proceso "
                           "selectivo para ingreso, por el sistema general de acceso libre, a la condición de personal "
                           "estatutario fijo en plazas de las categorías de Calefactor/a, de Carpintero/a, de Electricista."),
                         "Personal estatutario: Calefactor/a y otras categorías")

    def test_organismo_del_estado_con_su_ministerio(self):
        doc = {"titulo": "Resolución 400/38493/2026, de 4 de diciembre, de la Subsecretaría, por la que se convoca proceso selectivo.",
               "departamento": "MINISTERIO DE DEFENSA", "notas": [], "parrafos": [], "origen": "Estatal"}
        self.assertEqual(diario.organismo_y_lugar(doc)[0], "Ministerio de Defensa. Subsecretaría")
        doc = {"titulo": "Resolución de 3 de diciembre de 2026, del Ayuntamiento de Arico (Santa Cruz de Tenerife), referente a "
                         "la convocatoria para proveer una plaza.",
               "departamento": "ADMINISTRACIÓN LOCAL", "notas": [], "parrafos": [], "origen": "Local"}
        self.assertEqual(diario.organismo_y_lugar(doc)[0], "Ayuntamiento de Arico (Santa Cruz de Tenerife)")


class TestEstadoSinFecha(unittest.TestCase):
    def test_sin_fecha_limite_se_da_por_cerrada_a_los_45_dias(self):
        hoy = datetime.date(2026, 12, 20)
        self.assertEqual(exportar.estado(None, hoy, "2026-12-01"), "abierto_sin_fecha")
        self.assertEqual(exportar.estado(None, hoy, "2026-11-01"), "cerrado")
        self.assertEqual(exportar.estado({"valor": "2026-12-28"}, hoy, "2026-09-01"), "abierto")


class TestDirecciones(unittest.TestCase):
    def test_la_ficha_conserva_su_direccion_aunque_se_rehaga_el_registro(self):
        import json
        import tempfile
        raw = xml("BOE-A-2026-23040")
        with tempfile.TemporaryDirectory() as tmp:
            mapa, salida = os.path.join(tmp, "direcciones.json"), os.path.join(tmp, "fichas.json")
            conn = diario.abrir(":memory:")
            recoger(conn, {"BOE-A-2026-23040": raw}, {"BOE-A-2026-23040": raw})
            exportar.exportar(conn, salida, datetime.date(2026, 11, 1), direcciones=mapa)
            with open(salida, encoding="utf-8") as fh:
                primera = json.load(fh)["fichas"][0]["slug"]
            # Registro nuevo en el que la misma convocatoria recibe otra dirección (otras reglas, otro orden).
            conn = diario.abrir(":memory:")
            recoger(conn, {"BOE-A-2026-23040": raw}, {"BOE-A-2026-23040": raw})
            conn.execute("UPDATE proceso SET slug='otra-direccion-2026'")
            exportar.exportar(conn, salida, datetime.date(2026, 11, 2), direcciones=mapa)
            with open(salida, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh)["fichas"][0]["slug"], primera)
            self.assertEqual(conn.execute("SELECT slug FROM proceso").fetchone()[0], primera)


if __name__ == "__main__":
    unittest.main()
