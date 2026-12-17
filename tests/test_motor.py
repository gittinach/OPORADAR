"""Tests del motor nuevo (fase 0): textos, validador de citas, calendario, extractor y registro."""
import datetime
import os
import sqlite3
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from motor import calendario, catalogo, citas, evaluar, registro, textos  # noqa: E402
from motor.citas import Campo  # noqa: E402
from motor.extractores import boe  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures", "boe")


def xml(ident: str) -> str:
    with open(os.path.join(FIXTURES, f"{ident}.xml"), encoding="utf-8") as f:
        return f.read()


class TestTextos(unittest.TestCase):
    def test_numeros(self):
        casos = {"93": 93, "1.140": 1140, "Noventa y tres": 93, "una": 1, "Cuarenta y siete": 47,
                 "mil doscientas": 1200, "veinte": 20, "plazas": None}
        for texto, esperado in casos.items():
            self.assertEqual(textos.numero_desde_texto(texto), esperado, texto)

    def test_euros(self):
        self.assertEqual(textos.euros_desde_texto("será de 15,57 euros."), 15.57)
        self.assertEqual(textos.euros_desde_texto("32 €"), 32.0)
        self.assertEqual(textos.euros_desde_texto("1.200,5 euros"), 1200.5)
        self.assertIsNone(textos.euros_desde_texto("sin importe"))


class TestCitas(unittest.TestCase):
    TEXTO = ("La tasa por derechos de examen\nserá de 15,57 euros. Se convocan Diez plazas "
             "de Técnico/a de Administración General, en turno «libre».")

    def test_cita_tolera_espacios_y_comillas(self):
        self.assertTrue(citas.cita_en_texto("derechos de examen será de 15,57 euros", self.TEXTO))
        self.assertTrue(citas.cita_en_texto('diez plazas de técnico/a de administración general, en turno "libre"', self.TEXTO))

    def test_cita_inventada_se_descarta(self):
        c = citas.validar(Campo("tasa", 20.0, "verificado", "La tasa será de 20 euros"), self.TEXTO)
        self.assertEqual(c.confianza, "sin_dato")
        self.assertIn("no aparece", c.notas[0])

    def test_valor_que_no_esta_en_la_cita_se_descarta(self):
        c = citas.validar(Campo("plazas_libre", 12, "verificado", "Diez plazas de Técnico/a"), self.TEXTO)
        self.assertEqual(c.confianza, "sin_dato")
        self.assertIn("no se lee", c.notas[0])

    def test_dato_correcto_pasa(self):
        c = citas.validar(Campo("plazas_libre", 10, "verificado", "Diez plazas de Técnico/a"), self.TEXTO)
        self.assertEqual((c.confianza, c.valor), ("verificado", 10))
        c = citas.validar(Campo("tasa", 15.57, "verificado", "será de 15,57 euros"), self.TEXTO)
        self.assertEqual(c.valor, 15.57)

    def test_fechas_en_cita(self):
        self.assertEqual(citas.fechas_en_cita("del 19 de noviembre al 2 de diciembre de 2026"),
                         {"2026-11-19", "2026-12-02"})


class TestCalendario(unittest.TestCase):
    def test_habiles_saltan_festivos_nacionales(self):
        # Publicado el jueves 17/12/2026: 25/12 y 1/1 son festivos.
        self.assertEqual(calendario.fin_de_plazo(datetime.date(2026, 12, 17), 10, "hábiles"),
                         datetime.date(2027, 1, 4))

    def test_naturales_que_acaban_en_domingo_pasan_al_lunes(self):
        # 3/11/2026 + 19 días naturales = domingo 22/11 → lunes 23/11.
        self.assertEqual(calendario.fin_de_plazo(datetime.date(2026, 11, 3), 19, "naturales"),
                         datetime.date(2026, 11, 23))

    def test_viernes_santo(self):
        self.assertTrue(calendario.es_festivo(datetime.date(2027, 3, 26)))


