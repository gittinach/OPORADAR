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
        # Se da lo que dicen los párrafos de la convocatoria, se avisa en la ficha y va a revisión.
        self.assertEqual((res.plazas_libre.valor, res.plazas_libre.confianza), (10, "calculado"))
        self.assertTrue(any("resumen del BOE dice 15" in n for n in res.plazas_libre.notas))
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


class TestCido(unittest.TestCase):
    """Cataluña: emparejar con el CIDO sin red (respuestas con la forma real de la API, dic 2026)."""

    def _registro(self, puestos=(("Agente de la Policía Local", 2),)):
        import datetime
        from motor import diario, registro
        conn = diario.abrir(":memory:")
        pid = registro.crear_proceso(conn, "Ayuntamiento de Puigcerdà (Girona)", "Local", puestos[0][0], 2026)
        conn.execute("UPDATE proceso SET ccaa='Cataluña', provincia='Girona' WHERE id=?", (pid,))
        texto = ("Resolución de 1 de diciembre de 2026, del Ayuntamiento de Puigcerdà (Girona), referente a la "
                 "convocatoria para proveer varias plazas.\nBases de la convocatoria en: «Boletín Oficial de la "
                 "Provincia de Girona» núm. 214, de 6 de noviembre de 2026")
        doc = registro.guardar_documento(conn, "BOE", "BOE-A-2026-1", "2026-12-04", texto)
        conn.execute("INSERT INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,'extracto')", (pid, doc))
        for denom, libre in puestos:
            conn.execute("INSERT INTO puesto (proceso_id, denominacion, libre) VALUES (?,?,?)", (pid, denom, libre))
        return conn, pid, datetime

    def _get(self, plazas, documentos):
        import json

        def get(url):
            if "oposicions?" in url:
                return json.dumps({"data": [{"id": a["id"], "attributes": a} for a in plazas]}).encode()
            if url.endswith("/documents"):
                return json.dumps({"data": [{"attributes": d} for d in documentos[url.split("/")[-2]]]}).encode()
            return b"%PDF-1.4 falso"
        return get

    PLAZA = {"id": "22450110", "institucioDesenvolupat": "Ajuntament de Puigcerdà", "titol": "2 places d'Agent de la Policia Local",
             "borsaTreball": False, "grupTitulacio": "C1 - Batxillerat, FP 2n grau, cicles formatius grau superior",
             "titulacioRequerida": "Batxillerat, de tècnic/a o un altre d'equivalent o superior", "numPlaces": 2,
             "dataFinalitzacio": None, "estat": "Termini obert", "urlCido": "https://cido.diba.cat/oposicions/22450110"}
    BASES = {"butlleti": "BOPG", "numButlleti": 214, "dataPublicacio": "2026-11-06", "fase": "Bases específiques",
             "resum": "Bases", "urlPdf": "https://ssl4.ddgi.cat/bopV1/pdf/2026/214/202621409374.pdf",
             "urlHtml": "https://ssl4.ddgi.cat/bopV1/pdf/2026/214/202621409374.pdf"}

    def test_empareja_y_lee_la_tasa_de_las_bases(self):
        from unittest import mock
        from motor import exportar, registro
        from motor.fuentes import cido
        conn, pid, datetime = self._registro()
        bases = "3.4 Drets d'examen. Per poder participar les persones aspirants hauran de satisfer la taxa de 22.00€."
        with mock.patch.object(cido, "texto_pdf", return_value=bases):
            r = cido.enriquecer(conn, datetime.date(2026, 12, 10), self._get([self.PLAZA], {"22450110": [self.BASES]}), 0)
        self.assertEqual((r["emparejadas"], r["puestos"]), (1, 1))
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), datetime.date(2026, 12, 10))
        g = f["puestos"][0]["grupo"]
        self.assertEqual((g["valor"], g["confianza"], g["fuente"]), ("C1", "verificado", "CIDO"))
        self.assertEqual(f["puestos"][0]["titulacion"]["confianza"], "verificado")
        self.assertEqual((f["tasa"]["valor"], f["tasa"]["fuente"]), (22.0, "BOPG"))
        self.assertTrue(f["bases"])
        self.assertEqual(registro.campo_vigente(conn, pid, "fecha_limite"), None)

    def test_bases_sin_tasa_lo_dicen(self):
        from unittest import mock
        from motor import exportar
        from motor.fuentes import cido
        conn, pid, datetime = self._registro()
        with mock.patch.object(cido, "texto_pdf", return_value="Bases del procés selectiu. Requisits: batxillerat. " * 100):
            cido.enriquecer(conn, datetime.date(2026, 12, 10), self._get([self.PLAZA], {"22450110": [self.BASES]}), 0)
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), datetime.date(2026, 12, 10))
        self.assertIsNone(f["tasa"])
        self.assertEqual(f["tasa_nota"]["fuente"], "BOPG")

    def test_un_extracto_no_sirve_para_decir_que_no_hay_tasa(self):
        from unittest import mock
        from motor import exportar
        from motor.fuentes import cido
        conn, pid, datetime = self._registro()
        with mock.patch.object(cido, "texto_pdf", return_value="Anunci. Les bases íntegres es poden consultar a la seu electrònica."):
            cido.enriquecer(conn, datetime.date(2026, 12, 10), self._get([self.PLAZA], {"22450110": [self.BASES]}), 0)
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), datetime.date(2026, 12, 10))
        self.assertIsNone(f["tasa_nota"])
        self.assertTrue(f["bases"])

    def test_sin_las_mismas_bases_no_empareja(self):
        from motor.fuentes import cido
        conn, pid, datetime = self._registro()
        otras = dict(self.BASES, dataPublicacio="2026-10-01")
        r = cido.enriquecer(conn, datetime.date(2026, 12, 10), self._get([self.PLAZA], {"22450110": [otras]}), 0)
        self.assertEqual(r["emparejadas"], 0)

    def test_puestos_ambiguos_no_se_emparejan(self):
        from motor.fuentes import cido
        puestos = [{"denominacion": "Técnico/a medio/a", "libre": 1}, {"denominacion": "Técnico/a medio/a de gestión", "libre": 1}]
        cands = [{"titol": "1 plaça de Tècnic mitjà", "numPlaces": 1}, {"titol": "1 plaça de Tècnic mitjà", "numPlaces": 1}]
        self.assertEqual(cido.emparejar_puestos(puestos, cands), [])

    def test_bases_citadas_y_grupo(self):
        import datetime
        from motor.fuentes import cido
        t = "Bases de la convocatoria en: «Diari Oficial de la Generalitat de Catalunya» núm. 9800, de 4 de noviembre de 2026"
        self.assertEqual(cido.bases_citadas(t), [("DOGC", datetime.date(2026, 11, 4))])
        self.assertEqual(cido.grupo_cido("Agrupacions professionals sense requisit de titulació"), "AP")
        self.assertEqual(cido.grupo_cido("A2 - Grau universitari"), "A2")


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
        sal = f["puestos"][0]["salario"]
        self.assertEqual((sal["nivel"], sal["valor"], sal["confianza"]), (20, 26059.12, "orientativo"))
        from motor import web
        r = web.resumen(f, __import__("datetime").date(2026, 11, 1))
        self.assertEqual((r["su"], r["sb"]), (26059.12, 0))
        html = web.pagina_ficha(f, __import__("datetime").date(2026, 11, 1))
        self.assertIn("Salario bruto anual mínimo", html)
        self.assertIn("nivel 20", html)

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


