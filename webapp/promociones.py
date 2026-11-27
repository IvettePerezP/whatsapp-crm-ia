"""Publicación automática diaria de ofertas y promociones.

Cada día, a la hora configurada:
  1. Elige una foto distinta (la que lleva más tiempo sin usarse) de la galería
     de promociones y de las fotos de los productos disponibles/en oferta.
  2. Arma el texto con las ofertas del inventario.
  3. Publica en la Página de Facebook (foto + texto).
  4. Deja el mensaje en cola para WhatsApp: el Workflow 6 de n8n lo difunde por
     lotes (anti-baneo) a los contactos con opt-in, usando una plantilla aprobada.
"""
import json
import logging
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

log = logging.getLogger("promociones")

DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
ZONA = ZoneInfo(os.environ.get("ZONA_HORARIA", "America/Mexico_City"))
UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "uploads")


def ahora():
    return datetime.now(ZONA)


def hoy():
    return ahora().date()


def leer_config(cur, clave, defecto=""):
    cur.execute("SELECT valor FROM configuracion WHERE clave = %s;", (clave,))
    fila = cur.fetchone()
    return fila["valor"] if fila else defecto


def es_verdad(valor):
    return str(valor).strip().lower() in ("true", "1", "si", "sí", "on")


# ---------- Contenido ----------

def lineas_ofertas(cur):
    cur.execute("""SELECT nombre, precio, precio_oferta, en_oferta, unidad FROM productos
                   WHERE disponible = true
                   ORDER BY (en_oferta AND precio_oferta IS NOT NULL) DESC, nombre;""")
    lineas = []
    for p in cur.fetchall():
        if p["en_oferta"] and p["precio_oferta"]:
            lineas.append(f"🔥 {p['nombre']} - ${p['precio_oferta']} / {p['unidad']} (antes ${p['precio']})")
        else:
            lineas.append(f"🥩 {p['nombre']} - ${p['precio']} / {p['unidad']}")
    return lineas


def armar_texto(cur, dia_semana, cuerpo_ofertas):
    nombre = leer_config(cur, "nombre_negocio", "nuestro negocio")
    direccion = leer_config(cur, "direccion_negocio", "")
    texto = f"¡Feliz {dia_semana}! 🥩 {nombre} les ofrece:\n\n{cuerpo_ofertas}"
    if direccion:
        texto += f"\n\n📍 Estamos ubicados en {direccion}"
    return texto


def elegir_foto(cur, marcar=True):
    """La foto que lleva más tiempo sin publicarse (las nunca usadas primero).

    Si se subieron fotos a la galería de promociones se usan esas; si no hay
    ninguna, se usan las fotos de los productos disponibles (primero los en oferta).
    """
    cur.execute("""
        WITH galeria AS (
            SELECT url, 0 AS prioridad FROM fotos_promocion WHERE activo
        ), productos_foto AS (
            SELECT foto_url AS url, CASE WHEN en_oferta THEN 1 ELSE 2 END AS prioridad
            FROM productos
            WHERE disponible AND foto_url IS NOT NULL AND foto_url <> ''
              AND NOT EXISTS (SELECT 1 FROM galeria)
        ), candidatas AS (
            SELECT url, min(prioridad) AS prioridad FROM (
                SELECT * FROM galeria UNION ALL SELECT * FROM productos_foto
            ) t GROUP BY url
        )
        SELECT c.url FROM candidatas c LEFT JOIN uso_fotos u ON u.url = c.url
        ORDER BY u.ultima_vez ASC NULLS FIRST, c.prioridad, random()
        LIMIT 1;""")
    fila = cur.fetchone()
    if not fila:
        return None
    if marcar:
        cur.execute("""INSERT INTO uso_fotos (url, veces, ultima_vez) VALUES (%s, 1, now())
                       ON CONFLICT (url) DO UPDATE SET veces = uso_fotos.veces + 1, ultima_vez = now();""",
                    (fila["url"],))
    return fila["url"]


def ruta_local(foto_url):
    if foto_url and foto_url.startswith("/static/uploads/"):
        ruta = os.path.join(UPLOAD_DIR, os.path.basename(foto_url))
        if os.path.exists(ruta):
            return ruta
    return None


def url_publica(foto_url):
    if not foto_url:
        return None
    if foto_url.startswith("http"):
        return foto_url
    base = (os.environ.get("WEBAPP_URL_PUBLICA") or "").rstrip("/")
    return base + foto_url if base else None


# ---------- Facebook ----------

def publicar_facebook(texto, foto_url=None):
    page_id = os.environ.get("FACEBOOK_PAGE_ID")
    token = os.environ.get("FACEBOOK_PAGE_ACCESS_TOKEN")
    if not page_id or not token or page_id.startswith("cambia_esto"):
        return {"publicado": False, "motivo": "Facebook no configurado (faltan FACEBOOK_PAGE_ID / FACEBOOK_PAGE_ACCESS_TOKEN)"}
    base = f"https://graph.facebook.com/v20.0/{page_id}"
    try:
        local = ruta_local(foto_url)
        if local:
            with open(local, "rb") as f:
                resp = requests.post(f"{base}/photos", data={"message": texto, "access_token": token},
                                     files={"source": f}, timeout=60)
        elif url_publica(foto_url):
            resp = requests.post(f"{base}/photos", data={"message": texto, "url": url_publica(foto_url),
                                                          "access_token": token}, timeout=60)
        else:
            resp = requests.post(f"{base}/feed", data={"message": texto, "access_token": token}, timeout=30)
        if resp.ok:
            d = resp.json()
            return {"publicado": True, "id_post": d.get("post_id") or d.get("id")}
        return {"publicado": False, "motivo": resp.text[:500]}
    except Exception as e:
        return {"publicado": False, "motivo": str(e)}