class TestExtractorBOE(unittest.TestCase):
    def test_reserva_de_discapacidad_no_cuenta_como_libre(self):
        res = boe.extraer(xml("BOE-A-2026-23212"))  # las notas dicen «Turno libre 2 plaza»
        self.assertEqual(len(res.puestos), 1)
        self.assertEqual(res.puestos[0].libre.valor, 1)
        self.assertEqual(res.puestos[0].discapacidad.valor, 1)
        self.assertEqual(res.plazas_libre.valor, 1)
        self.assertEqual(res.revision, [])

    def test_movilidad_y_promocion_no_cuentan(self):
        self.assertEqual(boe.extraer(xml("BOE-A-2026-26436")).plazas_libre.valor, 93)
        self.assertEqual(boe.extraer(xml("BOE-A-2026-23055")).plazas_libre.valor, 3)

    def test_solo_promocion_interna_no_es_abierta(self):
        self.assertFalse(boe.extraer(xml("BOE-A-2026-23046")).abierta)

    def test_plazo_que_depende_de_otro_boletin_no_inventa_fecha(self):
        res = boe.extraer(xml("BOE-A-2026-23045"))
        self.assertEqual(res.plazo.valor["desde"], "otra publicación")
        self.assertEqual(res.fecha_limite.confianza, "sin_dato")

    def test_fecha_explicita_es_verificada(self):
        res = boe.extraer(xml("BOE-A-2026-24147"))
        self.assertEqual((res.fecha_limite.valor, res.fecha_limite.confianza), ("2026-12-02", "verificado"))
        self.assertEqual(res.plazas_libre.confianza, "sin_dato")  # 1.140 es el total, no el turno libre

    def test_conflicto_con_las_notas_va_a_revision(self):
        raw = xml("BOE-A-2026-23040").replace("Turno libre 10 plazas", "Turno libre 15 plazas")
        res = boe.extraer(raw)
        self.assertEqual(res.plazas_libre.confianza, "sin_dato")
        self.assertTrue(res.revision)

    def test_conjunto_de_prueba_sin_errores(self):
        cuenta, detalle = evaluar.evaluar()
        errores = [d for d in detalle if d[2] == "error"]
        self.assertEqual(errores, [])

    def test_muestra_nueva_sin_datos_equivocados(self):
        """En la muestra de 100 se toleran vacíos, pero nunca un dato distinto del real
        ni una convocatoria abierta descartada."""
        cuenta, detalle = evaluar.evaluar(evaluar.MUESTRA, evaluar.MUESTRA_DOCS)
        self.assertEqual(sum(cuenta["abierta"].values()), 100)
        self.assertEqual([d for d in detalle if d[2] == "error"], [])

    def test_descartes_por_titulo(self):
        d = boe.descartar_por_titulo
        self.assertEqual(d("Orden EFD/968/2026, por la que se aprueba el temario de la fase de oposición"),
                         "aprobación de temario")
        self.assertIsNotNone(d("convocatoria de procedimiento selectivo para el acceso a los Cuerpos de Catedráticos de Enseñanza Secundaria"))
        self.assertIsNotNone(d("procedimiento selectivo de acceso al Cuerpo de Inspectores de Educación"))
        self.assertIsNotNone(d("se convoca la provisión de plaza de Magistrado/a de la Sala Cuarta del Tribunal Supremo"))
        self.assertEqual(d("proceso selectivo para ingreso, por promoción interna, en el grupo I2"), "solo promoción interna")
        # Mixtas y abiertas siguen pasando.
        self.assertIsNone(d("proceso selectivo para ingreso, por el sistema general de acceso libre y promoción interna, en la Escala"))
        self.assertIsNone(d("referente a la convocatoria para proveer varias plazas."))
        self.assertIsNone(d("proceso selectivo para ingreso en el Cuerpo de Profesores de Enseñanza Secundaria"))


