# CheckList de Despliegue — CRM WhatsApp con IA

Guía paso a paso para poner el proyecto en producción en un VPS
(Hetzner / DigitalOcean) usando Docker Compose, Caddy y DuckDNS.

---

## 0. Prerrequisitos

- [ ] VPS con Ubuntu 22.04/24.04 (2 vCPU / 4 GB RAM recomendado)
- [ ] SSH configurado (clave, no contraseña)
- [ ] Dominios DuckDNS creados:
  - `n8n.TUDOMINIO.duckdns.org`
  - `panel.TUDOMINIO.duckdns.org`
  - `pedidos.TUDOMINIO.duckdns.org` (App de Pedidos + webhook de Meta)
- [ ] Cuenta de Meta para Developers (app WhatsApp Cloud API)
  - Token de acceso permanente
  - ID del número de teléfono
  - Token de verificación del webhook
- [ ] API Key de Gemini (Google AI Studio)
- [ ] Página de Facebook + token de página (para publicación del mensaje del día)
- [ ] Plantilla `mensaje_diario` aprobada en Meta (ver sección 8)

---

## 1. Preparar el servidor

```bash
sudo apt update && sudo apt upgrade -y
```

Instalar Docker y Docker Compose:

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
# Cerrar y volver a entrar (o: newgrp docker)
```

Verificar:

```bash
docker --version
docker compose version
```

---

## 2. Subir el proyecto

```bash
git clone https://github.com/TU_USUARIO/whatsapp-crm-ia.git
cd whatsapp-crm-ia
```

Editar el `.env` con los datos reales (nunca se sube a GitHub):

```bash
nano .env
```

---

## 3. Configurar DuckDNS + abrir puertos

En el panel de DuckDNS apunta ambos subdominios a la IP pública del VPS.

En el firewall del proveedor y del VPS, abrir:

```
80  (HTTP, para Let's Encrypt)
443 (HTTPS)
```

---

## 4. Levantar los contenedores

Desde la raíz del proyecto:

```bash
docker compose up -d --build
```

Verificar que todo arrancó:

```bash
docker compose ps
docker compose logs -f
```

Esperar a que Caddy emita los certificados HTTPS (primera vez toma unos segundos).
Comprobar en el navegador:

- https://panel.TUDOMINIO.duckdns.org
- https://n8n.TUDOMINIO.duckdns.org

---

## 5. Configurar n8n (una sola vez)

1. Abrir https://n8n.TUDOMINIO.duckdns.org
2. Crear el usuario administrador inicial
3. Importar los workflows de la carpeta `workflows/` **en este orden** (n8n → Import
   from File): 01, 02, 03, 04, 05, 06, 07 (el 00 ya no hace falta). El 03 enlaza a los sub-flujos 04, 05 y
   07 por nombre, así que deben importarse **todos** antes de activar el 03.
4. Los prompts ya se leen automáticamente desde la carpeta `prompts/` montada como
   volumen (`/prompts`) — no requiere configuración extra.
5. Asignar las credenciales:
   - Meta (WhatsApp Cloud API): Token de acceso + ID de teléfono
   - Gemini: API Key
   - PostgreSQL: datos del `.env`
6. Activar los workflows (toggle "Active"). El 06 queda activado como cron.

---

## 6. Configurar el webhook de Meta

En Meta for Developers → WhatsApp → Configuration:

- Callback URL: `https://pedidos.TUDOMINIO.duckdns.org/webhook/meta` (la App de Pedidos avisa y reenvía a n8n)
- Verify Token: el valor de `META_VERIFY_TOKEN` del `.env`
- Suscribir el mensaje `messages`

Con `curl` local del VPS probar el webhook antes de apuntar Meta:

```bash
curl "https://pedidos.TUDOMINIO.duckdns.org/webhook/meta?hub.mode=subscribe&hub.verify_token=TU_META_VERIFY_TOKEN&hub.challenge=ok"
# debe responder: ok
```

---

## 7. Configurar la webapp (panel)

- Abrir https://panel.TUDOMINIO.duckdns.org
- Instalarla como PWA en Android (menú → "Añadir a pantalla de inicio")
- Registrar el negocio en **Configuración** (nombre y dirección)
- Cargar el catálogo: subir **foto del corte**, precio, precío de oferta + "en oferta",
  stock, disponibilidad y las **opciones** del corte (con sal/sin sal, con manteca,
  sin manteca, bistec delgado/grueso, etc.)
- Dar de alta **contactos de difusión** (número, nombre, activo, opt-in) — solo los
  con opt-in reciben campañas
- Configurar `FACEBOOK_PAGE_ID` y `FACEBOOK_PAGE_ACCESS_TOKEN` si se quiere
  publicación automática del mensaje del día

---

## 8. Crear la plantilla de campaña en Meta (obligatorio)

Para que la difusión (Workflow 6) + el botón **"Publicar a clientes"** funcionen,
crea en Meta for Developers → WhatsApp → Message Templates una plantilla tipo
**Marketing** llamada `mensaje_diario`, idioma `es_MX`, con cuerpo de 3 variables:

```
¡Feliz {{1}}! 🥩 [Nombre del negocio] les ofrece:

{{2}}

📍 Estamos ubicados en {{3}}
```

- `{1}` = día de la semana, `{2}` = ofertas del día, `{3}` = dirección.
- Espera la **aprobación** (minutos a 24h) antes de usar el botón Publicar.
- Sin plantilla aprobada, Meta rechaza el envío (no banea, pero no envía).

---

## 9. Pruebas finales

- [ ] Enviar un mensaje de prueba a tu número de WhatsApp y ver que responde el bot
- [ ] Pedir un producto del catálogo: verificar que se registran cortes, cantidades y
      preferencias (con sal, bistec delgado, etc.)
- [ ] Contestar "transferencia" y confirmar que llega el número de cuenta; contestar
      "efectivo" y confirmar el total
- [ ] Dar hora y nombre de recogida y verificar que el dueño recibe el aviso
      ("🕓 Hora", "👤 A nombre de")
- [ ] Subir una **foto** de un corte y confirmar que persiste al recargar
- [ ] Marcar un producto **en oferta** y confirmar que aparece en el mensaje con 🔥
- [ ] Editar precio/disponibilidad desde el panel y confirmar que se refleja al instante
- [ ] Guardar un "mensaje del día" y verificar el post en Facebook
- [ ] Con plantilla aprobada, dar **"Publicar a clientes"** y verificar la difusión en
      lotes de 20 / 40 min solo a contactos con opt-in
- [ ] Comprobar HTTPS en los tres subdominios (candado válido)
- [ ] Instalar la App de Pedidos en el Android, activar notificaciones y "Enviar prueba"
- [ ] Escribir "¿cuánto el kilo de bistec?" al número del negocio → llega la notificación
- [ ] (Opcional) Vincular el WhatsApp personal con el QR de Ajustes y probar igual
- [ ] Subir fotos de promoción, "▶ Publicar ahora" y ver el post con foto en Facebook
- [ ] Al día siguiente, revisar el historial de la publicación automática

---

## 10. Mantenimiento

```bash
# Ver logs
docker compose logs -f

# Actualizar imágenes
docker compose pull
docker compose up -d

# Reiniciar todo
docker compose restart
```
