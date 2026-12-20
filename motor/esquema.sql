-- Registro de procesos selectivos de OPORADAR (SQLite).
--
-- La entidad central es el PROCESO SELECTIVO: una oposición o bolsa con sus puestos y cupos.
-- Los DOCUMENTOS (bases, extracto que abre plazo, correcciones, listas) se guardan tal cual
-- y se enlazan al proceso. Cada dato que ve el usuario es un CAMPO con su valor, su nivel de
-- confianza y la cita literal del documento del que sale.

PRAGMA foreign_keys = ON;

-- Original de cada documento publicado, nunca se modifica.
CREATE TABLE IF NOT EXISTS documento (
    id            INTEGER PRIMARY KEY,
    fuente        TEXT NOT NULL,              -- 'BOE', 'BOJA', 'BOP Málaga'...
    referencia    TEXT NOT NULL,              -- 'BOE-A-2026-23040'
    url           TEXT NOT NULL DEFAULT '',
    fecha_pub     TEXT NOT NULL,              -- ISO 'YYYY-MM-DD'
    titulo        TEXT NOT NULL DEFAULT '',
    texto         TEXT NOT NULL,              -- texto plano completo, base de las citas
    original      BLOB,                       -- XML, PDF o HTML tal como se descargó
    huella        TEXT NOT NULL,              -- sha256 del original (o del texto si no hay original)
    descargado    TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (fuente, referencia, huella)
);

CREATE TABLE IF NOT EXISTS proceso (
    id            INTEGER PRIMARY KEY,
    slug          TEXT NOT NULL UNIQUE,       -- dirección fija de la ficha: 'tramitacion-procesal-2026'
    organismo     TEXT NOT NULL,
    ambito        TEXT NOT NULL CHECK (ambito IN
                    ('Estatal','Autonómico','Local','Justicia','Universidades','Empresas públicas')),
    provincia     TEXT NOT NULL DEFAULT '',
    ccaa          TEXT NOT NULL DEFAULT '',
    regimen       TEXT NOT NULL DEFAULT '' CHECK (regimen IN
                    ('','Funcionario','Laboral','Estatutario')),
    estado        TEXT NOT NULL DEFAULT 'abierto' CHECK (estado IN
                    ('anunciado','abierto','cerrado','en_curso','finalizado','anulado')),
    creado        TEXT NOT NULL DEFAULT (datetime('now')),
    actualizado   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Un proceso puede convocar varios puestos (p. ej. 4 Administrativos y 1 Trabajador social).
CREATE TABLE IF NOT EXISTS puesto (
    id            INTEGER PRIMARY KEY,
    proceso_id    INTEGER NOT NULL REFERENCES proceso(id) ON DELETE CASCADE,
    denominacion  TEXT NOT NULL,
    cuerpo        TEXT NOT NULL DEFAULT '',   -- nombre normalizado del catálogo de cuerpos
    grupo         TEXT NOT NULL DEFAULT '',   -- A1, A2, B, C1, C2, AP o grupo de convenio
    libre         INTEGER,                    -- NULL = no consta
    discapacidad  INTEGER,
    -- Tipo de personal del puesto: un mismo anuncio local puede mezclar funcionarios y laborales.
    regimen       TEXT NOT NULL DEFAULT '' CHECK (regimen IN
                    ('','Funcionario','Laboral','Estatutario')),
    UNIQUE (proceso_id, denominacion)
);

-- Papel de cada documento en el proceso.
CREATE TABLE IF NOT EXISTS anuncio (
    proceso_id    INTEGER NOT NULL REFERENCES proceso(id) ON DELETE CASCADE,
    documento_id  INTEGER NOT NULL REFERENCES documento(id),
    papel         TEXT NOT NULL CHECK (papel IN
                    ('oferta','bases','extracto','convocatoria','correccion','ampliacion',
                     'listas','fechas_examen','nombramiento','otro')),
    PRIMARY KEY (proceso_id, documento_id)
);

-- Cada dato de la ficha, con su prueba. Se guarda el historial: el vigente es el más reciente.
CREATE TABLE IF NOT EXISTS campo (
    id            INTEGER PRIMARY KEY,
    proceso_id    INTEGER NOT NULL REFERENCES proceso(id) ON DELETE CASCADE,
    puesto_id     INTEGER REFERENCES puesto(id) ON DELETE CASCADE,  -- NULL = del proceso entero
    nombre        TEXT NOT NULL CHECK (nombre IN
                    ('plazas_libre','plazas_discapacidad','plazas_total','tasa','fecha_limite','plazo',
                     'titulacion','sueldo','grupo','temas','examen','inscripcion')),
    valor         TEXT,                       -- JSON; NULL = sin dato
    confianza     TEXT NOT NULL CHECK (confianza IN
                    ('verificado','calculado','orientativo','sin_dato')),
    cita          TEXT NOT NULL DEFAULT '',   -- fragmento literal del documento
    documento_id  INTEGER REFERENCES documento(id),
    extractor     TEXT NOT NULL,              -- 'regla:boe_plazas@1', 'ia:qwen2.5-3b@1', 'humano'
    notas         TEXT NOT NULL DEFAULT '',   -- JSON: cómo se calculó o por qué falta
    registrado    TEXT NOT NULL DEFAULT (datetime('now')),
    -- Un dato verificado siempre apunta a su documento y lleva cita.
    CHECK (confianza <> 'verificado' OR (documento_id IS NOT NULL AND cita <> ''))
);
CREATE INDEX IF NOT EXISTS campo_vigente ON campo (proceso_id, puesto_id, nombre, id);

-- Cola de revisión humana: conflictos entre fuentes o datos sin prueba.
CREATE TABLE IF NOT EXISTS revision (
    id            INTEGER PRIMARY KEY,
    proceso_id    INTEGER REFERENCES proceso(id) ON DELETE CASCADE,
    documento_id  INTEGER REFERENCES documento(id),
    motivo        TEXT NOT NULL,
    detalle       TEXT NOT NULL DEFAULT '',
    resuelta      INTEGER NOT NULL DEFAULT 0,
    creada        TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Contenido patrocinado, siempre separado de los datos oficiales (afiliación, temarios).
CREATE TABLE IF NOT EXISTS patrocinio (
    id            INTEGER PRIMARY KEY,
    cuerpo        TEXT NOT NULL,              -- se empareja por cuerpo normalizado, nunca por proceso
    titulo        TEXT NOT NULL,
    url           TEXT NOT NULL,
    proveedor     TEXT NOT NULL,
    activo        INTEGER NOT NULL DEFAULT 1
);