class TestBoletines(unittest.TestCase):
    """Madrid (BOCM) y Baleares (BOIB) sin red, con la forma real de sus páginas (dic 2026)."""

    SUMARIO = ('<sumario><diario><seccion nombre="III. ADMINISTRACIÓN LOCAL AYUNTAMIENTOS">'
               '<organismo nombre="SOTO DEL REAL"><disposicion><identificador>BOCM-20261116-95</identificador>'
               '<titulo>– Soto del Real. Ofertas de empleo. Proceso selectivo</titulo><url_html>https://www.bocm.es/bocm-20261116-95</url_html>'
               '<url_xml>https://www.bocm.es/boletin/CM_Orden_BOCM/2026/11/16/BOCM-20261116-95.xml</url_xml></disposicion>'
               '<disposicion><identificador>BOCM-20261116-96</identificador><titulo>– Soto del Real. Urbanismo. Plan parcial</titulo>'
               '<url_html>https://www.bocm.es/bocm-20261116-96</url_html>'
               '<url_xml>https://www.bocm.es/boletin/CM_Orden_BOCM/2026/11/16/BOCM-20261116-96.xml</url_xml></disposicion>'
               '</organismo></seccion></diario></sumario>')
    ANUNCIO = ('<documento><metadatos><titulo>Soto del Real. Ofertas de empleo</titulo></metadatos><texto>AYUNTAMIENTO DE SOTO DEL REAL\n'
               'Se convoca una plaza de Ayudante de Servicios Múltiples, personal laboral fijo.\nTasa: 7,00 euros.\n'
               'Las bases íntegras se publican en la sede electrónica.</texto></documento>')
    SECCION = ('<div class="container-contenido" id="info"><h2>Sección II. Autoridades y personal</h2>'
               '<h3>Subsección primera. Nombramientos</h3><h3 class="organisme"><strong>AYUNTAMIENTO DE CAPDEPERA</strong></h3>'
               '<ul class="resolucions"><li><p>Nombramiento de un técnico de administración general</p>'
               '<a rel="bookmark" href="https://www.caib.es/eboibfront/es/2026/12321/719300/nombramiento" class="html">HTML</a></li></ul>'
               '<h3>Subsección segunda. Oposiciones y concursos</h3>'
               '<h3 class="organisme">CONSEJO INSULAR DE MALLORCA<strong>INSTITUTO MALLORQUÍN DE ASUNTOS SOCIALES</strong></h3>'
               '<ul class="resolucions"><li><p>Convocatoria de una plaza de trabajador/a social</p>'
               '<a rel="bookmark" href="https://www.caib.es/eboibfront/es/2026/12321/719301/convocatoria" class="html">HTML</a></li></ul>'
               '<h3 class="organisme"><strong>AYUNTAMIENTO DE CAPDEPERA</strong></h3><ul class="resolucions"><li>'
               '<p>Bases que regirán la convocatoria para la cobertura de tres plazas de técnico de administración general</p>'
               '<a rel="bookmark" href="https://www.caib.es/eboibfront/es/2026/12321/719302/bases-que-regiran" class="html">HTML</a></li></ul></div>')

    def _registro(self, organismo, ccaa, puesto, cita):
        import datetime
        from motor import diario, registro
        conn = diario.abrir(":memory:")
        pid = registro.crear_proceso(conn, organismo, "Local", puesto, 2026)
        conn.execute("UPDATE proceso SET ccaa=? WHERE id=?", (ccaa, pid))
        doc = registro.guardar_documento(conn, "BOE", "BOE-A-2026-2", "2026-12-04", "Resolución.\nBases de la convocatoria en: " + cita)
        conn.execute("INSERT INTO anuncio (proceso_id, documento_id, papel) VALUES (?,?,'extracto')", (pid, doc))
        conn.execute("INSERT INTO puesto (proceso_id, denominacion, libre) VALUES (?,?,1)", (pid, puesto))
        return conn, pid, datetime.date(2026, 12, 10)

    def test_bocm_elige_el_anuncio_del_organismo_y_saca_la_tasa(self):
        from motor import exportar
        from motor.fuentes import bases, bocm
        conn, pid, hoy = self._registro("Ayuntamiento de Soto del Real (Madrid)", "Comunidad de Madrid", "Ayudante de Servicios Múltiples",
                                        "«Boletín Oficial de la Comunidad de Madrid» núm. 315, de 16 de noviembre de 2026")
        pedidas = []

        def get(url):
            pedidas.append(url)
            if url.endswith("BOCM-20261116315.xml"):
                raise OSError("404")          # el BOE cita mal el número: se busca el del día en la portada
            if url == "https://www.bocm.es/":
                return b'{"16_11_2026":{"nid":"968004"}}'
            if url.endswith("/node/968004"):
                return b'<a href="/boletin/CM_Boletin_BOCM/2026/11/16/BOCM-20261116275.xml">XML</a>'
            return (self.SUMARIO if "CM_Boletin" in url else self.ANUNCIO).encode()
        r = bases.enriquecer(conn, bocm, hoy, get, 0)
        self.assertEqual((r["con_bases"], r["tasa"], r["sin_tasa"]), (1, 1, 0))
        self.assertFalse(any(u.endswith("-96.xml") for u in pedidas))
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), hoy)
        self.assertEqual((f["tasa"]["valor"], f["tasa"]["fuente"]), (7.0, "BOCM"))
        self.assertEqual(f["bases"], "https://www.bocm.es/bocm-20261116-95")
        self.assertEqual(bases.enriquecer(conn, bocm, hoy, get, 0)["fichas"], 0)   # no se repite

    def test_bocm_otro_puesto_no_se_une(self):
        from motor.fuentes import bases, bocm
        conn, pid, hoy = self._registro("Ayuntamiento de Soto del Real (Madrid)", "Comunidad de Madrid", "Arquitecto/a",
                                        "«Boletín Oficial de la Comunidad de Madrid» núm. 275, de 16 de noviembre de 2026")
        r = bases.enriquecer(conn, bocm, hoy, lambda u: (self.SUMARIO if "CM_Boletin" in u else self.ANUNCIO).encode(), 0)
        self.assertEqual(r["con_bases"], 0)
        self.assertEqual(len(r["motivos"]["sin un anuncio claro que nombre el puesto"]), 1)

    def test_boib_seccion_de_oposiciones_y_derecho_de_examen(self):
        from motor import exportar
        from motor.fuentes import bases, boib
        res = boib.resoluciones(self.SECCION)
        self.assertEqual([(x["organismo"], x["padre"], x["id"]) for x in res],
                         [("INSTITUTO MALLORQUÍN DE ASUNTOS SOCIALES", "CONSEJO INSULAR DE MALLORCA", "BOIB-12321-719301"),
                          ("AYUNTAMIENTO DE CAPDEPERA", "", "BOIB-12321-719302")])
        conn, pid, hoy = self._registro("Ayuntamiento de Capdepera (Illes Balears)", "Illes Balears", "Técnico/a Administración General",
                                        "«Boletín Oficial de Islas Baleares» núm. 108, de 29 de agosto de 2026")
        cuerpo = ("<p>PRIMERA. Objeto</p>" + "<p>Temario: las tasas y precios públicos locales.</p>" * 90 +
                  "<p>c) Justificante del pago de derecho de examen, que asciende a la cantidad de 40,00 euros.</p>")

        def get(url):
            if url.endswith("/mes/7"):
                return b'<a class="ordinario" href="/eboibfront/es/2026/12321/" title="BOIB ordinario del dia 29">29</a>'
            if url.endswith("/12321/"):
                return ('<title>BOIB Núm. 108 - 29 / Agosto / 2026</title>'
                        '<a href="/eboibfront/es/2026/12321/seccion-ii-autoridades-y-personal/473">II</a>').encode()
            if "seccion-ii" in url:
                return self.SECCION.encode()
            return f'<nav>menú</nav><div class="container-contenido" id="info">{cuerpo}</div><footer>pie</footer>'.encode()
        r = bases.enriquecer(conn, boib, hoy, get, 0)
        self.assertEqual((r["con_bases"], r["tasa"]), (1, 1))
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), hoy)
        self.assertEqual((f["tasa"]["valor"], f["tasa"]["fuente"]), (40.0, "BOIB"))

    def test_unas_bases_por_plaza(self):
        from motor.fuentes import bases
        c = [{"titulo": "Convocatoria para cubrir dos plazas de administrativo/a", "id": 1},
             {"titulo": "Convocatoria para cubrir diez plazas vacantes de limpiador/a", "id": 2},
             {"titulo": "Convocatoria de una plaza de arquitecto/a", "id": 3}]
        dos = bases.elegir(c, ["Administrativo/a", "Limpiadores"], lambda d: "texto")
        self.assertEqual([d["id"] for d, _ in dos], [1, 2])
        self.assertEqual(bases.elegir(c[:1] * 2, ["Administrativo/a", "Limpiador/a"], lambda d: "texto"), [])

    def test_revisa_las_notas_antiguas(self):
        from motor import exportar, registro
        from motor.citas import Campo
        from motor.fuentes import bases
        conn, pid, hoy = self._registro("Ayuntamiento de X (Madrid)", "Comunidad de Madrid", "Arquitecto/a", "«BOCM» de 1 de enero de 2026")
        doc = registro.guardar_documento(conn, "BOCM", "BOCM-1", "2026-01-01", "Las bases están expuestas íntegramente en la sede electrónica.")
        registro.guardar_campo(conn, pid, Campo("tasa", None, "sin_dato", "", "regla:bases_sin_tasa@1"), doc)
        self.assertEqual(bases.revisar_notas(conn), 1)
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), hoy)
        self.assertIsNone(f["tasa_nota"])
        self.assertEqual(bases.revisar_notas(conn), 0)

    def test_citas_del_boletin(self):
        import datetime
        from motor.fuentes import bases, bocm
        t = ("En el «Boletín Oficial de la Comunidad de Madrid» número 255, de 26 de octubre de 2026, se han publicado las bases.\n"
             "Rectificadas en el «Boletín Oficial de la Comunidad de Madrid» número 270, de 10 de noviembre de 2026.")
        self.assertEqual(bases.citadas(t, bocm.BOLETIN_RX)[0], (255, datetime.date(2026, 10, 26)))
        self.assertEqual(bases.clave("Ayuntamiento de Las Rozas de Madrid (Madrid)"), bases.clave("LAS ROZAS DE MADRID"))


