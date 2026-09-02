from flask import Flask, jsonify, request, render_template, send_from_directory
import psycopg2
import psycopg2.extras
import os
import requests
from datetime import date
import uuid

app = Flask(__name__)

DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

def publicar_en_facebook(texto):
    """Publica el mensaje del día como post en la Página de Facebook.
    Requiere FACEBOOK_PAGE_ID y FACEBOOK_PAGE_ACCESS_TOKEN en variables de entorno.
    Si no están configuradas, simplemente no publica (no rompe el flujo)."""
    page_id = os.environ.get("FACEBOOK_PAGE_ID")
    token = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN")
    if not page_id or not token:
        return {"publicado": False, "motivo": "Facebook no configurado (faltan variables de entorno)"}

    try:
        resp = requests.post(
            f"https://graph.facebook.com/v20.0/{page_id}/feed",
            data={"message": texto, "access_token": token},
            timeout=10
        )
        if resp.status_code == 200:
            return {"publicado": True, "id_post": resp.json().get("id")}
        return {"publicado": False, "motivo": resp.text}
    except Exception as e:
        return {"publicado": False, "motivo": str(e)}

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
    if isinstance(opciones, list):
        opciones = "{" + ",".join(f'"{o}"' for o in opciones) + "}"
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
    if isinstance(opciones, list):
        opciones = "{" + ",".join(f'"{o}"' for o in opciones) + "}"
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

@app.route("/api/productos/<int:producto_id>/foto", methods=["POST"])
def subir_foto(producto_id):
    archivo = request.files.get("foto")
    if not archivo:
        return jsonify({"ok": False, "motivo": "Falta el archivo 'foto'"}), 400
    nombre = f"{producto_id}_{uuid.uuid4().hex[:8]}.jpg"
    ruta = os.path.join(UPLOAD_DIR, nombre)
    archivo.save(ruta)
    url = f"/static/uploads/{nombre}"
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
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT nombre, precio, precio_oferta, en_oferta, unidad FROM productos WHERE disponible = true ORDER BY nombre;")
    productos = cur.fetchall()
    cur.close()
    conn.close()

    dia = DIAS_ES[date.today().weekday()]
    lineas = []
    for p in productos:
        if p["en_oferta"] and p["precio_oferta"]:
            lineas.append(f"🔥 {p['nombre']} - ${p['precio_oferta']} / {p['unidad']} (antes ${p['precio']})")
        else:
            lineas.append(f"🥩 {p['nombre']} - ${p['precio']} / {p['unidad']}")
    cuerpo = "\n".join(lineas) if lineas else "(agrega productos disponibles en el inventario)"

    return jsonify({"dia_semana": dia, "cuerpo_ofertas": cuerpo})

@app.route("/api/mensaje-dia", methods=["POST"])
def guardar_mensaje_dia():
    data = request.get_json()
    dia_semana = data.get("dia_semana")
    cuerpo_ofertas = data.get("cuerpo_ofertas", "")
    publicar = bool(data.get("publicar", False))

    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("SELECT valor FROM configuracion WHERE clave = 'nombre_negocio';")
    fila = cur.fetchone()
    nombre_negocio = fila["valor"] if fila else "nuestro negocio"
    cur.execute("SELECT valor FROM configuracion WHERE clave = 'direccion_negocio';")
    fila = cur.fetchone()
    direccion = fila["valor"] if fila else ""

    texto_completo = (
        f"¡Feliz {dia_semana}! 🥩 {nombre_negocio} les ofrece:\n\n"
        f"{cuerpo_ofertas}\n\n"
        f"📍 Estamos ubicados en {direccion}"
    )

    cur.execute(
        """INSERT INTO mensaje_dia (fecha, dia_semana, cuerpo_ofertas, texto_completo, usado)
           VALUES (CURRENT_DATE, %s, %s, %s, %s) RETURNING id;""",
        (dia_semana, cuerpo_ofertas, texto_completo, not publicar)
    )
    nuevo_id = cur.fetchone()["id"]
    conn.commit()
    cur.close()
    conn.close()

    # Si se pidió publicar, queda marcado como NO usado (usado=false).
    # El workflow de campaña (cron) en n8n lo detecta y lo envía en lotes.
    response = {"ok": True, "id": nuevo_id, "texto_completo": texto_completo, "publicar": publicar}

    resultado_facebook = publicar_en_facebook(texto_completo)

    response["facebook"] = resultado_facebook
    return jsonify(response)

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))