class TestPlazoYNotas(unittest.TestCase):
    """Redacciones del Estado y las universidades (registro real, dic 2026)."""

    def _res(self, parrafos, notas=(), titulo="Resolución por la que se convoca proceso selectivo"):
        import datetime
        doc = {"titulo": titulo, "notas": list(notas), "parrafos": list(parrafos)}
        texto = "\n".join([titulo, *notas, *parrafos])
        return doc, boe.Resultado("BOE-A-2026-1", datetime.date(2026, 12, 7), texto, True, "")

    def test_plazo_estado_desde_boe(self):
        doc, res = self._res(["La presentación de solicitudes se realizará en el plazo de veinte días hábiles "
                              "contados a partir del día siguiente al de la fecha de publicación de esta "
                              "convocatoria en el «Boletín Oficial del Estado»."])
        self.assertTrue(boe.plazo_por_frases(doc, res))
        self.assertEqual(res.plazo.valor, {"dias": 20, "tipo": "hábiles", "desde": "BOE"})
        self.assertEqual(res.fecha_limite.confianza, "calculado")

    def test_plazo_desde_otro_boletin_sin_fecha(self):
        doc, res = self._res(["3.1 El plazo de presentación de solicitudes será de diez días hábiles contados a "
                              "partir del siguiente al de la publicación de esta convocatoria en el «Diari Oficial "
                              "de la Generalitat Valenciana»."])
        self.assertTrue(boe.plazo_por_frases(doc, res))
        self.assertEqual(res.plazo.valor["desde"], "otra publicación")
        self.assertEqual(res.fecha_limite.confianza, "sin_dato")

    def test_plazo_de_otro_tramite_no_cuenta(self):
        doc, res = self._res(["Las personas excluidas dispondrán de un plazo de diez días hábiles, contados a partir "
                              "del día siguiente al de la publicación de la resolución en el «Boletín Oficial del "
                              "Estado», para subsanar el defecto que haya motivado su exclusión."])
        self.assertFalse(boe.plazo_por_frases(doc, res))

    def test_plazo_en_meses(self):
        import datetime
        from motor.calendario import fin_de_plazo_meses
        doc, res = self._res(["El plazo de presentación de solicitudes será de un mes a contar desde el siguiente "
                              "al de la publicación de esta resolución en el «Boletín Oficial del Estado»."])
        self.assertTrue(boe.plazo_por_frases(doc, res))
        self.assertEqual(res.plazo.valor["meses"], 1)
        self.assertEqual(res.fecha_limite.valor, "2027-01-07")
        self.assertEqual(fin_de_plazo_meses(datetime.date(2026, 1, 31), 1), datetime.date(2026, 3, 2))

    def test_plazas_del_resumen_solo_con_turno_libre(self):
        doc, _ = self._res([], ["Convocatoria. Turno libre 182 plazas. Promoción interna 2 plazas"])
        self.assertEqual(boe.plazas_de_notas(doc).valor, 182)
        doc, _ = self._res([], ["Convocatoria. Tuno libre: Subgrupo A1. 1 plaza."])
        self.assertEqual(boe.plazas_de_notas(doc).valor, 1)
        doc, _ = self._res([], ["Convocatoria. 210 plazas"])  # el total puede incluir la reserva
        self.assertIsNone(boe.plazas_de_notas(doc))


class TestCatalogo(unittest.TestCase):
    def test_variantes_del_mismo_cuerpo(self):
        for n in ("Auxiliar Administrativo/a", "Aux. administrativo", "Auxiliar de Administración General"):
            self.assertEqual(catalogo.cuerpo_de(n).clave, "auxiliar-administrativo", n)
        self.assertEqual(catalogo.cuerpo_de("Administrativo/a").clave, "administrativo")
        self.assertEqual(catalogo.cuerpo_de("Agente de la Policía Local").clave, "policia-local")
        self.assertEqual(catalogo.cuerpo_de("Cuerpo de Tramitación Procesal y Administrativa").clave,
                         "tramitacion-procesal")

    def test_lo_especifico_gana_a_lo_general(self):
        self.assertEqual(catalogo.cuerpo_de("Arquitecto/a Técnico/a").clave, "arquitecto-tecnico")
        self.assertEqual(catalogo.cuerpo_de("Técnico/a medio ingeniero/a").clave, "tecnico-medio")

    def test_titulacion_orientativa(self):
        self.assertEqual(catalogo.titulacion_orientativa("C2"), "Graduado en ESO")
        self.assertIsNone(catalogo.cuerpo_de("Dato sin sentido"))


class TestRegistro(unittest.TestCase):
    def test_guardar_extraccion(self):
        conn = registro.abrir()
        res = boe.extraer(xml("BOE-A-2026-23040"))
        pid = registro.guardar_extraccion(conn, res, "Ayuntamiento de Móstoles", "Local",
                                          "Técnico/a de Administración General")
        proc = conn.execute("SELECT * FROM proceso WHERE id=?", (pid,)).fetchone()
        self.assertEqual(proc["slug"], "tecnico-a-de-administracion-general-ayuntamiento-de-mostoles-2026")
        self.assertEqual(registro.campo_vigente(conn, pid, "fecha_limite")["valor"], "2026-11-23")
        self.assertEqual(registro.campo_vigente(conn, pid, "plazas_libre")["valor"], 10)
        # Guardar dos veces el mismo documento no lo duplica.
        self.assertEqual(registro.guardar_documento(conn, "BOE", res.referencia, "2026-11-03", res.texto),
                         conn.execute("SELECT id FROM documento").fetchone()["id"])

    def test_verificado_sin_cita_lo_rechaza_la_base(self):
        conn = registro.abrir()
        pid = registro.crear_proceso(conn, "Organismo", "Estatal", "Prueba", 2026)
        with self.assertRaises(sqlite3.IntegrityError):
            registro.guardar_campo(conn, pid, Campo("tasa", 10.0, "verificado", "", "test"), None)