class TestBop(unittest.TestCase):
    """Sevilla, Granada y A Coruña sin red, con la forma real de sus páginas (dic 2026)."""

    DIA_SAGA = ('<ul><li class="elementoListado pagina_1 sin_imagen" data-tipo="Anuncio"><div class="contenido_elemento">'
                '<a href="/publica/buscador-anuncios/anuncio/Aprobacion-inicial-presupuesto/" title="Aprobación inicial del presupuesto" '
                'class="enlace_elemento">Ir al detalle</a><h3 class="titulo_elemento">Aprobación inicial del presupuesto</h3>'
                '<div class="campoPersonalizado campo_1"><div class="container"> Alcalá de Guadaira</div></div>'
                '<div class="campoPersonalizado campo_3"> BOP-SE-2026-206003</div></div></li>'
                '<li class="elementoListado pagina_1 sin_imagen" data-tipo="Anuncio"><div class="contenido_elemento">'
                '<a href="/publica/buscador-anuncios/anuncio/Bases-Asesor-Juridico/" title="Bases generales y específicas de la convocatoria '
                'para la provisión, en turno libre, de una plaza de Asesor Jurídico" class="enlace_elemento">Ir al detalle</a>'
                '<div class="campoPersonalizado campo_1"><div class="container"> Alcalá de Guadaira</div></div>'
                '<div class="campoPersonalizado campo_3"> BOP-SE-2026-206004</div></div></li></ul>')
    DIA_CORUNA = ('<input type="hidden" id="rutaRelativa" value="/publicado/2026/10/15"/><h1 class = "administracion">Administración Local</h1>'
                  '<div id ="725198" class = "bloqueAnuncio"><h3 class = "tituloEdicto">Oleiros</h3><h4 class = "tituloEdicto">Persoal</h4>'
                  '<p class = "resumenSumario"><a href = "2026_0000006552.pdf" target="_blank" title = "Ver texto completo">\n2026/6552</a> '
                  '<a href = "2026_0000006552.pdf" target="_blank" title = "Ver texto completo">Convocatoria e bases para cubrir unha praza de '
                  'enxeñeiro/a técnico/a\n</a></p></div>'
                  '<div id ="725199" class = "bloqueAnuncio"><h3 class = "tituloEdicto">Oleiros</h3><h4 class = "tituloEdicto">Área Económica</h4>'
                  '<p class = "resumenSumario"><a href = "2026_0000006562.pdf" title = "Ver texto completo">2026/6562</a> '
                  '<a href = "2026_0000006562.pdf" title = "Ver texto completo">Aprobación padróns taxa de sumidoiro</a></p></div>')

    def _registro(self, organismo, puesto, cita):
        return TestBoletines._registro(self, organismo, "x", puesto, cita)

    def test_sevilla_lee_el_pdf_del_anuncio(self):
        from unittest import mock
        from motor import exportar
        from motor.fuentes import bases, bop, cido
        conn, pid, hoy = self._registro("Ayuntamiento de Alcalá de Guadaíra (Sevilla)", "Asesor/a Jurídico/a",
                                        "«Boletín Oficial de la Provincia de Sevilla» núm. 206, de 23 de octubre de 2026")
        pedidas = []

        def get(url):
            pedidas.append(url)
            if "consulta-de-bops" in url:
                return self.DIA_SAGA.encode()
            return b'<a href="/export/sites/bop/.galleries/Documentos-Anuncios-en-PDF/firmado-1.pdf">PDF</a>'
        largo = "BASES      de una plaza de Asesor/a Jurídico/a\n" + "Tema: el municipio.\n" * 900 + "DERECHOS DE EXAMEN        Tarifa I: 24,67 euros\n"
        with mock.patch.object(cido, "texto_pdf", return_value=largo):
            r = bases.enriquecer(conn, bop.sevilla, hoy, get, 0)
        self.assertEqual((r["con_bases"], r["tasa"]), (1, 1))
        self.assertIn("https://bopsevilla.dipusevilla.es/publica/consulta-de-bops/buscador/BOP-23-10-2026/", pedidas)
        self.assertIn("https://bopsevilla.dipusevilla.es/export/sites/bop/.galleries/Documentos-Anuncios-en-PDF/firmado-1.pdf", pedidas)
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), hoy)
        self.assertEqual((f["tasa"]["valor"], f["tasa"]["fuente"]), (24.67, "BOP Sevilla"))
        guardado = conn.execute("SELECT texto FROM documento WHERE fuente='BOP Sevilla'").fetchone()["texto"]
        self.assertLess(len(guardado), 6000)                 # se guarda el arranque y el pasaje de la tasa
        self.assertIn("Tarifa I: 24,67 euros", guardado)
        self.assertEqual(bases.enriquecer(conn, bop.granada, hoy, get, 0)["fichas"], 0)   # otro boletín no la toca

    def test_coruna_en_gallego(self):
        from motor import exportar
        from motor.fuentes import bases, bop
        conn, pid, hoy = self._registro("Ayuntamiento de Oleiros (A Coruña)", "Ingeniero/a Técnico/a",
                                        "«Boletín Oficial de la Provincia de A Coruña» núm. 197, de 15 de octubre de 2026")
        anuncio = ('<a id="enlaceTraductor" href="x">Traducción</a><div><p>Oleiros</p><p>4.1. As taxas por dereitos de exame fíxanse nun '
                   'importe de vinte e catro euros e cincuenta e oito céntimos de euro (24,58.€), de acordo coa ordenanza.</p></div>')

        def get(url):
            return (self.DIA_CORUNA if "cambioBoletin?fechaInput=15/10/2026" in url else anuncio).encode()
        r = bases.enriquecer(conn, bop.coruna, hoy, get, 0)
        self.assertEqual((r["con_bases"], r["tasa"]), (1, 1))
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), hoy)
        self.assertEqual(f["tasa"]["valor"], 24.58)
        self.assertEqual(f["bases"], "https://bop.dacoruna.gal/bopportal/publicado/2026/10/15/2026_0000006552.html")
        # Si ese día no hubo boletín, la web enseña otro: no se usa.
        self.assertEqual(bop.coruna.anuncios(hoy, None, lambda u: self.DIA_CORUNA.encode()), [])


