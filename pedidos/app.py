"""App de Pedidos.

- Recibe los mensajes de WhatsApp de los dos números:
    * Negocio: webhook oficial de Meta (Cloud API) -> /webhook/meta
    * Personal: servicio "whatsapp-personal" (dispositivo vinculado) -> /interno/mensaje
- Si el mensaje trae palabras clave (carne, precio, pedido, kilo...) crea una alerta
  y notifica al dueño en el celular al instante.
- Reenvía el webhook de Meta a n8n para que el bot con IA siga funcionando igual.
"""
import hashlib
import hmac
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone

import psycopg2
import psycopg2.extras
import requests
from flask import Flask, Response, jsonify, render_template, request, send_from_directory

import detector
import notificador

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("pedidos")

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MIGRACIONES = os.environ.get("MIGRACIONES_PATH") or next(
    (p for p in (os.path.join(BASE_DIR, "migraciones.sql"), os.path.join(BASE_DIR, "..", "migraciones.sql"))
     if os.path.exists(p)), None)
INTERNAL_TOKEN = os.environ.get("INTERNAL_TOKEN", "")
ESPERA_NOTIF_MIN = int(os.environ.get("NOTIF_ESPERA_MIN", "3"))


# ---------- Base de datos ----------

def get_conn():
    return psycopg2.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        dbname=os.environ.get("DB_NAME", "whatsapp_crm"),
        user=os.environ.get("DB_USER", "crm_user"),
        password=os.environ.get("DB_PASSWORD"),
        port=os.environ.get("DB_PORT", "5432"),
    )


def db(fn):
    """Abre conexión + cursor tipo dict, hace commit al final y siempre cierra."""
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            resultado = fn(cur)
        conn.commit()
        return resultado
    finally:
        conn.close()


def aplicar_migraciones():
    if not MIGRACIONES:
        log.warning("No se encontró migraciones.sql; se omiten migraciones")
        return
    sql = open(MIGRACIONES, encoding="utf-8").read()
    for intento in range(30):
        try:
            def _m(cur):
                cur.execute("SELECT pg_advisory_lock(724001);")
                try:
                    cur.execute(sql)
                finally:
                    cur.execute("SELECT pg_advisory_unlock(724001);")
            db(_m)
            log.info("Migraciones aplicadas")
            return
        except psycopg2.OperationalError as e:
            log.info("Esperando a Postgres (%s)...", str(e).strip()[:80])
            time.sleep(2)
    log.error("No se pudo conectar a Postgres para migrar")


def leer_config(cur, clave, defecto=""):
    cur.execute("SELECT valor FROM configuracion WHERE clave = %s;", (clave,))
    fila = cur.fetchone()
    return fila["valor"] if fila else defecto


def guardar_config(cur, clave, valor):
    cur.execute(
        "INSERT INTO configuracion (clave, valor) VALUES (%s, %s) "
        "ON CONFLICT (clave) DO UPDATE SET valor = EXCLUDED.valor;",
        (clave, valor),
    )


_cache_palabras = {"t": 0, "v": []}


def palabras_clave(cur):
    if time.time() - _cache_palabras["t"] > 30:
        _cache_palabras["v"] = detector.parsear_palabras(leer_config(cur, "palabras_clave_pedido"))
        _cache_palabras["t"] = time.time()
    return _cache_palabras["v"]


# ---------- Seguridad ----------

RUTAS_PUBLICAS = ("/webhook/", "/interno/", "/static/", "/sw.js", "/manifest.json", "/salud")


@app.before_request
def exigir_contrasena():
    """Si PANEL_PASSWORD está configurada, la app pide usuario y contraseña."""
    password = os.environ.get("PANEL_PASSWORD")
    if not password or request.path.startswith(RUTAS_PUBLICAS):
        return None
    usuario = os.environ.get("PANEL_USUARIO", "admin")
    auth = request.authorization
    if auth and hmac.compare_digest(auth.username or "", usuario) and hmac.compare_digest(auth.password or "", password):
        return None
    return Response("Acceso restringido", 401, {"WWW-Authenticate": 'Basic realm="Pedidos"'})


def es_interno():
    token = request.headers.get("X-Token", "")
    return bool(INTERNAL_TOKEN) and hmac.compare_digest(token, INTERNAL_TOKEN)


def solo_digitos(numero):
    return "".join(c for c in (numero or "") if c.isdigit())


# ---------- Lógica principal ----------

