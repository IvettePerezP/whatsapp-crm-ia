"""Envío de notificaciones de pedidos al dueño.

Canales (se usan todos los que estén configurados):
  1. Notificación push en el celular (la app de Pedidos instalada como PWA).
  2. ntfy.sh (opcional, NTFY_TOPIC): app gratis de notificaciones para Android/iPhone.
  3. WhatsApp al número del dueño vía Cloud API (opcional, NOTIFICAR_WHATSAPP_DUENO=true).
"""
import base64
import json
import logging
import os

import requests
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid01
from pywebpush import WebPushException, webpush

log = logging.getLogger("pedidos.notificador")


# ---------- Claves VAPID (para push) ----------

def obtener_vapid(cur):
    """Lee las claves VAPID de la base; si no existen las genera una sola vez."""
    cur.execute("SELECT valor FROM configuracion WHERE clave = 'vapid_private_pem';")
    fila = cur.fetchone()
    if fila:
        pem = fila[0] if not isinstance(fila, dict) else fila["valor"]
        vapid = Vapid01.from_pem(pem.encode())
    else:
        vapid = Vapid01()
        vapid.generate_keys()
        pem = vapid.private_pem().decode()
        cur.execute(
            "INSERT INTO configuracion (clave, valor) VALUES ('vapid_private_pem', %s) ON CONFLICT (clave) DO NOTHING;",
            (pem,),
        )
        # Si otro proceso la creó al mismo tiempo, usamos la que quedó guardada
        cur.execute("SELECT valor FROM configuracion WHERE clave = 'vapid_private_pem';")
        fila = cur.fetchone()
        pem = fila[0] if not isinstance(fila, dict) else fila["valor"]
        vapid = Vapid01.from_pem(pem.encode())
    publica = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return vapid, base64.urlsafe_b64encode(publica).rstrip(b"=").decode()


def enviar_push(cur, titulo, cuerpo, url="/", tag=None):
    vapid, _ = obtener_vapid(cur)
    contacto = os.environ.get("VAPID_CONTACTO") or "mailto:pedidos@localhost"
    cur.execute("SELECT id, datos FROM push_suscripciones;")
    enviados = 0
    for fila in cur.fetchall():
        sid, datos = (fila["id"], fila["datos"]) if isinstance(fila, dict) else fila
        try:
            webpush(
                subscription_info=datos,
                data=json.dumps({"titulo": titulo, "cuerpo": cuerpo, "url": url, "tag": tag}),
                vapid_private_key=vapid,
                vapid_claims={"sub": contacto},
                ttl=3600,
            )
            enviados += 1
        except WebPushException as e:
            codigo = getattr(e.response, "status_code", None)
            if codigo in (404, 410):  # el celular ya no tiene esa suscripción
                cur.execute("DELETE FROM push_suscripciones WHERE id = %s;", (sid,))
            else:
                log.warning("Push falló (%s): %s", codigo, e)
        except Exception as e:  # nunca romper el flujo por una notificación
            log.warning("Push falló: %s", e)
    return enviados


def enviar_ntfy(titulo, cuerpo, url=None):
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        return False
    servidor = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    payload = {"topic": topic, "title": titulo, "message": cuerpo, "tags": ["meat_on_bone"], "priority": 4}
    if url:
        payload["click"] = url
    try:
        r = requests.post(servidor, json=payload, timeout=10)
        return r.ok
    except Exception as e:
        log.warning("ntfy falló: %s", e)
        return False


def enviar_whatsapp_dueno(cuerpo):
    if os.environ.get("NOTIFICAR_WHATSAPP_DUENO", "false").lower() != "true":
        return False
    token = os.environ.get("META_ACCESS_TOKEN")
    phone_id = os.environ.get("META_PHONE_NUMBER_ID")
    dueno = (os.environ.get("NUMERO_DUENO") or "").replace("+", "").strip()
    if not (token and phone_id and dueno):
        return False
    try:
        r = requests.post(
            f"https://graph.facebook.com/v20.0/{phone_id}/messages",
            headers={"Authorization": f"Bearer {token}"},
            json={"messaging_product": "whatsapp", "to": dueno, "type": "text",
                  "text": {"body": cuerpo[:4000]}},
            timeout=10,
        )
        if not r.ok:
            log.warning("WhatsApp al dueño falló: %s", r.text[:300])
        return r.ok
    except Exception as e:
        log.warning("WhatsApp al dueño falló: %s", e)
        return False


def notificar(cur, titulo, cuerpo, url="/", tag=None):
    """Manda la notificación por todos los canales configurados."""
    base = (os.environ.get("PEDIDOS_URL_PUBLICA") or "").rstrip("/")
    resultado = {
        "push": enviar_push(cur, titulo, cuerpo, url=url, tag=tag),
        "ntfy": enviar_ntfy(titulo, cuerpo, url=(base + url) if base else None),
        "whatsapp": enviar_whatsapp_dueno(f"{titulo}\n{cuerpo}"),
    }
    log.info("Notificación enviada: %s", resultado)
    return resultado