class TestBopToledo(unittest.TestCase):
    DIA = ('<div><h3 class="publisherBlock">Anunciante : AYUNTAMIENTO DE PORTILLO DE TOLEDO</h3></div>'
           '<div id="26104850>" class="announce"><ul class="announceResumenList"><li><span><strong>Número de inserción : </strong>4865 '
           '<a href="DocGet?id=26104850;0&insert_number=4865&insert_year=2026">Ver anuncio</a></span></li>'
           '<li><strong>Resumen/Asunto : </strong>Bases Reguladoras del procedimiento para la selección de una Plaza de Técnico de '
           'Administración General</li></ul></div>'
           '<div><h3 class="publisherBlock">Anunciante : AYUNTAMIENTO DE SONSECA</h3></div><div class="announce"><ul><li>'
           '<a href="DocGet?id=26104891;0&insert_number=4906&insert_year=2026">Ver anuncio</a></li>'
           '<li><strong>Resumen/Asunto : </strong>Aprobación del padrón de agua</li></ul></div>')

    def test_toledo(self):
        from unittest import mock
        from motor import exportar
        from motor.fuentes import bases, bop, cido
        conn, pid, hoy = TestBoletines._registro(self, "Ayuntamiento de Portillo de Toledo (Toledo)", "x", "Técnico/a de Administración General",
                                                 "«Boletín Oficial de la Provincia de Toledo» núm. 205, de 26 de octubre de 2026")
        pedidas = []

        def get(url):
            pedidas.append(url)
            return self.DIA.encode()
        with mock.patch.object(cido, "texto_pdf", return_value="Bases de Técnico de Administración General.\nLa tasa por derechos de examen (25,00 €)."):
            r = bases.enriquecer(conn, bop.toledo, hoy, get, 0)
        self.assertEqual((r["con_bases"], r["tasa"]), (1, 1))
        self.assertEqual(pedidas, ["https://bop.diputoledo.es/webEbop/ebopResumen.jsp?publication_date=26/10/2026&publication_date_to=26/10/2026",
                                   "https://bop.diputoledo.es/webEbop/DocGet?id=26104850;0&insert_number=4865&insert_year=2026"])
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), hoy)
        self.assertEqual((f["tasa"]["valor"], f["tasa"]["fuente"]), (25.0, "BOP Toledo"))


