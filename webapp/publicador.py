"""Proceso en segundo plano: publica las ofertas del día automáticamente.

Corre como su propio contenedor (servicio "publicador" en docker-compose).
Revisa cada minuto; cuando llega la hora configurada en el panel publica en
Facebook y deja en cola la difusión de WhatsApp. Solo publica una vez al día
por canal (si falla, reintenta hasta 3 veces cada 15 minutos).
"""
import logging
import os
import time

import psycopg2
import psycopg2.extras
import requests

import promociones
from app import get_conn  # al importar app se aplican las migraciones

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("publicador")


def avisar_dueno(resumen):
    url = os.environ.get("PEDIDOS_INTERNO_URL")
    token = os.environ.get("INTERNAL_TOKEN")
    if not url or not token:
        return
    partes = []
    for canal in ("facebook", "whatsapp"):
        if canal in resumen:
            r = resumen[canal]
            partes.append(f"{'✅' if r['estado'] == 'ok' else '⚠️'} {canal.capitalize()}: {r['estado']}"
                          + (f" — {r.get('motivo')}" if r.get("motivo") else ""))
    try:
        requests.post(url.rstrip("/") + "/interno/notificar", headers={"X-Token": token}, timeout=15,
                      json={"titulo": "📣 Promoción del día publicada", "cuerpo": "\n".join(partes)})
    except Exception as e:
        log.warning("No se pudo avisar al dueño: %s", e)


def ciclo():
    conn = get_conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            # Candado: aunque haya dos publicadores corriendo, solo uno publica
            cur.execute("SELECT pg_try_advisory_xact_lock(724002) AS ok;")
            if not cur.fetchone()["ok"] or not promociones.toca_publicar(cur):
                conn.rollback()
                return
            resumen = promociones.publicar_promocion_del_dia(cur)
        conn.commit()
    finally:
        conn.close()
    if resumen:
        log.info("Publicación del día: %s", resumen)
        avisar_dueno(resumen)


def main():
    log.info("Publicador automático iniciado (zona horaria %s)", promociones.ZONA)
    while True:
        try:
            ciclo()
        except Exception:
            log.exception("Error en el ciclo de publicación")
        time.sleep(60)


if __name__ == "__main__":
    main()
