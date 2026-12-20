# Motor de OPORADAR (fase 0)

Base del nuevo sistema descrito en la propuesta «OPORADAR: propuesta desde cero». Convive con
`sync_boe.py` y la web actual sin cambiarlas. La web se genera en `web/`; desde el
20 de diciembre de 2026 la portada del sitio (`index.html`) lleva a ella y la web antigua queda en `antigua.html`.

## Qué hay

| Fichero | Para qué sirve |
| --- | --- |
| `esquema.sql` | Registro de procesos selectivos en SQLite: documentos originales, procesos, puestos, campos con su cita, cola de revisión y contenido patrocinado separado de los datos oficiales. |
| `registro.py` | Abrir el registro, guardar documentos sin duplicarlos, crear procesos con dirección fija (`slug`) y guardar cada dato con su historial. |
| `citas.py` | Validador: un dato «verificado» solo se acepta si su cita aparece literal en el documento y el valor se lee en ella. |
| `calendario.py` | Fin de plazo en días hábiles o naturales (Ley 39/2015, art. 30) con festivos nacionales. |
| `textos.py` | Normalización de texto y números escritos en letra («Noventa y tres»). |
| `extractores/boe.py` | Reglas para el BOE: plazas de turno libre y de discapacidad por puesto, plazo y fecha límite. |
| `extractores/estado.py` | Modelo común de convocatoria del Estado. Si un documento convoca varios cuerpos, uno por anexo («Normas específicas ... ingreso libre en el Cuerpo X»), crea **una ficha por cuerpo** con sus plazas, su subgrupo (tabla «Cuerpo/Escala · Subgrupo · Anexo»), su tasa y su titulación. En todos los documentos lee además: la tasa de acceso libre aunque el BOE dé también la reducida o la de promoción interna (y por subgrupo), la titulación literal, las plazas del cuadro «Número de plazas convocadas» del turno libre, el número de temas del programa, frases literales que describen el examen y el enlace de inscripción (IPS). Si el dato depende de la categoría o la especialidad, no se da. |
| `catalogo.py` | Catálogo de cuerpos: agrupa denominaciones distintas del mismo puesto y da la titulación orientativa por grupo. |
| `conjunto_prueba/boe.jsonl` | 23 convocatorias revisadas a mano con las que se escribieron las reglas (conjunto de desarrollo). |
| `conjunto_prueba/muestra.csv` | 100 documentos elegidos al azar entre todo el BOE 2B de septiembre y octubre de 2026, por estratos. |
| `conjunto_prueba/muestra.jsonl` | Revisión a mano de esos 100: lo que la ficha debería mostrar. |
| `conjunto_prueba/docs/` | Copia recortada de esos 100 documentos (metadatos, notas, alertas y los párrafos útiles). |
| `evaluar.py` | Compara el extractor con el conjunto de prueba. |
| `diario.py` | Recolector diario: lee el sumario del BOE (II.B), crea las fichas nuevas, engancha correcciones y ampliaciones a su ficha y anota los descartes. |
| `exportar.py` | Escribe `data/fichas.json` para la web: cada dato con su confianza, su cita y su documento. |
| `fuentes/cido.py` | Cataluña: empareja cada ficha con su plaza del CIDO (API abierta de la Diputació de Barcelona) por organismo y por el anuncio de bases que cita el BOE; añade grupo, titulación y fin de plazo con cita, y lee el PDF de las bases para la tasa (o anota que no la mencionan). |
| `fuentes/bases.py` | Boletines con sumario diario: con el número y la fecha que cita el BOE abre el boletín, busca el anuncio de personal del mismo organismo que nombra el puesto y lo guarda como bases de la ficha; saca la tasa con su cita. Solo dice «las bases no la mencionan» si el texto son las bases completas (no un extracto que remite a la sede electrónica). |
| `fuentes/bocm.py`, `fuentes/boib.py` | Cómo se lee cada boletín: Madrid (sumario y anuncios en XML) y Baleares (sección II, «Oposiciones y concursos»). Alicante bloquea las descargas automáticas y Valencia no tiene direcciones estables: pendientes. |
| `fuentes/bop.py` | Boletines provinciales con una página por día: Sevilla y Granada (misma aplicación; el anuncio es un PDF), A Coruña (HTML en gallego), Toledo (PDF), Gipuzkoa (HTML), Cáceres (servicio JSON con el texto), Huelva (servicio JSON con la lista y un PDF por anuncio), Ciudad Real (página por día y un PDF por anuncio; su servidor no envía el certificado intermedio, que va en `fuentes/certs/`), Alicante (boletín entero en un PDF con dirección por fecha y número; el pie de cada página dice de qué anuncio es) y Las Palmas y Santa Cruz de Tenerife (solo publican el boletín entero en un PDF: con el sumario se sabe en qué página empieza cada anuncio y el número de registro marca dónde acaba). De las bases se guarda el arranque y los pasajes de la tasa, no el texto entero. Pendientes: Cuenca (un cortafuegos rechaza a GitHub con un 403) y Albacete (bop.dipualba.es no responde a GitHub). |
| `fuentes/bop_navegador.py` | Valencia y Castellón: sus webs guardan el estado de la visita en el servidor y el sumario de un día no tiene dirección propia. Lo abre un navegador automático (Playwright, solo se instala en GitHub Actions): en Valencia elige el día en el calendario de la portada y en Castellón recorre el carrusel de boletines anteriores (los más antiguos que el carrusel no se alcanzan). Los anuncios son PDF con dirección fija. |
| `fuentes/pag.py` | Comunidades autónomas: sus oposiciones no salen en el BOE. El buscador de empleo público del Punto de Acceso General (administracion.gob.es) las recoge de cada boletín autonómico y las exporta en XML sin clave. Cada ejecución descarga las de acceso libre con plazo abierto y crea una ficha por cuerpo, con plazas, grupo, titulación y fin de plazo citados del registro del PAG (sello «PAG») y la disposición del boletín enlazada. Descarta bolsas, contrataciones temporales, interinidades y las que también salen en el BOE; si el BOE ya trajo la misma convocatoria (docentes), completa esa ficha con el fin de plazo en vez de crear otra. La tasa queda en «Consultar bases». |
| `vigilante.py` | Comprueba cada día que cada boletín se sigue leyendo (que su último sumario trae anuncios y que uno se abre con texto) y lo anota en `datos/salud.json`. Si un boletín lleva dos días sin leerse, la ejecución termina en rojo y GitHub avisa por correo. Mientras tanto no se añade ningún dato nuevo de ese boletín: lo ya verificado se conserva con su cita y lo demás sigue en «Consultar bases». |
| `web.py` | Genera la web nueva en `web/`: listado con buscador y filtros, y una página estática por ficha (`web/o/<slug>.html`) con la cita de cada dato. Sin dependencias ni JavaScript externo. |