class TestBopGipuzkoaCaceres(unittest.TestCase):
    DIA_BOG = ('<ul><li class="organismo">\n<a name="88">\nAYUNTAMIENTO DE LEGAZPI\n</a>\n<ul class="anuncios"><li>'
               '<div class="titulo_anuncio">\nConvocatoria y bases del proceso selectivo para el acceso a una plaza de Oficial/a de '
               'Mantenimiento.\n</div><div class="enlace_html"><a class="descarga_html" href="../../../../../castell/bog/2026/11/17/c2607411.htm">'
               'HTML</a></div></li><li><div class="titulo_anuncio">Convocatoria y bases del proceso selectivo para el acceso a tres plazas '
               'de Pe&oacute;n/a de Cometidos M&uacute;ltiples.</div><div class="enlace_html"><a class="descarga_html" '
               'href="../../../../../castell/bog/2026/11/17/c2607412.htm">HTML</a></div></li></ul></li></ul>')

    def test_gipuzkoa_unas_bases_por_plaza(self):
        from motor.fuentes import bases, bop
        conn, pid, hoy = TestBoletines._registro(self, "Ayuntamiento de Legazpi (Gipuzkoa)", "x", "Oficial/a de Mantenimiento",
                                                 "«Boletín Oficial de Gipuzkoa» núm. 219, de 17 de noviembre de 2026")
        conn.execute("INSERT INTO puesto (proceso_id, denominacion, libre) VALUES (?,?,3)", (pid, "Peón/a de Cometidos Múltiples"))

        def get(url):
            if url.endswith("/2026/11/17/bc261117.htm"):
                return self.DIA_BOG.encode("iso-8859-15")
            puesto = "Oficial/a de Mantenimiento" if "c2607411" in url else "Peón/a de Cometidos Múltiples"
            return f"<p>Bases de {puesto}.</p><p>La tasa es de 20,00 euros.</p>".encode("iso-8859-15")
        r = bases.enriquecer(conn, bop.gipuzkoa, hoy, get, 0)
        self.assertEqual((r["con_bases"], r["tasa"]), (1, 1))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM documento WHERE fuente='BOG'").fetchone()[0], 2)

    def test_caceres_servicio_json(self):
        import json
        from motor import exportar
        from motor.fuentes import bases, bop
        conn, pid, hoy = TestBoletines._registro(self, "Ayuntamiento de Torrejoncillo (Cáceres)", "x", "Oficial de construcción",
                                                 "«Boletín Oficial de la Provincia de Cáceres» núm. 220, de 17 de noviembre de 2026")
        dia = {"data": [
            {"csv": "BOP-2026-5390", "fechaPublicacion": 1794870000000, "nombreEntidad": "Ayuntamiento de Torrejoncillo",
             "tituloAnuncio": "BOP-2026-5390 Aprobación inicial Modificación Créditos.", "contenidoHtml": "<p>Créditos.</p>"},
            {"csv": "BOP-2026-5389", "fechaPublicacion": 1794870000000, "nombreEntidad": "Ayuntamiento de Torrejoncillo",
             "tituloAnuncio": "BOP-2026-5389 Bases para selección por concurso-oposición 1 plaza de Oficial construcción-laboral fijo.",
             "contenidoHtml": "<p>Bases.</p><p>Los derechos de examen quedan establecidos en 20,00 euros.</p>"}]}
        pedidas = []

        def get(url):
            pedidas.append(url)
            return json.dumps(dia).encode()
        r = bases.enriquecer(conn, bop.caceres, hoy, get, 0)
        self.assertEqual((r["con_bases"], r["tasa"]), (1, 1))
        self.assertEqual(pedidas, ["https://bop.dip-caceres.es/bop/services/anuncios/fechaPublicacion?fechaPublic=11/17/2026"])
        f = exportar.ficha(conn, conn.execute("SELECT * FROM proceso").fetchone(), hoy)
        self.assertEqual((f["tasa"]["valor"], f["bases"]), (20.0, "https://bop.dip-caceres.es/bop/anuncio.html?csv=BOP-2026-5389"))
        # Un día sin boletín el servicio devuelve otro: no se usa.
        import datetime
        self.assertEqual(bop.caceres.anuncios(datetime.date(2026, 11, 15), None, get), [])


