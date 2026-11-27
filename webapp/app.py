from flask import Flask, Response, jsonify, request, render_template, send_from_directory
import hmac
import logging
import psycopg2
import psycopg2.extras
import os
import time
import uuid

import promociones
from promociones import DIAS_ES, UPLOAD_DIR

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("panel")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # fotos de hasta 25 MB en total por subida

os.makedirs(UPLOAD_DIR, exist_ok=True)
EXTENSIONES_FOTO = {".jpg", ".jpeg", ".png", ".webp"}

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MIGRACIONES = os.environ.get("MIGRACIONES_PATH") or next(
    (p for p in (os.path.join(BASE_DIR, "migraciones.sql"), os.path.join(BASE_DIR, "..", "migraciones.sql"))
     if os.path.exists(p)), None)

# Rutas que no piden contraseña: las fotos deben ser públicas para que Meta/Facebook las descarguen
RUTAS_PUBLICAS = ("/static/", "/manifest.json", "/service-worker.js", "/salud")


@app.before_request
def exigir_contrasena():
    """Si PANEL_PASSWORD está configurada, el panel pide usuario y contraseña."""
    password = os.environ.get("PANEL_PASSWORD")
    if not password or request.path.startswith(RUTAS_PUBLICAS):
        return None
    usuario = os.environ.get("PANEL_USUARIO", "admin")
    auth = request.authorization
    if auth and hmac.compare_digest(auth.username or "", usuario) and hmac.compare_digest(auth.password or "", password):
        return None
    return Response("Acceso restringido", 401, {"WWW-Authenticate": 'Basic realm="Panel"'})


@app.route("/salud")
def salud():
    return "ok"


@app.route("/manifest.json")
def manifest():
    return send_from_directory("static", "manifest.json", mimetype="application/manifest+json")

@app.route("/service-worker.js")
def service_worker():
    return send_from_directory("static", "service-worker.js", mimetype="application/javascript")

def get_conn():
    return psycopg2.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        dbname=os.environ.get("DB_NAME", "whatsapp_crm"),
        user=os.environ.get("DB_USER", "crm_user"),
        password=os.environ.get("DB_PASSWORD"),
        port=os.environ.get("DB_PORT", "5432"),
    )


def aplicar_migraciones():
    """Crea las tablas/columnas nuevas si faltan (seguro de correr muchas veces)."""
    if not MIGRACIONES:
        log.warning("No se encontró migraciones.sql; se omiten migraciones")
        return
    sql = open(MIGRACIONES, encoding="utf-8").read()
    for _ in range(30):
        try:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_lock(724001);")
                    try:
                        cur.execute(sql)
                    finally:
                        cur.execute("SELECT pg_advisory_unlock(724001);")
                conn.commit()
            finally:
                conn.close()
            log.info("Migraciones aplicadas")
            return
        except psycopg2.OperationalError as e:
            log.info("Esperando a Postgres (%s)...", str(e).strip()[:80])
            time.sleep(2)
    log.error("No se pudo conectar a Postgres para migrar")

@app.route("/")
def index():
    return render_template("index.html")

# ---------- Inventario ----------

@app.route("/api/productos", methods=["GET"])
def listar_productos():
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("""SELECT id, nombre, precio, precio_oferta, en_oferta, unidad,
                   stock_disponible, disponible, foto_url, opciones
                   FROM productos ORDER BY nombre;""")
    productos = cur.fetchall()
    for p in productos:
        p["opciones"] = p.get("opciones") or []
    cur.close()
    conn.close()
    return jsonify(productos)