if __name__ == "__main__":
    unittest.main()


class TestDiario(unittest.TestCase):
    """Recolector diario sin red: sumarios y XML salen de los fixtures."""

    def _recoger(self, xmls: dict[str, str]):
        import datetime
        from motor import diario
        fechas = {}
        for ident, raw in xmls.items():
            f = datetime.datetime.strptime(boe.leer(raw)["fecha_publicacion"], "%Y%m%d").date()
            fechas.setdefault(f, []).append({"id": ident, "url_xml": ident})
        conn = diario.abrir(":memory:")
        cuenta = diario.recolectar(conn, min(fechas), max(fechas),
                                   lambda d: (fechas.get(d, []), True), lambda u: xmls[u])
        return conn, cuenta

    def test_crea_ficha_con_datos_orientativos(self):
        conn, cuenta = self._recoger({"BOE-A-2026-23040": xml("BOE-A-2026-23040")})
        self.assertEqual(cuenta["nuevo"], 1)
        from motor import exportar
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(),
                           __import__("datetime").date(2026, 11, 1))
        self.assertEqual(f["plazas_libre"]["valor"], 10)
        self.assertEqual(f["puestos"][0]["grupo"]["valor"], "A1")
        self.assertEqual(f["puestos"][0]["sueldo_base"]["confianza"], "orientativo")
        self.assertEqual(f["estado"], "abierto")

    def test_no_se_descarga_dos_veces(self):
        from motor import diario
        conn, _ = self._recoger({"BOE-A-2026-23040": xml("BOE-A-2026-23040")})
        self.assertTrue(diario.ya_visto(conn, "BOE-A-2026-23040"))

    def test_correccion_actualiza_la_misma_ficha(self):
        original = xml("BOE-A-2026-23040")
        doc = boe.leer(original)
        correccion = original.replace(doc["id"], "BOE-A-2026-99999").replace(
            "<anteriores/>", "").replace(
            "<referencias>", '<referencias><anteriores><anterior referencia="BOE-A-2026-23040">'
            '<palabra>AMPLÍA</palabra><texto>el plazo</texto></anterior></anteriores>', 1)
        correccion = correccion.replace(doc["fecha_publicacion"], "20261201", 1)
        self.assertIn('referencia="BOE-A-2026-23040"', correccion)
        conn, cuenta = self._recoger({"BOE-A-2026-23040": original, "BOE-A-2026-99999": correccion})
        self.assertEqual((cuenta["nuevo"], cuenta["posterior"]), (1, 1))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM proceso").fetchone()[0], 1)
        papeles = [r[0] for r in conn.execute("SELECT papel FROM anuncio ORDER BY documento_id")]
        self.assertEqual(papeles, ["extracto", "ampliacion"])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM revision WHERE motivo LIKE 'acto posterior%'").fetchone()[0], 1)

    def test_genera_web_estatica(self):
        import datetime, json, os, tempfile
        from motor import exportar, web
        conn, _ = self._recoger({"BOE-A-2026-23040": xml("BOE-A-2026-23040")})
        with tempfile.TemporaryDirectory() as tmp:
            fj = os.path.join(tmp, "fichas.json")
            exportar.exportar(conn, fj, datetime.date(2026, 11, 1))
            slug = json.load(open(fj, encoding="utf-8"))["fichas"][0]["slug"]
            n = web.generar(fj, os.path.join(tmp, "web"), datetime.date(2026, 11, 1))
            self.assertEqual(n, 1)
            pagina = open(os.path.join(tmp, "web", "o", slug + ".html"), encoding="utf-8").read()
            self.assertIn("BOE-A-2026-23040", pagina)
            self.assertIn("Orientativo", pagina)
            self.assertIn(slug, open(os.path.join(tmp, "web", "index.html"), encoding="utf-8").read())

    def test_tasa_solo_con_un_importe(self):
        from motor import diario
        self.assertEqual(diario.extraer_tasa("abonar los derechos de examen, que se estipulan en 36 euros").valor, 36.0)
        self.assertEqual(diario.extraer_tasa("tasa de 15,57 euros. Para el grupo C2 la tasa será de 11,67 euros").confianza,
                         "sin_dato")
        self.assertEqual(diario.extraer_tasa("sin importes").confianza, "sin_dato")