def procesar_mensaje(origen, message_id, numero, nombre, texto):
    """Revisa un mensaje entrante; si parece pedido crea alerta y notifica."""
    if not texto or not message_id:
        return None
    dueno = solo_digitos(os.environ.get("NUMERO_DUENO"))
    if dueno and numero and solo_digitos(numero) == dueno:
        return None

    def _p(cur):
        encontradas = detector.detectar(texto, palabras_clave(cur))
        if not encontradas:
            return None
        cur.execute(
            """INSERT INTO alertas_pedido (origen, message_id, numero, nombre, texto, palabras)
               VALUES (%s, %s, %s, %s, %s, %s)
               ON CONFLICT (origen, message_id) DO NOTHING RETURNING id;""",
            (origen, message_id, numero, nombre, texto, encontradas),
        )
        fila = cur.fetchone()
        if not fila:
            return None  # mensaje repetido
        alerta_id = fila["id"]

        # Para no llenar el celular de avisos: 1 notificación por cliente cada N minutos
        cur.execute(
            """SELECT 1 FROM alertas_pedido
               WHERE notificado AND id <> %s AND origen = %s
                 AND coalesce(numero, nombre, '') = coalesce(%s, %s, '')
                 AND fecha > now() - (%s || ' minutes')::interval LIMIT 1;""",
            (alerta_id, origen, numero, nombre, str(ESPERA_NOTIF_MIN)),
        )
        if cur.fetchone():
            return {"id": alerta_id, "notificado": False, "palabras": encontradas}

        etiqueta = "Personal" if origen == "personal" else "Negocio"
        quien = nombre or (f"+{numero}" if numero else "Cliente")
        titulo = f"🥩 Posible pedido ({etiqueta}) — {quien}"
        cuerpo = texto if len(texto) <= 180 else texto[:177] + "..."
        notificador.notificar(cur, titulo, cuerpo, url=f"/?alerta={alerta_id}", tag=f"alerta-{numero or quien}")
        cur.execute("UPDATE alertas_pedido SET notificado = true WHERE id = %s;", (alerta_id,))
        return {"id": alerta_id, "notificado": True, "palabras": encontradas}

    return db(_p)


def texto_de_mensaje_meta(msg):
    tipo = msg.get("type")
    if tipo == "text":
        return msg.get("text", {}).get("body", "")
    if tipo == "button":
        return msg.get("button", {}).get("text", "")
    if tipo == "interactive":
        i = msg.get("interactive", {})
        return (i.get("button_reply") or i.get("list_reply") or {}).get("title", "")
    if tipo in ("image", "video", "document"):
        return msg.get(tipo, {}).get("caption", "")
    return ""


def reenviar_a_n8n(cuerpo_crudo, firma):
    urls = [u.strip() for u in os.environ.get("N8N_WEBHOOK_URLS", "").split(",") if u.strip()]
    headers = {"Content-Type": "application/json"}
    if firma:
        headers["X-Hub-Signature-256"] = firma
    for url in urls:
        try:
            requests.post(url, data=cuerpo_crudo, headers=headers, timeout=15)
        except Exception as e:
            log.warning("No se pudo reenviar a n8n (%s): %s", url, e)


# ---------- Webhook de Meta (número de negocio) ----------

@app.route("/webhook/meta", methods=["GET"])
def verificar_webhook():
    if (request.args.get("hub.mode") == "subscribe"
            and request.args.get("hub.verify_token") == os.environ.get("META_VERIFY_TOKEN")):
        return request.args.get("hub.challenge", ""), 200
    return "Token inválido", 403