@app.route("/api/productos/<int:producto_id>", methods=["PUT"])
def actualizar_producto(producto_id):
    data = request.get_json()
    conn = get_conn()
    cur = conn.cursor()
    opciones = data.get("opciones")
    if isinstance(opciones, str):
        opciones = [o.strip() for o in opciones.split(",") if o.strip()]
    cur.execute(
        """UPDATE productos
           SET precio = %s, precio_oferta = %s, en_oferta = %s,
               stock_disponible = %s, disponible = %s, opciones = %s,
               fecha_actualizacion = now()
           WHERE id = %s;""",
        (data.get("precio"), data.get("precio_oferta"), data.get("en_oferta"),
         data.get("stock_disponible"), data.get("disponible"), opciones, producto_id)
    )
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/productos", methods=["POST"])
def crear_producto():
    data = request.get_json()
    nombre = data.get("nombre", "").strip()
    conn = get_conn()
    cur = conn.cursor()
    opciones = data.get("opciones")
    if isinstance(opciones, str):
        opciones = [o.strip() for o in opciones.split(",") if o.strip()]
    cur.execute(
        """INSERT INTO productos (nombre, nombre_normalizado, precio, precio_oferta, en_oferta,
           unidad, stock_disponible, disponible, opciones)
           VALUES (%s, lower(%s), %s, %s, %s, %s, %s, true, %s)
           ON CONFLICT (nombre_normalizado) DO NOTHING;""",
        (nombre, nombre, data.get("precio"), data.get("precio_oferta"),
         data.get("en_oferta"), data.get("unidad", "kg"), data.get("stock_disponible"), opciones)
    )
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True})

def guardar_imagen(archivo, prefijo):
    ext = os.path.splitext(archivo.filename or "")[1].lower() or ".jpg"
    if ext not in EXTENSIONES_FOTO or not (archivo.mimetype or "").startswith("image/"):
        return None
    nombre = f"{prefijo}_{uuid.uuid4().hex[:8]}{'.jpg' if ext == '.jpeg' else ext}"
    archivo.save(os.path.join(UPLOAD_DIR, nombre))
    return f"/static/uploads/{nombre}"


@app.route("/api/productos/<int:producto_id>/foto", methods=["POST"])
def subir_foto(producto_id):
    archivo = request.files.get("foto")
    if not archivo:
        return jsonify({"ok": False, "motivo": "Falta el archivo 'foto'"}), 400
    url = guardar_imagen(archivo, str(producto_id))
    if not url:
        return jsonify({"ok": False, "motivo": "Solo se aceptan fotos JPG, PNG o WEBP"}), 400
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE productos SET foto_url = %s, fecha_actualizacion = now() WHERE id = %s;", (url, producto_id))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True, "foto_url": url})

@app.route("/static/uploads/<path:nombre>")
def servir_foto(nombre):
    return send_from_directory(UPLOAD_DIR, nombre)

# ---------- Configuracion (nombre del negocio y direccion) ----------

@app.route("/api/configuracion", methods=["GET"])
def obtener_configuracion():
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT clave, valor FROM configuracion WHERE clave IN ('nombre_negocio','direccion_negocio','banco_nombre','banco_cuenta','banco_clabe');")
    rows = {r["clave"]: r["valor"] for r in cur.fetchall()}
    cur.close()
    conn.close()
    return jsonify(rows)

@app.route("/api/configuracion", methods=["PUT"])
def actualizar_configuracion():
    data = request.get_json()
    conn = get_conn()
    cur = conn.cursor()
    for clave in ("nombre_negocio", "direccion_negocio", "banco_nombre", "banco_cuenta", "banco_clabe"):
        if clave in data:
            cur.execute(
                "INSERT INTO configuracion (clave, valor) VALUES (%s, %s) ON CONFLICT (clave) DO UPDATE SET valor = EXCLUDED.valor;",
                (clave, data[clave])
            )
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True})

# ---------- Contactos de difusion ----------

@app.route("/api/contactos", methods=["GET"])
def listar_contactos():
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT id, numero_whatsapp, nombre, activo, opt_in, fecha_alta FROM contactos_difusion ORDER BY fecha_alta DESC;")
    contactos = cur.fetchall()
    cur.close()
    conn.close()
    return jsonify(contactos)