class TestBopCanarias(unittest.TestCase):
    """Las Palmas y Santa Cruz de Tenerife: boletín entero en un PDF, recortado con su sumario."""

    SUMARIO = ("                  BOLETÍN OFICIAL DE LA PROVINCIA DE\n                             LAS PALMAS\n"
               "                                    SUMARIO\nNÚMERO\nREGISTRO                                      PÁGINA\n"
               "             III. ADMINISTRACIÓN LOCAL\n"
               "        EXCMO. CABILDO INSULAR DE GRAN CANARIA\n"
               "2443014 Bases específicas de la convocatoria de 2 plazas de Oficial 1ª de Mantenimiento........      22057\n"
               "        ILUSTRE AYUNTAMIENTO DE INGENIO\n"
               " 2452058 Convocatoria del proceso selectivo para cubrir en propiedad 1 plaza de Cuidador/a,\n"
               "         personal laboral fijo (Grupo OAP) ................................      22058\n"
               " 2458147 Expediente de Modificación de Créditos número 02/2026..........\n"
               "\n                 Las inserciones se solicitarán de la Secretaría General Técnica\n")

    def test_sumario(self):
        from motor.fuentes import bop
        e = bop.las_palmas.sumario([self.SUMARIO, "   22057        Boletín Oficial de la Provincia de Las Palmas\ntexto", "más"])
        self.assertEqual([(x["organismo"], x["registro"], x["pagina"]) for x in e],
                         [("EXCMO. CABILDO INSULAR DE GRAN CANARIA", "2443014", 22057),
                          ("ILUSTRE AYUNTAMIENTO DE INGENIO", "2452058", 22058)])
        self.assertTrue(e[1]["titulo"].endswith("personal laboral fijo (Grupo OAP)"))

    def test_paginas(self):
        p = ["sumario", "   22057        Boletín Oficial de la Provincia de Las Palmas. Número 145\nx",
             "Boletín Oficial de la Provincia de Las Palmas. Número 145, viernes 4 de diciembre de 2026      22058\ny"]
        from motor.fuentes import bop
        self.assertEqual(bop.Canarias.numeros_de_pagina(p), {22057: 1, 22058: 2})

    def test_recorte_marca_al_final(self):
        a, e, s = {"registro": "2443014", "organismo": "A"}, {"registro": "2452058", "organismo": "B"}, {"registro": "2458147", "organismo": "B"}
        pags = ["fin del anterior, tasa de 15,00 euros.\n2.443.014\nB\nANUNCIO\nBases de Cuidador. La tasa es de 12,00 euros.", "Firma.\n2.452.058\nOtro anuncio"]
        from motor.fuentes import bop
        t = bop.Canarias.recorte(pags, e, a, s)
        self.assertIn("12,00 euros", t)
        self.assertNotIn("15,00", t)
        self.assertNotIn("Otro anuncio", t)

    def test_recorte_marca_al_principio(self):
        e, s = {"registro": "2311576", "organismo": "A"}, {"registro": "2321938", "organismo": "A"}
        pags = ["cola del anterior 20 euros\nANUNCIO\n4727 2311576\nBases de Arquitecto.", "sigue\nANUNCIO\n4728 2321938\nBases de Auxiliar"]
        from motor.fuentes import bop
        t = bop.Canarias.recorte(pags, e, None, s)
        self.assertTrue(t.startswith("2311576"))
        self.assertIn("sigue", t)
        self.assertNotIn("Auxiliar", t)
        self.assertNotIn("20 euros", t)


