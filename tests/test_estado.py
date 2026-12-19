"""Tests del lector del modelo común del Estado (motor/extractores/estado.py).

Los fixtures de tests/fixtures/estado son las convocatorias reales recortadas (sin los anexos de
promoción interna ni de instrucciones y con los párrafos que no usan las reglas acortados).
"""
import datetime
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from motor import diario, exportar  # noqa: E402
from motor.citas import Campo, validar  # noqa: E402
from motor.extractores import boe, estado  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures", "estado")
HOY = datetime.date(2026, 12, 19)


def xml(ident: str) -> str:
    with open(os.path.join(FIXTURES, f"{ident}.xml"), encoding="utf-8") as f:
        return f.read()


def recoger(xmls: dict[str, str]):
    fechas = {}
    for ident, raw in xmls.items():
        f = datetime.datetime.strptime(boe.leer(raw)["fecha_publicacion"], "%Y%m%d").date()
        fechas.setdefault(f, []).append({"id": ident, "url_xml": ident})
    conn = diario.abrir(":memory:")
    cuenta = diario.recolectar(conn, min(fechas), max(fechas), lambda d: (fechas.get(d, []), True),
                               lambda u: xmls[u])
    return conn, cuenta


def fichas(conn) -> list[dict]:
    return [exportar.ficha(conn, p, HOY) for p in conn.execute("SELECT * FROM proceso ORDER BY id")]


class TestVariosCuerpos(unittest.TestCase):
    """BOE-A-2026-24839: cinco cuerpos generales del Estado en un solo documento."""

    @classmethod
    def setUpClass(cls):
        cls.conn, cls.cuenta = recoger({"BOE-A-2026-24839": xml("BOE-A-2026-24839")})
        cls.fichas = {f["nombre"]: f for f in fichas(cls.conn)}

    def test_una_ficha_por_cuerpo_de_acceso_libre(self):
        self.assertEqual(self.cuenta["nuevo"], 1)
        self.assertEqual(sorted(self.fichas), [
            "Cuerpo General Administrativo de la Administración del Estado",
            "Cuerpo General Auxiliar de la Administración del Estado",
            "Cuerpo de Gestión de Sistemas e Informática de la Administración del Estado",
            "Cuerpo de Gestión de la Administración Civil del Estado",
            "Cuerpo de Técnicos Auxiliares de Informática de la Administración del Estado",
        ])
        for f in self.fichas.values():
            self.assertEqual([d["referencia"] for d in f["documentos"]], ["BOE-A-2026-24839"])

    def test_administrativo_como_en_el_boe(self):
        f = self.fichas["Cuerpo General Administrativo de la Administración del Estado"]
        p = f["puestos"][0]
        self.assertEqual(f["plazas_libre"]["valor"], 2077)  # 2.300 de ingreso libre menos 223 de reserva
        self.assertEqual(p["discapacidad"]["valor"], 223)
        self.assertIn("será de 2.300 plazas, de las que 223 se reservarán", p["discapacidad"]["cita"])
        self.assertEqual((p["grupo"]["valor"], p["grupo"]["confianza"]), ("C1", "verificado"))
        self.assertEqual((p["titulacion"]["valor"], p["titulacion"]["confianza"]), ("Bachiller o Técnico", "verificado"))
        self.assertEqual(f["tasa"]["valor"], 15.57)
        self.assertEqual(f["fecha_limite"]["valor"], "2026-12-28")
        self.assertEqual(f["temas"]["valor"], {"temas": 45, "bloques": 6})
        self.assertTrue(any("cien minutos" in x for x in f["examen"]["valor"]))
        self.assertTrue(any("70 preguntas" in x for x in f["examen"]["valor"]))
        self.assertTrue(any("tercio" in x for x in f["examen"]["valor"]))
        self.assertEqual(f["inscripcion"]["valor"], estado.IPS_URL)

    def test_cada_cuerpo_con_su_subgrupo_tasa_y_titulacion(self):
        esperado = {
            "Cuerpo General Auxiliar de la Administración del Estado": (1309, 141, "C2", 11.66, "Graduado en Educación Secundaria", 28),
            "Cuerpo de Técnicos Auxiliares de Informática de la Administración del Estado": (920, 183, "C1", 15.57, "Bachiller o Técnico", 34),
            "Cuerpo de Gestión de la Administración Civil del Estado": (1133, 122, "A2", 23.33, "Diplomado Universitario, Ingeniero Técnico, Arquitecto Técnico o Grado", 58),
            "Cuerpo de Gestión de Sistemas e Informática de la Administración del Estado": (368, 32, "A2", 23.33, "Diplomado Universitario, Ingeniero Técnico, Arquitecto Técnico o Grado", 58),
        }
        for nombre, (libre, disc, grupo, tasa, tit, temas) in esperado.items():
            f = self.fichas[nombre]
            p = f["puestos"][0]
            self.assertEqual((f["plazas_libre"]["valor"], p["discapacidad"]["valor"], p["grupo"]["valor"],
                              f["tasa"]["valor"], p["titulacion"]["valor"], f["temas"]["valor"]["temas"]),
                             (libre, disc, grupo, tasa, tit, temas), nombre)

    def test_los_datos_verificados_pasan_el_validador(self):
        texto = self.conn.execute("SELECT texto FROM documento").fetchone()[0]
        for c in self.conn.execute("SELECT nombre, valor, cita FROM campo WHERE confianza='verificado'"):
            v = __import__("json").loads(c["valor"])
            campo = validar(Campo(c["nombre"], v, "verificado", c["cita"]), texto)
            self.assertEqual(campo.confianza, "verificado", (c["nombre"], c["cita"][:80]))

    def test_correccion_llega_a_las_cinco_fichas(self):
        correccion = """<?xml version="1.0" encoding="UTF-8"?>
<documento><metadatos><identificador>BOE-A-2026-99998</identificador>
<origen_legislativo codigo="1">Estatal</origen_legislativo><departamento codigo="1">Ministerio</departamento>
<titulo>Resolución de 10 de diciembre de 2026, de la Secretaría de Estado de Función Pública, por la que se corrigen errores en la de 24 de noviembre de 2026.</titulo>
<fecha_publicacion>20261212</fecha_publicacion></metadatos>
<analisis><notas/><referencias><anteriores><anterior referencia="BOE-A-2026-24839"><palabra>CORRIGE</palabra><texto>errores</texto></anterior></anteriores></referencias>
<alertas><alerta codigo="140" orden="1">Oposiciones</alerta></alertas></analisis>
<texto><p>Advertidos errores en la Resolución de 24 de noviembre de 2026, se procede a su corrección.</p></texto></documento>"""
        conn, cuenta = recoger({"BOE-A-2026-24839": xml("BOE-A-2026-24839"), "BOE-A-2026-99998": correccion})
        self.assertEqual((cuenta["nuevo"], cuenta["posterior"]), (1, 1))
        for f in fichas(conn):
            self.assertEqual([d["papel"] for d in f["documentos"]], ["extracto", "correccion"], f["nombre"])
            self.assertEqual(f["avisos"], 1)