## Ejecución diaria

GitHub Actions (`.github/workflows/sync-boe.yml`) ejecuta `python -m motor.diario` dos veces al
día después del recolector antiguo. Lee los últimos 7 días (45 la primera vez, cuando aún no
existe `datos/registro.sqlite`), genera la web con `python -m motor.web` y publica
`datos/registro.sqlite`, `data/fichas.json` y `web/`. Si el
motor nuevo falla, el paso no bloquea la web actual.

El registro guarda el texto útil de cada documento (título, notas y párrafos), no el XML
completo, para que el fichero del repositorio no crezca sin control. Los descartes solo guardan
referencia, título y motivo, lo justo para no volver a descargarlos.

Lo que la ficha muestra como orientativo: grupo (si el boletín no lo dice), titulación mínima
del grupo y sueldo base anual 2026 del grupo (12 mensualidades más la parte de sueldo de las
pagas extra, sin trienios ni complementos; fuente: Ministerio de Hacienda). La tasa solo se
muestra si el BOE da un único importe; si no, «Consultar bases».

## Niveles de confianza

- `verificado`: sale literal del boletín y ha pasado el validador.
- `calculado`: se deriva de datos verificados (suma de plazas, fecha límite contada desde la publicación).
- `orientativo`: tablas generales, como el sueldo base del grupo.
- `sin_dato`: no hay prueba; la ficha dice «Consultar bases».

El número de temas es `calculado`: se cuentan los temas numerados del programa (la numeración vuelve a 1 en cada bloque). Si la numeración salta o el programa suma secciones o especialidades, no se da.

## Medir

```
python -m motor.evaluar             # conjunto de desarrollo
python -m motor.evaluar --muestra   # muestra nueva de 100
python -m unittest discover -s tests
```

`evaluar` sale con error si el sistema muestra algún dato distinto del real. Un dato que falta
se cuenta aparte: es preferible «Consultar bases» a un dato equivocado.

## Cómo se hizo la muestra

Se tomaron todos los documentos de la sección 2B del BOE entre el 1 de septiembre y el 31 de
octubre de 2026 (1.743) y se eligieron 100 al azar con semilla fija, por estratos: Local 40,
Estatal 22, Autonómico 15, Universidades 13, Justicia 10. La lista está en `muestra.csv`.
La revisión la hizo Claude leyendo cada documento; las fechas límite se contaron a mano y
coinciden con `calendario.py`. Las copias de `docs/` están recortadas (en 42 documentos largos
faltan párrafos); la revisión se refiere a lo que hay en la copia.

Criterio de «abierta»: convocatoria a la que puede presentarse cualquiera que cumpla los
requisitos. No lo son la provisión de puestos (concursos, libre designación), la promoción
interna, la movilidad, los actos posteriores (correcciones, listas, aprobados), los accesos
reservados a funcionarios (catedráticos, inspección educativa) ni las plazas judiciales de
nombramiento discrecional. El profesorado universitario (exige acreditación ANECA) queda fuera
del alcance actual.

