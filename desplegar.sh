#!/usr/bin/env bash
# Despliegue / actualización en el VPS (Ubuntu) con un solo comando:
#
#   curl -fsSL https://raw.githubusercontent.com/IvettePerezP/whatsapp-crm-ia/master/desplegar.sh | bash
#   (o, si ya clonaste el repo:  ./desplegar.sh)
#
# - Instala Docker si falta.
# - Clona o actualiza el proyecto desde GitHub.
# - Crea el .env desde .env.example la primera vez (con claves aleatorias) y se detiene
#   para que lo llenes.
# - Construye y levanta todo (Postgres, n8n, panel, pedidos, publicador, WhatsApp personal, Caddy).
set -euo pipefail

REPO="${REPO:-https://github.com/IvettePerezP/whatsapp-crm-ia.git}"
DIR="${DIR:-$HOME/whatsapp-crm-ia}"

if ! command -v docker >/dev/null 2>&1; then
  echo "==> Instalando Docker..."
  curl -fsSL https://get.docker.com | sh
fi

if [ -f "./docker-compose.yml" ] && [ -d "./pedidos" ]; then
  DIR="$(pwd)"
elif [ -d "$DIR/.git" ]; then
  :
else
  echo "==> Clonando el proyecto en $DIR"
  git clone "$REPO" "$DIR"
fi
cd "$DIR"

echo "==> Actualizando desde GitHub"
git pull --ff-only

if [ ! -f .env ]; then
  cp .env.example .env
  sed -i "s/^INTERNAL_TOKEN=.*/INTERNAL_TOKEN=$(openssl rand -hex 32)/" .env
  sed -i "s/^PANEL_PASSWORD=.*/PANEL_PASSWORD=$(openssl rand -base64 18 | tr -d '/+=')/" .env
  sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 16)/" .env
  echo
  echo "==> Se creó .env con claves aleatorias. Ahora llena tus datos reales (Meta, Gemini,"
  echo "    Facebook, dominios) con:  nano $DIR/.env"
  echo "    y vuelve a correr este script."
  exit 0
fi

if grep -qE '^(N8N_DOMAIN|WEBAPP_DOMAIN|PEDIDOS_DOMAIN)=.*tunegocio' .env; then
  echo "!! Tus dominios en .env siguen siendo los de ejemplo (tunegocio.duckdns.org). Cámbialos primero."
  exit 1
fi

echo "==> Construyendo y levantando contenedores"
docker compose up -d --build --remove-orphans
docker compose ps

set -a; . ./.env; set +a
echo
echo "Listo:"
echo "  Panel:            https://$WEBAPP_DOMAIN"
echo "  App de Pedidos:   https://$PEDIDOS_DOMAIN   (instálala en tu Android y activa notificaciones)"
echo "  n8n:              https://$N8N_DOMAIN"
echo "  Webhook de Meta:  https://$PEDIDOS_DOMAIN/webhook/meta"