@app.route("/webhook/meta", methods=["POST"])
def recibir_webhook():
    crudo = request.get_data()
    firma = request.headers.get("X-Hub-Signature-256", "")
    secreto = os.environ.get("META_APP_SECRET")
    if secreto:
        esperada = "sha256=" + hmac.new(secreto.encode(), crudo, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(firma, esperada):
            return "Firma inválida", 403

    # El bot de n8n recibe el mensaje igual que antes (en segundo plano para responder rápido a Meta)
    threading.Thread(target=reenviar_a_n8n, args=(crudo, firma), daemon=True).start()

    try:
        body = json.loads(crudo or b"{}")
    except ValueError:
        return "ok", 200
    for entry in body.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            nombres = {c.get("wa_id"): c.get("profile", {}).get("name") for c in value.get("contacts", [])}
            for msg in value.get("messages", []):
                try:
                    procesar_mensaje("negocio", msg.get("id"), msg.get("from"),
                                     nombres.get(msg.get("from")), texto_de_mensaje_meta(msg))
                except Exception:
                    log.exception("Error procesando mensaje de Meta")
    return "ok", 200


# ---------- Endpoints internos (otros contenedores) ----------

@app.route("/interno/mensaje", methods=["POST"])
def mensaje_interno():
    if not es_interno():
        return jsonify({"ok": False}), 403
    d = request.get_json(force=True)
    r = procesar_mensaje(d.get("origen", "personal"), d.get("message_id"), d.get("numero"),
                         d.get("nombre"), d.get("texto", ""))
    return jsonify({"ok": True, "alerta": r})


@app.route("/interno/whatsapp-personal/estado", methods=["POST"])
def estado_personal_interno():
    if not es_interno():
        return jsonify({"ok": False}), 403
    d = request.get_json(force=True)
    d["actualizado"] = datetime.now(timezone.utc).isoformat()
    anterior = db(lambda cur: leer_config(cur, "wa_personal_estado", "{}"))
    db(lambda cur: guardar_config(cur, "wa_personal_estado", json.dumps(d)))
    try:
        estado_anterior = json.loads(anterior).get("estado")
    except ValueError:
        estado_anterior = None
    if d.get("estado") == "desconectado" and estado_anterior == "conectado":
        db(lambda cur: notificador.notificar(
            cur, "⚠️ WhatsApp personal desconectado",
            "Abre la app de Pedidos → Ajustes y vuelve a escanear el código QR.", url="/?tab=ajustes"))
    return jsonify({"ok": True})


@app.route("/interno/notificar", methods=["POST"])
def notificar_interno():
    if not es_interno():
        return jsonify({"ok": False}), 403
    d = request.get_json(force=True)
    r = db(lambda cur: notificador.notificar(cur, d.get("titulo", "Aviso"), d.get("cuerpo", ""), url=d.get("url", "/")))
    return jsonify({"ok": True, "resultado": r})


# ---------- Interfaz y API de la app ----------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/salud")
def salud():
    return "ok"


@app.route("/manifest.json")
def manifest():
    return send_from_directory("static", "manifest.json", mimetype="application/manifest+json")


@app.route("/sw.js")
def service_worker():
    resp = send_from_directory("static", "sw.js", mimetype="application/javascript")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/api/alertas")
def listar_alertas():
    estado = request.args.get("estado")
    def _l(cur):
        if estado and estado != "todos":
            cur.execute("SELECT * FROM alertas_pedido WHERE estado = %s ORDER BY fecha DESC LIMIT 200;", (estado,))
        else:
            cur.execute("SELECT * FROM alertas_pedido ORDER BY fecha DESC LIMIT 200;")
        filas = cur.fetchall()
        cur.execute("SELECT estado, count(*) AS n FROM alertas_pedido GROUP BY estado;")
        conteo = {r["estado"]: r["n"] for r in cur.fetchall()}
        return {"alertas": filas, "conteo": conteo}
    return jsonify(db(_l))


@app.route("/api/alertas/<int:alerta_id>", methods=["PUT"])
def actualizar_alerta(alerta_id):
    estado = (request.get_json(force=True) or {}).get("estado")
    if estado not in ("nuevo", "en_proceso", "atendido", "descartado"):
        return jsonify({"ok": False, "motivo": "Estado inválido"}), 400
    db(lambda cur: cur.execute(
        "UPDATE alertas_pedido SET estado = %s, fecha_actualizacion = now() WHERE id = %s;", (estado, alerta_id)))
    return jsonify({"ok": True})


@app.route("/api/pedidos")
def listar_pedidos():
    def _l(cur):
        cur.execute("""SELECT p.id, p.detalle, p.total, p.metodo_pago, p.estado, p.preferencias,
                              p.recogida_hora, p.recogida_nombre, p.fecha_creacion,
                              c.numero_whatsapp, c.nombre
                       FROM pedidos p LEFT JOIN clientes c ON c.id = p.cliente_id
                       ORDER BY p.fecha_creacion DESC LIMIT 100;""")
        return cur.fetchall()
    return jsonify(db(_l))


@app.route("/api/palabras", methods=["GET"])
def obtener_palabras():
    return jsonify({"palabras": db(lambda cur: leer_config(cur, "palabras_clave_pedido"))})


@app.route("/api/palabras", methods=["PUT"])
def guardar_palabras():
    palabras = detector.parsear_palabras((request.get_json(force=True) or {}).get("palabras", ""))
    if not palabras:
        return jsonify({"ok": False, "motivo": "Agrega al menos una palabra"}), 400
    db(lambda cur: guardar_config(cur, "palabras_clave_pedido", ", ".join(palabras)))
    _cache_palabras["t"] = 0
    return jsonify({"ok": True, "palabras": ", ".join(palabras)})


@app.route("/api/probar-texto", methods=["POST"])
def probar_texto():
    texto = (request.get_json(force=True) or {}).get("texto", "")
    return jsonify({"palabras": db(lambda cur: detector.detectar(texto, palabras_clave(cur)))})


@app.route("/api/push/clave")
def clave_push():
    return jsonify({"clave": db(lambda cur: notificador.obtener_vapid(cur)[1])})


@app.route("/api/push/suscribir", methods=["POST"])
def suscribir_push():
    sub = request.get_json(force=True) or {}
    if not sub.get("endpoint"):
        return jsonify({"ok": False}), 400
    db(lambda cur: cur.execute(
        "INSERT INTO push_suscripciones (endpoint, datos) VALUES (%s, %s) "
        "ON CONFLICT (endpoint) DO UPDATE SET datos = EXCLUDED.datos;",
        (sub["endpoint"], json.dumps(sub))))
    return jsonify({"ok": True})


@app.route("/api/push/probar", methods=["POST"])
def probar_push():
    r = db(lambda cur: notificador.notificar(cur, "🥩 Prueba de notificación", "Así te llegarán los avisos de pedidos."))
    return jsonify({"ok": True, "resultado": r})


@app.route("/api/whatsapp-personal")
def estado_personal():
    try:
        return jsonify(json.loads(db(lambda cur: leer_config(cur, "wa_personal_estado", "{}"))))
    except ValueError:
        return jsonify({})


aplicar_migraciones()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5001)))