## Resultado en la muestra (diciembre de 2026)

| campo | aciertos | vacíos | errores |
| --- | ---: | ---: | ---: |
| abierta | 94 → 100 | 0 | 6 → 0 |
| plazas_libre | 28 | 5 | 0 |
| puestos | 28 | 5 | 0 |
| plazo | 31 | 2 | 0 |
| fecha_limite | 31 | 2 | 0 |

Ningún dato equivocado y ninguna convocatoria abierta perdida. Los 6 errores de «abierta» eran
documentos que el sistema daba por abiertos y no lo son (temario, catedráticos, inspección,
plaza del Supremo y dos de promoción interna). Se corrigieron con `descartar_por_titulo` en
`extractores/boe.py`; desde entonces esos 6 documentos ya no cuentan como prueba independiente
para el clasificador, y la próxima muestra nueva dirá si las reglas generalizan. Pendiente:

- Extractor: convocatorias del Estado y de universidades que no siguen la plantilla local
  («Es objeto de la presente convocatoria…», «Número de plazas convocadas: 1») y el plazo
  redactado como «La presentación de solicitudes… en el plazo de veinte días hábiles».

## Histórico y fecha de examen

- `extractores/posteriores.py`: tipo de acto posterior (admitidos, aprobados, destinos...) y fecha del primer examen
  que anuncia, con la frase literal (campo `fecha_examen`, validado como el resto).
- `historico.py`: `datos/historico.sqlite`, que no se rehace al cambiar las reglas. Guarda convocatorias
  (cuerpos, plazas, temas), enlaces de actos posteriores y fechas de examen desde 2023. Lo carga
  `.github/workflows/historico.yml` (por tramos de medio año) y lo mantiene `diario.py`.
- En la ficha (`exportar.del_historico`): `fecha_examen` real si el BOE ya la anunció; si no, `prevision_examen`
  y `temas_aprox` según convocatorias anteriores del mismo cuerpo, siempre con confianza «orientativo»
  y enlace a las convocatorias de las que salen. En el Estado y Justicia un cuerpo se reconoce por su nombre;
  en el resto, por organismo y puesto.

## Temas y examen en las bases (ayuntamientos y CCAA)

- `extractores/temario.py`: cuenta los temas del temario de unas bases en texto libre («Tema 1.»... o lista
  numerada tras «TEMARIO»/«PROGRAMA», con partes que vuelven a empezar en 1) y toma la primera frase literal
  de cada ejercicio («Primer ejercicio: ...»). `tipos()` resume las pruebas (Test, Supuesto práctico...).
- `fuentes/bases.anotar_temario` lo guarda en la ficha al leer las bases; `recortar` conserva esas frases.
- Si no hay temario, `exportar.temas_minimo` da el mínimo legal del RD 896/1991 (art. 8.3) para funcionarios
  de la Administración local según el grupo, marcado como «Mínimo legal».

## Auditoría de diciembre de 2026: por qué faltaban convocatorias y bailaban las plazas

- **El análisis del BOE llega después.** El XML de una disposición se publica a las 7:15 sin notas, alertas ni
  referencias; el BOE las añade sobre las 8:30 (los sábados, no antes del lunes). Leída antes, una convocatoria
  del Estado sale sin plazas (están en las notas) y una rectificación sale como ficha nueva y vacía. `diario.py`
  apunta esas disposiciones en la tabla `provisional` y `revisar_provisionales` las vuelve a leer en cada
  ejecución hasta que traen el análisis (10 días como mucho); la ficha se rehace conservando su dirección.
  Mientras tanto, `boe.anterior_citada` deduce del propio texto qué convocatoria rectifica un anuncio local.
- **Plazos reabiertos.** Un anuncio local que rectifica las bases y «abre un nuevo plazo» de una convocatoria
  publicada antes del periodo que se lee se descartaba («la ficha original no está en el registro»): unas 20
  convocatorias con plazo abierto cada 45 días. Ahora `diario.recuperar_original` descarga la convocatoria
  original, crea su ficha y le engancha el plazo nuevo.
- **Sin fecha límite no es abierta para siempre.** Si el plazo cuenta desde otro boletín y no se conoce la fecha,
  la ficha se da por cerrada a los 45 días de su último anuncio en el BOE (`exportar.DIAS_SIN_FECHA`).
- **La web no depende del día en que se generó.** Los días que quedan y el cierre se calculan en el navegador; si
  los datos tienen más de dos días, la lista lo avisa. El buscador mira todos los puestos de la ficha, su cuerpo
  del catálogo y el título del BOE. Los filtros de grupo, plazas, salario, tasa y temas dicen cuántas convocatorias
  quedan fuera por no publicar ese dato y permiten incluirlas.
- **Organismo.** «Subsecretaría» lleva delante su ministerio y la fecha de las resoluciones numeradas
  («Resolución 400/38493/2026, de 4 de diciembre, de la Subsecretaría») ya no se toma por organismo.