class TestUnSoloCuerpo(unittest.TestCase):
    def test_archivos_plazas_del_cuadro_tasa_general_y_titulacion(self):
        conn, _ = recoger({"BOE-A-2026-24535": xml("BOE-A-2026-24535")})
        [f] = fichas(conn)
        p = f["puestos"][0]
        # Cuadro «Turno libre · Número de plazas convocadas»: 79 de acceso general y 7 de reserva.
        self.assertEqual((f["plazas_libre"]["valor"], p["discapacidad"]["valor"]), (79, 7))
        self.assertEqual(f["plazas_libre"]["confianza"], "verificado")
        # «...para el sistema general de acceso libre será de 15,57 euros...; para promoción interna
        #  ... será, con carácter general de 7,79 euros»: solo cuenta el de acceso libre.
        self.assertEqual(f["tasa"]["valor"], 15.57)
        self.assertEqual((p["titulacion"]["valor"], p["titulacion"]["confianza"]), ("Bachiller o Técnico", "verificado"))
        # El programa suma tres secciones (Archivos, Bibliotecas, Museos): no se da un número de temas.
        self.assertIsNone(f["temas"])
        self.assertTrue(any("150 minutos" in x for x in f["examen"]["valor"]))
        self.assertFalse(any("75 preguntas" in x for x in f["examen"]["valor"]))  # examen de promoción interna

    def test_varias_categorias_con_tasa_por_subgrupo_no_inventa(self):
        conn, _ = recoger({"BOE-A-2026-25213": xml("BOE-A-2026-25213")})
        [f] = fichas(conn)
        self.assertIsNone(f["tasa"])  # 15,57 € para C1 y 11,66 € para C2: depende de la categoría
        self.assertIsNone(f["examen"])  # un examen distinto para cada categoría
        self.assertEqual(f["inscripcion"]["valor"], estado.IPS_URL)


class TestReglas(unittest.TestCase):
    def test_tasa_por_subgrupo_y_descarta_reducida(self):
        parrafos = [
            "Procesos selectivos correspondientes al Subgrupo C2:",
            "El importe de la tasa por derechos de examen será de 11,66 euros para el sistema general de acceso "
            "libre y de 5,83 euros para el sistema de promoción interna. El importe reducido para familias "
            "numerosas de categoría general será de 5,83 euros.",
            "Procesos selectivos correspondientes al Subgrupo C1:",
            "El importe de la tasa por derechos de examen será de 15,57 euros para el sistema general de acceso libre.",
        ]
        t = estado.tasas(parrafos)
        self.assertEqual({k: v.valor for k, v in t.items()}, {"C2": 11.66, "C1": 15.57})

    def test_titulacion_que_depende_de_la_especialidad_no_se_da(self):
        p = ["3.7 Las personas aspirantes deberán estar en posesión del título de Licenciatura o Grado en Derecho, "
             "si optan a las plazas de Juristas, y el título de Licenciatura o Grado en Psicología, si optan a las "
             "plazas de Psicólogos."]
        self.assertEqual(estado.titulaciones(p), {})

    def test_temas_con_numeracion_irregular_sin_dato(self):
        prog = ["I. Bloque", "1. Uno.", "2. Dos.", "3. Tres.", "5. Cinco.", "6. Seis."]
        self.assertEqual(estado.temas(prog).confianza, "sin_dato")
        prog = ["I. Bloque", "1. Uno.", "2. Dos.", "3. Tres.", "II. Otro", "1. Uno.", "2. Dos."]
        self.assertEqual(estado.temas(prog).valor, {"temas": 5, "bloques": 2})


if __name__ == "__main__":
    unittest.main()