@app.route("/api/contactos", methods=["POST"])
def crear_contacto():
    data = request.get_json()
    numero = data.get("numero_whatsapp", "").strip()
    if not numero:
        return jsonify({"ok": False, "motivo": "Falta número"}), 400
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """INSERT INTO contactos_difusion (numero_whatsapp, nombre, activo, opt_in)
           VALUES (%s, %s, %s, %s)
           ON CONFLICT (numero_whatsapp) DO UPDATE SET nombre = EXCLUDED.nombre, activo = EXCLUDED.activo, opt_in = EXCLUDED.opt_in;""",
        (numero, data.get("nombre"), data.get("activo", True), data.get("opt_in", True))
    )
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/contactos/<int:contacto_id>", methods=["PUT"])
def actualizar_contacto(contacto_id):
    data = request.get_json()
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "UPDATE contactos_difusion SET nombre = %s, activo = %s, opt_in = %s WHERE id = %s;",
        (data.get("nombre"), data.get("activo", True), data.get("opt_in", True), contacto_id)
    )
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/contactos/<int:contacto_id>", methods=["DELETE"])
def eliminar_contacto(contacto_id):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM contactos_difusion WHERE id = %s;", (contacto_id,))
    conn.commit()
    cur.close()
    conn.close()
    return jsonify({"ok": True})

# ---------- Mensaje del dia ----------

@app.route("/api/mensaje-dia/sugerido", methods=["GET"])
def sugerir_mensaje_dia():
    """Arma un borrador automático con los productos disponibles del catálogo."""
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            lineas = promociones.lineas_ofertas(cur)
    finally:
        conn.close()
    cuerpo = "\n".join(lineas) if lineas else "(agrega productos disponibles en el inventario)"
    return jsonify({"dia_semana": DIAS_ES[promociones.hoy().weekday()], "cuerpo_ofertas": cuerpo})


@app.route("/api/mensaje-dia", methods=["POST"])
def guardar_mensaje_dia():
    data = request.get_json()
    dia_semana = (data.get("dia_semana") or "").strip()
    cuerpo_ofertas = (data.get("cuerpo_ofertas") or "").strip()
    publicar = bool(data.get("publicar", False))
    if not dia_semana or not cuerpo_ofertas:
        return jsonify({"ok": False, "motivo": "Falta el día o las ofertas"}), 400

    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            texto_completo = promociones.armar_texto(cur, dia_semana, cuerpo_ofertas)
            response = {"ok": True, "texto_completo": texto_completo, "publicar": publicar}
            if publicar:
                # Queda en cola (usado=false): el Workflow 6 de n8n lo difunde por lotes
                foto = promociones.elegir_foto(cur)
                response["id"] = promociones.encolar_whatsapp(cur, dia_semana, cuerpo_ofertas, texto_completo, foto)
                response["foto_url"] = foto
            else:
                cur.execute(
                    """INSERT INTO mensaje_dia (fecha, dia_semana, cuerpo_ofertas, texto_completo, usado)
                       VALUES (%s, %s, %s, %s, true) RETURNING id;""",
                    (promociones.hoy(), dia_semana, cuerpo_ofertas, texto_completo))
                response["id"] = cur.fetchone()["id"]
        conn.commit()
    finally:
        conn.close()

    # Solo se publica en Facebook cuando se pide publicar (guardar borrador no publica)
    if publicar:
        response["facebook"] = promociones.publicar_facebook(texto_completo, response.get("foto_url"))
    return jsonify(response)


# ---------- Galería de fotos para promociones (rotan cada día) ----------

@app.route("/api/fotos-promocion", methods=["GET"])
def listar_fotos_promocion():
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("""SELECT f.id, f.url, f.descripcion, f.activo, coalesce(u.veces, 0) AS veces, u.ultima_vez
                           FROM fotos_promocion f LEFT JOIN uso_fotos u ON u.url = f.url
                           ORDER BY f.fecha_alta DESC;""")
            return jsonify(cur.fetchall())
    finally:
        conn.close()