class TestBopHuelvaValenciaCastellon(unittest.TestCase):
    """Huelva (servicio JSON) y las partes sin navegador de Valencia y Castellón."""

    def test_huelva(self):
        import json
        from motor.fuentes import bop
        resp = {"success": True, "fecha_publicacion": "2026-10-20", "TieneAnuncios": True, "Anuncios": [
            {"id_anuncio": 11471, "fecha_publicacion": "2026-10-20T10:10:10Z", "documento": "Anuncio_380108_BOP-202_2026.pdf",
             "entidad_anunciante": "Ayuntamiento de Hinojos", "titulo": "Aprobación de la Bases de la convocatoria"}]}
        pedidas = []

        def get(u):
            pedidas.append(u)
            return json.dumps(resp).encode()
        a = bop.huelva.anuncios(datetime.date(2026, 10, 20), None, get)
        self.assertIn("tipo=2&fecha=2026-10-20", pedidas[0])
        self.assertEqual(a, [{"organismo": "Ayuntamiento de Hinojos", "titulo": "Aprobación de la Bases de la convocatoria", "id": "BOPH-11471",
                              "url": "https://s2.diphuelva.es/portalweb/bope/anuncios/Anuncio_380108_BOP-202_2026.pdf"}])
        # Si ese día no hubo boletín, el servicio contesta con otro: no vale.
        self.assertEqual(bop.huelva.anuncios(datetime.date(2026, 10, 18), None, get), [])

    def test_valencia_lista(self):
        from motor.fuentes import bop_navegador
        filas = [["Diputación Provincial de Valencia / Gestión de Recursos Humanos y Organización",
                  "Anuncio sobre la convocatoria de la oposición libre", "Nº registro: 2026/13435Fecha publicación: 30/10/2026Boletín: 209 "],
                 ["Ayuntamiento de Bétera", "Anuncio de otro día", "Nº registro: 2026/13000Fecha publicación: 29/10/2026Boletín: 208 "],
                 ["Diputación Provincial de Valencia / Otra", "Repetido", "Nº registro: 2026/13435Fecha publicación: 30/10/2026Boletín: 209 "]]
        a = bop_navegador.valencia.de_lista(filas, datetime.date(2026, 10, 30))
        self.assertEqual(a, [{"organismo": "Diputación Provincial de Valencia", "titulo": "Anuncio sobre la convocatoria de la oposición libre",
                              "id": "BOPV-2026/13435", "url": "https://bop.dival.es/bop/downloads?anuncioNumReg=2026/13435&lang=es"}])

    def test_castellon_sumario(self):
        from motor.fuentes import bop_navegador
        piezas = [["1", "ADMINISTRACIÓ LOCAL / ADMINISTRACIÓN LOCAL"],
                  ["2", "Diputació Provincial de Castelló / Diputación Provincial de Castellón"],
                  ["a", "https://bop.dipcas.es/PortalBOP/api/descargarAnuncio/es/AAA"], ["4", "Lista provisional"],
                  ["2", "Ajuntaments / Ayuntamientos"], ["3", "AJUNTAMENT DE BETXÍ"],
                  ["a", "https://bop.dipcas.es/PortalBOP/api/descargarAnuncio/es/BBB"], ["4", "Bases Ordenanza-Conserje"]]
        a = bop_navegador.castellon.de_sumario(piezas)
        self.assertEqual([(x["organismo"], x["titulo"], x["id"]) for x in a],
                         [("Diputación Provincial de Castellón", "Lista provisional", "BOPCS-AAA"),
                          ("AJUNTAMENT DE BETXÍ", "Bases Ordenanza-Conserje", "BOPCS-BBB")])


