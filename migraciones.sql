-- =========================================================
-- Migraciones idempotentes (se aplican solas al arrancar las apps)
-- Sirven tanto para instalaciones nuevas como para bases ya creadas.
-- =========================================================

-- ---------- App de Pedidos: alertas por palabras clave ----------
CREATE TABLE IF NOT EXISTS alertas_pedido (
    id SERIAL PRIMARY KEY,
    origen TEXT NOT NULL,                 -- 'negocio' (Cloud API) o 'personal' (WhatsApp vinculado)
    message_id TEXT NOT NULL,
    numero TEXT,
    nombre TEXT,
    texto TEXT NOT NULL,
    palabras TEXT[] DEFAULT '{}',
    estado TEXT NOT NULL DEFAULT 'nuevo'
        CHECK (estado IN ('nuevo','en_proceso','atendido','descartado')),
    notificado BOOLEAN DEFAULT FALSE,
    fecha TIMESTAMPTZ DEFAULT now(),
    fecha_actualizacion TIMESTAMPTZ DEFAULT now(),
    UNIQUE (origen, message_id)
);
CREATE INDEX IF NOT EXISTS idx_alertas_estado ON alertas_pedido(estado, fecha DESC);
CREATE INDEX IF NOT EXISTS idx_alertas_numero ON alertas_pedido(numero, fecha DESC);

CREATE TABLE IF NOT EXISTS push_suscripciones (
    id SERIAL PRIMARY KEY,
    endpoint TEXT NOT NULL UNIQUE,
    datos JSONB NOT NULL,
    fecha TIMESTAMPTZ DEFAULT now()
);

-- ---------- Publicación automática diaria ----------
CREATE TABLE IF NOT EXISTS fotos_promocion (
    id SERIAL PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    descripcion TEXT DEFAULT '',
    activo BOOLEAN DEFAULT TRUE,
    fecha_alta TIMESTAMPTZ DEFAULT now()
);

-- Cuándo se usó cada foto por última vez (fotos de promoción y de productos)
CREATE TABLE IF NOT EXISTS uso_fotos (
    url TEXT PRIMARY KEY,
    veces INTEGER NOT NULL DEFAULT 0,
    ultima_vez TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS publicaciones_auto (
    id SERIAL PRIMARY KEY,
    fecha DATE NOT NULL,
    canal TEXT NOT NULL CHECK (canal IN ('facebook','whatsapp')),
    estado TEXT NOT NULL CHECK (estado IN ('ok','error','omitido')),
    intentos INTEGER NOT NULL DEFAULT 1,
    detalle TEXT DEFAULT '',
    foto_url TEXT,
    fecha_actualizacion TIMESTAMPTZ DEFAULT now(),
    UNIQUE (fecha, canal)
);

ALTER TABLE mensaje_dia ADD COLUMN IF NOT EXISTS foto_url TEXT;
ALTER TABLE mensaje_dia ADD COLUMN IF NOT EXISTS plantilla_json JSONB;

INSERT INTO configuracion (clave, valor) VALUES
    ('palabras_clave_pedido', 'carne, precio, pedido, pedir, encargo, encargar, apartar, kilo, kilos, kg, cuanto cuesta, cuanto sale, cuesta, cuestan, bistec, arrachera, costilla, molida, chuleta, chorizo, cecina, res, cerdo, pollo, menudo'),
    ('auto_publicar_activo', 'true'),
    ('auto_publicar_hora', '09:00'),
    ('auto_publicar_facebook', 'true'),
    ('auto_publicar_whatsapp', 'true')
ON CONFLICT (clave) DO NOTHING;