@app.route("/api/fotos-promocion", methods=["POST"])
def subir_fotos_promocion():
    archivos = request.files.getlist("fotos")
    if not archivos:
        return jsonify({"ok": False, "motivo": "No se recibieron fotos"}), 400
    guardadas, rechazadas = 0, 0
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for a in archivos:
                url = guardar_imagen(a, "promo")
                if not url:
                    rechazadas += 1
                    continue
                cur.execute("INSERT INTO fotos_promocion (url, descripcion) VALUES (%s, %s) ON CONFLICT DO NOTHING;",
                            (url, request.form.get("descripcion", "")))
                guardadas += 1
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True, "guardadas": guardadas, "rechazadas": rechazadas})


@app.route("/api/fotos-promocion/<int:foto_id>", methods=["PUT"])
def actualizar_foto_promocion(foto_id):
    data = request.get_json() or {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE fotos_promocion SET activo = %s WHERE id = %s;", (bool(data.get("activo")), foto_id))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/fotos-promocion/<int:foto_id>", methods=["DELETE"])
def eliminar_foto_promocion(foto_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM fotos_promocion WHERE id = %s RETURNING url;", (foto_id,))
            fila = cur.fetchone()
        conn.commit()
    finally:
        conn.close()
    if fila:
        ruta = promociones.ruta_local(fila[0])
        if ruta:
            os.remove(ruta)
    return jsonify({"ok": True})


# ---------- Publicación automática diaria ----------

CLAVES_AUTO = ("auto_publicar_activo", "auto_publicar_hora", "auto_publicar_facebook", "auto_publicar_whatsapp")


@app.route("/api/auto-publicacion", methods=["GET"])
def obtener_auto_publicacion():
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cfg = {c: promociones.leer_config(cur, c) for c in CLAVES_AUTO}
            cur.execute("""SELECT fecha, canal, estado, detalle, foto_url, intentos, fecha_actualizacion
                           FROM publicaciones_auto ORDER BY fecha DESC, canal LIMIT 20;""")
            historial = cur.fetchall()
            for h in historial:
                h["fecha"] = h["fecha"].isoformat()
            proxima_foto = promociones.elegir_foto(cur, marcar=False)
    finally:
        conn.close()
    return jsonify({
        "activo": promociones.es_verdad(cfg["auto_publicar_activo"]),
        "hora": cfg["auto_publicar_hora"] or "09:00",
        "facebook": promociones.es_verdad(cfg["auto_publicar_facebook"]),
        "whatsapp": promociones.es_verdad(cfg["auto_publicar_whatsapp"]),
        "historial": historial,
        "proxima_foto": proxima_foto,
        "zona_horaria": str(promociones.ZONA),
    })


@app.route("/api/auto-publicacion", methods=["PUT"])
def guardar_auto_publicacion():
    data = request.get_json() or {}
    try:
        hh, mm = [int(x) for x in str(data.get("hora", "09:00"))[:5].split(":")]
        if not (0 <= hh < 24 and 0 <= mm < 60):
            raise ValueError
    except ValueError:
        return jsonify({"ok": False, "motivo": "Hora inválida (usa HH:MM)"}), 400
    valores = {
        "auto_publicar_activo": "true" if data.get("activo") else "false",
        "auto_publicar_hora": f"{hh:02d}:{mm:02d}",
        "auto_publicar_facebook": "true" if data.get("facebook") else "false",
        "auto_publicar_whatsapp": "true" if data.get("whatsapp") else "false",
    }
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for clave, valor in valores.items():
                cur.execute("INSERT INTO configuracion (clave, valor) VALUES (%s, %s) "
                            "ON CONFLICT (clave) DO UPDATE SET valor = EXCLUDED.valor;", (clave, valor))
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True})


@app.route("/api/auto-publicacion/ahora", methods=["POST"])
def publicar_ahora():
    """Publica la promoción del día en este momento (para probar o adelantarla)."""
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            resumen = promociones.publicar_promocion_del_dia(cur, forzar=True)
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True, "resumen": resumen})


aplicar_migraciones()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
