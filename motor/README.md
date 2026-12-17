# Motor de OPORADAR (fase 0)

Base del nuevo sistema descrito en la propuesta «OPORADAR: propuesta desde cero». Convive con
`sync_boe.py` y la web actual sin cambiarlas: nada de esta carpeta se publica todavía.

## Qué hay

| Fichero | Para qué sirve |
| --- | --- |
| `esquema.sql` | Registro de procesos selectivos en SQLite: documentos originales, procesos, puestos, campos con su cita, cola de revisión y contenido patrocinado separado de los datos oficiales. |
| `registro.py` | Abrir el registro, guardar documentos sin duplicarlos, crear procesos con dirección fija (`slug`) y guardar cada dato con su historial. |
| `citas.py` | Validador: un dato «verificado» solo se acepta si su cita aparece literal en el documento y el valor se lee en ella. |
| `calendario.py` | Fin de plazo en días hábiles o naturales (Ley 39/2015, art. 30) con festivos nacionales. |
| `textos.py` | Normalización de texto y números escritos en letra («Noventa y tres»). |
| `extractores/boe.py` | Reglas para el BOE: plazas de turno libre y de discapacidad por puesto, plazo y fecha límite. |
| `conjunto_prueba/boe.jsonl` | Convocatorias revisadas a mano: lo que la ficha debería mostrar. |
| `evaluar.py` | Compara el extractor con el conjunto de prueba. |

## Niveles de confianza

- `verificado`: sale literal del boletín y ha pasado el validador.
- `calculado`: se deriva de datos verificados (suma de plazas, fecha límite contada desde la publicación).
- `orientativo`: tablas generales, como el sueldo base del grupo.
- `sin_dato`: no hay prueba; la ficha dice «Consultar bases».

## Medir

```
python -m motor.evaluar
python -m unittest discover -s tests
```

`evaluar` sale con error si el sistema muestra algún dato distinto del real. Un dato que falta
se cuenta aparte: es preferible «Consultar bases» a un dato equivocado.

## Pendiente para cerrar la fase 0

- Ampliar el conjunto de prueba a 100 convocatorias nuevas (Estado, Justicia, universidades,
  ayuntamientos grandes y pequeños). Las 23 actuales son las mismas con las que se escribieron
  las reglas, así que su acierto es optimista.
- Catálogo de cuerpos normalizado (sirve para agrupar fichas y para emparejar temarios).
