# Muestras reales del BOE

XML de disposiciones de la sección II.B del BOE (octubre a diciembre de 2026), descargados de
`https://www.boe.es/diario_boe/xml.php?id=...`. Para que pesen poco se han quitado de `<metadatos>`
los campos que el recolector no usa y, en las disposiciones largas (convocatorias estatales y
autonómicas, actos posteriores), se ha recortado `<texto>` a sus primeros párrafos.

Cada fichero tiene su resultado esperado en `tests/test_sync_boe.py`.