class TestBopCiudadRealAlicante(unittest.TestCase):
    def test_ciudad_real(self):
        from motor.fuentes import bop
        pagina = ('<h3>Sumario</h3><div id="clasificaciones"><h3 class="admons">DIPUTACI\xd3N PROVINCIAL</h3><div>'
                  '<p class="clasificaciones">SERVICIO DE PERSONAL</p><ul class="anuncios"><li id="3579"> <p><a href="https://se1.dipucr.es:4443/'
                  'SIGEM_BuscadorDocsWeb/getDocument.do?entidad=005&doc=7867781" target="_blank">Bases de una plaza de T\xe9cnico.</a><br></p></li></ul></div>'
                  '<h3 class="admons">AYUNTAMIENTOS</h3><div><p class="clasificaciones">ARROBA DE LOS MONTES</p><ul class="anuncios">'
                  '<li id="3581">\n<p><a href="https://se1.dipucr.es:4443/x?entidad=005&amp;doc=7867783" target="_blank">Cuenta general.</a></p></li></ul></div>')
        a = bop.ciudad_real.anuncios(datetime.date(2026, 11, 6), None, lambda u: pagina.encode("latin-1"))
        self.assertEqual([(x["organismo"], x["titulo"], x["id"]) for x in a],
                         [("Diputación Provincial de Ciudad Real", "Bases de una plaza de Técnico.", "BOPCR-2026-3579"),
                          ("Ayuntamiento de Arroba De Los Montes", "Cuenta general.", "BOPCR-2026-3581")])
        self.assertTrue(a[1]["url"].endswith("entidad=005&doc=7867783"))
        self.assertTrue(os.path.exists(bop.CiudadReal.INTERMEDIO))

    def test_alicante_sumario(self):
        from motor.fuentes import bop
        cab = ("   Butlletí Oficial de la Província d´Alacant\n   edita excma. diputació provincial d´alacant\n"
               "   Boletín Oficial de la Provincia de Alicante      Nº 205 de 28/10/2026\n   edita excma. diputación provincial de alicante\n")
        p0 = cab + ("        III. ADMINISTRACIÓN LOCAL\nAYUNTAMIENTO DÉNIA\nBASES Y CONVOCATORIA PROCESO SELECTIVO POR TURNO LIBRE CUATRO PLAZAS TRABAJADOR/A\n"
                    "SOCIAL\n      Número de inserción: 7896 / 2026\nAPROBACIÓN DEFINITIVA EXPEDIENTE DE MODIFICACIÓN 4/2026\n"
                    "      Número de inserción: 8221 / 2026\nAYUNTAMIENTO PEGO\nPLAZA DE COORDINADOR DEPORTIVO\n   Número de inserción: 8069 / 2026\nPág. 1\n")
        p1 = cab + "texto del anuncio de Dénia\nPág. 1      7896 / 2026\n"
        e = bop.alicante.sumario([p0, p1])
        self.assertEqual([(x["organismo"], x["insercion"]) for x in e],
                         [("AYUNTAMIENTO DÉNIA", "7896/2026"), ("AYUNTAMIENTO DÉNIA", "8221/2026"), ("AYUNTAMIENTO PEGO", "8069/2026")])
        self.assertEqual(e[0]["titulo"], "BASES Y CONVOCATORIA PROCESO SELECTIVO POR TURNO LIBRE CUATRO PLAZAS TRABAJADOR/A SOCIAL")
        self.assertEqual(bop.alicante.pie(p1), "7896/2026")
        self.assertIsNone(bop.alicante.pie(p0))
        self.assertEqual(bop.alicante.anuncios(datetime.date(2026, 10, 31), None, lambda u: b""), [])     # sábado
        self.assertIn(205, bop.alicante.numeros_probables(datetime.date(2026, 10, 28)))


class TestVigilante(unittest.TestCase):
    class Falso:
        NOMBRE = "BOP Falso"

        def __init__(self, dias_con_boletin, texto="x" * 500):
            self.dias, self.t = dias_con_boletin, texto

        def anuncios(self, fecha, numero, get):
            if fecha.isoformat() not in self.dias:
                return []
            return [{"titulo": "Aprobación del presupuesto"}, {"titulo": "Bases de una plaza de peón"}, {"titulo": "Padrón"}]

        def texto(self, d, get):
            assert d["titulo"].startswith("Bases")
            return self.t

    def test_comprueba_un_boletin_reciente(self):
        import datetime
        from motor import vigilante
        hoy = datetime.date(2026, 12, 20)        # domingo: el último boletín es del viernes
        self.assertEqual(vigilante.comprobar(self.Falso({"2026-12-18"}), hoy)["estado"], "ok")
        self.assertEqual(vigilante.comprobar(self.Falso(set()), hoy)["estado"], "fallo")
        self.assertEqual(vigilante.comprobar(self.Falso({"2026-12-18"}, texto=""), hoy)["estado"], "fallo")

    def test_avisa_al_segundo_dia(self):
        import datetime
        from unittest import mock
        from motor import vigilante
        from motor.fuentes import bop

        def roto(url=None, *a):
            raise OSError("web caída")
        from motor.fuentes import bop_navegador
        with mock.patch.object(bop, "TODOS", ()), mock.patch.object(bop_navegador, "TODOS", ()):
            d1 = vigilante.vigilar(datetime.date(2026, 12, 18), None, roto, roto)
            self.assertTrue(all(f["dias_fallando"] == 1 for f in d1["fuentes"]))
            self.assertEqual(vigilante.caidas(d1), [])
            otra_vez = vigilante.vigilar(datetime.date(2026, 12, 18), d1, roto, roto)      # la ejecución de la tarde no cuenta doble
            self.assertEqual(vigilante.caidas(otra_vez), [])
            d2 = vigilante.vigilar(datetime.date(2026, 12, 19), otra_vez, roto, roto)
            self.assertEqual({f["fuente"] for f in vigilante.caidas(d2)}, {"CIDO", "PAG", "BOCM", "BOIB"})


if __name__ == "__main__":
    unittest.main()


class SalarioTest(unittest.TestCase):
    def test_tablas_de_hacienda(self):
        from motor import catalogo
        # Hacienda: nivel 30 = 16.964,78 €/año (14 pagas); sueldo anual A1 = 18.358,98.
        self.assertEqual(round(catalogo.COMPLEMENTO_DESTINO_2026[30] * 14, 2), 16964.78)
        s = catalogo.salario_orientativo("C1")
        self.assertEqual((s["nivel"], s["sueldo"], s["destino"], s["valor"]), (11, 12364.40, 4161.36, 16525.76))
        self.assertIsNone(catalogo.salario_orientativo("B"))
        self.assertIsNone(catalogo.salario_orientativo(""))