# ---------- WhatsApp (cola para el Workflow 6) ----------

def una_linea(texto, limite):
    """Las variables de plantilla de WhatsApp no aceptan saltos de línea."""
    t = " | ".join(l.strip() for l in str(texto).splitlines() if l.strip())
    return t if len(t) <= limite else t[: limite - 1] + "…"


def plantilla_whatsapp(cur, dia_semana, cuerpo_ofertas, foto_url=None):
    nombre = os.environ.get("META_PLANTILLA_PROMO", "mensaje_diario")
    idioma = os.environ.get("META_PLANTILLA_IDIOMA", "es_MX")
    direccion = leer_config(cur, "direccion_negocio", "") or "nuestra tienda"
    componentes = []
    link = url_publica(foto_url)
    if es_verdad(os.environ.get("META_PLANTILLA_CON_IMAGEN", "false")) and link:
        componentes.append({"type": "header", "parameters": [{"type": "image", "image": {"link": link}}]})
    componentes.append({"type": "body", "parameters": [
        {"type": "text", "text": una_linea(dia_semana, 30)},
        {"type": "text", "text": una_linea(cuerpo_ofertas, 700)},
        {"type": "text", "text": una_linea(direccion, 200)},
    ]})
    return {"name": nombre, "language": {"code": idioma}, "components": componentes}


def encolar_whatsapp(cur, dia_semana, cuerpo_ofertas, texto_completo, foto_url=None):
    plantilla = plantilla_whatsapp(cur, dia_semana, cuerpo_ofertas, foto_url)
    cur.execute(
        """INSERT INTO mensaje_dia (fecha, dia_semana, cuerpo_ofertas, texto_completo, usado, foto_url, plantilla_json)
           VALUES (%s, %s, %s, %s, false, %s, %s) RETURNING id;""",
        (hoy(), dia_semana, cuerpo_ofertas, texto_completo, foto_url, json.dumps(plantilla)),
    )
    return cur.fetchone()["id"]


# ---------- Publicación diaria ----------

def _registrar(cur, canal, estado, detalle, foto_url):
    cur.execute(
        """INSERT INTO publicaciones_auto (fecha, canal, estado, detalle, foto_url)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (fecha, canal) DO UPDATE SET estado = EXCLUDED.estado, detalle = EXCLUDED.detalle,
               foto_url = EXCLUDED.foto_url, intentos = publicaciones_auto.intentos + 1,
               fecha_actualizacion = now();""",
        (hoy(), canal, estado, str(detalle)[:1000], foto_url),
    )


def canales_pendientes(cur, forzar=False):
    canales = []
    if es_verdad(leer_config(cur, "auto_publicar_facebook", "true")):
        canales.append("facebook")
    if es_verdad(leer_config(cur, "auto_publicar_whatsapp", "true")):
        canales.append("whatsapp")
    if forzar:
        return canales
    cur.execute("""SELECT canal FROM publicaciones_auto WHERE fecha = %s
                   AND (estado IN ('ok','omitido') OR intentos >= 3
                        OR fecha_actualizacion > now() - interval '15 minutes');""", (hoy(),))
    hechos = {r["canal"] for r in cur.fetchall()}
    return [c for c in canales if c not in hechos]


def toca_publicar(cur):
    if not es_verdad(leer_config(cur, "auto_publicar_activo", "true")):
        return False
    try:
        hh, mm = [int(x) for x in leer_config(cur, "auto_publicar_hora", "09:00").split(":")[:2]]
    except ValueError:
        hh, mm = 9, 0
    n = ahora()
    return (n.hour, n.minute) >= (hh, mm)


def publicar_promocion_del_dia(cur, forzar=False):
    """Publica en los canales que falten hoy. Devuelve un resumen por canal."""
    canales = canales_pendientes(cur, forzar=forzar)
    if not canales:
        return {}
    lineas = lineas_ofertas(cur)
    if not lineas:
        for c in canales:
            _registrar(cur, c, "omitido", "No hay productos disponibles en el inventario", None)
        return {c: {"estado": "omitido"} for c in canales}

    dia = DIAS_ES[hoy().weekday()]
    cuerpo = "\n".join(lineas)
    texto = armar_texto(cur, dia, cuerpo)
    foto = elegir_foto(cur)
    resumen = {}

    if "facebook" in canales:
        r = publicar_facebook(texto, foto)
        estado = "ok" if r.get("publicado") else "error"
        _registrar(cur, "facebook", estado, r.get("id_post") or r.get("motivo"), foto)
        resumen["facebook"] = {"estado": estado, **r}

    if "whatsapp" in canales:
        cur.execute("SAVEPOINT cola_whatsapp;")
        try:
            mid = encolar_whatsapp(cur, dia, cuerpo, texto, foto)
            cur.execute("RELEASE SAVEPOINT cola_whatsapp;")
            _registrar(cur, "whatsapp", "ok", f"En cola para difusión (mensaje_dia #{mid})", foto)
            resumen["whatsapp"] = {"estado": "ok", "mensaje_dia_id": mid}
        except Exception as e:
            cur.execute("ROLLBACK TO SAVEPOINT cola_whatsapp;")
            _registrar(cur, "whatsapp", "error", str(e), foto)
            resumen["whatsapp"] = {"estado": "error", "motivo": str(e)}

    resumen["foto"] = foto
    return resumen
