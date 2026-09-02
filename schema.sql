-- =========================================================
-- CRM WhatsApp con IA (Meta Cloud API) — Esquema completo
-- =========================================================

CREATE TABLE IF NOT EXISTS productos (
    id SERIAL PRIMARY KEY,
    nombre TEXT NOT NULL,
    nombre_normalizado TEXT NOT NULL UNIQUE,
    precio NUMERIC(10,2) NOT NULL CHECK (precio > 0),
    precio_oferta NUMERIC(10,2),
    en_oferta BOOLEAN DEFAULT FALSE,
    unidad TEXT DEFAULT 'kg',
    stock_disponible NUMERIC(10,2),
    disponible BOOLEAN DEFAULT TRUE,
    necesita_revision BOOLEAN DEFAULT FALSE,
    foto_url TEXT,
    opciones TEXT[] DEFAULT '{}',
    fecha_actualizacion TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS clientes (
    id SERIAL PRIMARY KEY,
    numero_whatsapp TEXT NOT NULL UNIQUE,
    nombre TEXT,
    primera_interaccion TIMESTAMPTZ DEFAULT now(),
    ultima_interaccion TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pedidos (
    id SERIAL PRIMARY KEY,
    cliente_id INTEGER REFERENCES clientes(id),
    detalle JSONB NOT NULL,
    total NUMERIC(10,2) NOT NULL,
    metodo_pago TEXT CHECK (metodo_pago IN ('efectivo','transferencia', NULL)),
    estado TEXT NOT NULL DEFAULT 'pendiente_pago'
        CHECK (estado IN (
            'pendiente_pago','pendiente_transferencia',
            'pendiente_entrega_efectivo','confirmado','entregado','cancelado'
        )),
    preferencias TEXT DEFAULT '',
    recogida_hora TEXT,
    recogida_nombre TEXT,
    fecha_creacion TIMESTAMPTZ DEFAULT now(),
    fecha_actualizacion TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS configuracion (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);

INSERT INTO configuracion (clave, valor) VALUES
    ('numero_dueno', '+52XXXXXXXXXX'),
    ('nombre_negocio', 'Carnicería El Campesino'),
    ('direccion_negocio', 'Escribe aquí tu dirección completa'),
    ('banco_nombre', ''),
    ('banco_cuenta', ''),
    ('banco_clabe', ''),
    ('hora_solicitud_catalogo', '08:00')
ON CONFLICT (clave) DO NOTHING;

CREATE TABLE IF NOT EXISTS mensajes_procesados (
    message_id TEXT PRIMARY KEY,
    fecha TIMESTAMPTZ DEFAULT now()
);

-- Contactos para campañas de difusión (mensaje del día)
CREATE TABLE IF NOT EXISTS contactos_difusion (
    id SERIAL PRIMARY KEY,
    numero_whatsapp TEXT NOT NULL UNIQUE,
    nombre TEXT,
    activo BOOLEAN DEFAULT TRUE,
    opt_in BOOLEAN DEFAULT FALSE,
    ultimo_inbound TIMESTAMPTZ,
    fecha_alta TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS contactos_excluidos (
    numero_whatsapp TEXT PRIMARY KEY,
    motivo TEXT,
    fecha_exclusion TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS campana_envios (
    id SERIAL PRIMARY KEY,
    campana_id TEXT NOT NULL,
    numero_whatsapp TEXT NOT NULL,
    lote INTEGER NOT NULL,
    enviado BOOLEAN DEFAULT FALSE,
    fecha_envio TIMESTAMPTZ
);

-- Mensaje del día, generado desde la app web
CREATE TABLE IF NOT EXISTS mensaje_dia (
    id SERIAL PRIMARY KEY,
    fecha DATE NOT NULL DEFAULT CURRENT_DATE,
    dia_semana TEXT NOT NULL,          -- ej. "lunes"
    cuerpo_ofertas TEXT NOT NULL,       -- lista de productos+precios, texto ya formateado
    texto_completo TEXT NOT NULL,       -- mensaje final ensamblado, lo que se manda como variable de la plantilla
    usado BOOLEAN DEFAULT FALSE,
    en_proceso BOOLEAN DEFAULT FALSE,
    fecha_creacion TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_pedidos_estado ON pedidos(estado);
CREATE INDEX IF NOT EXISTS idx_productos_normalizado ON productos(nombre_normalizado);
CREATE INDEX IF NOT EXISTS idx_mensaje_dia_fecha ON mensaje_dia(fecha);
