# CRM WhatsApp con IA — Meta Cloud API

Sistema completo para un negocio que vende por WhatsApp: pide el catálogo al dueño
cada día, atiende clientes automáticamente citando solo datos reales, gestiona pedidos
y método de pago, manda campañas de "mensaje del día" en lotes controlados (sin
arriesgar el número por spam), y trae un panel web para editar precios/disponibilidad
que se refleja al instante en las respuestas automáticas.

**Nuevo:**
- 🔔 **App de Pedidos** (`pedidos/`): una app aparte, instalable en tu Android, que te
  manda una **notificación al instante** cuando un mensaje de WhatsApp trae palabras como
  *carne, precio, pedido, kilo, bistec, cuánto cuesta…* — tanto del **número de negocio**
  como de tu **número personal**.
- 📣 **Publicación automática diaria** de ofertas y promociones en **Facebook** y
  **WhatsApp**, con una **foto distinta cada día** (rotan solas).

## Por qué Meta Cloud API (y no Evolution/Baileys)

Es la API oficial: más estable, sin riesgo de que WhatsApp banee el número por usar
un cliente no oficial. El costo es que **no puede publicar Estados de WhatsApp** y
**no puede mandar texto libre a quien no te haya escrito en las últimas 24h** — por
eso las campañas de difusión usan **plantillas pre-aprobadas por Meta**, no texto libre.

**Excepción: tu número personal.** Meta no ofrece API para números personales, así que
el servicio `whatsapp-personal/` se conecta como *dispositivo vinculado* (como WhatsApp
Web). Para reducir al mínimo el riesgo, **solo lee** los mensajes que te llegan para
avisarte — nunca contesta ni envía nada desde tu número personal. Aun así es un cliente
no oficial: si no quieres ese riesgo, detén ese contenedor
(`docker compose stop whatsapp-personal`) y todo lo demás sigue funcionando.

## Estructura del proyecto

```
whatsapp-crm-meta/
├── README.md
├── schema.sql
├── docker-compose.yml
├── .env.example
├── .gitignore
├── prompts/
│   ├── agente_parser.txt
│   ├── agente_clasificador.txt
│   ├── agente_respondedor.txt
│   ├── agente_revisor.txt
│   └── agente_extractor_pedido.txt
├── workflows/
│   ├── workflow0_webhook_verificacion.json
│   ├── workflow1_cron_diario.json
│   ├── workflow2_ingesta_catalogo.json
│   ├── workflow3_atencion_clientes.json
│   ├── workflow4_gestion_pedidos.json
│   ├── workflow5_metodo_pago.json
│   ├── workflow6_campana_difusion.json
│   └── workflow7_recogida.json
├── webapp/                (panel de inventario + publicación automática)
│   ├── app.py
│   ├── promociones.py     (elige la foto del día y publica en Facebook/WhatsApp)
│   ├── publicador.py      (corre solo cada día a la hora configurada)
│   ├── templates/index.html
│   └── static/uploads/    (fotos subidas desde el panel, persistentes)
├── pedidos/               (App de Pedidos: avisos al celular por palabras clave)
│   ├── app.py             (webhook de Meta, alertas, notificaciones push)
│   ├── detector.py        (palabras clave, sin importar acentos/mayúsculas)
│   ├── notificador.py     (push al celular, ntfy, WhatsApp al dueño)
│   └── templates/index.html
├── whatsapp-personal/     (lee tu WhatsApp personal como dispositivo vinculado)
├── migraciones.sql        (tablas nuevas; se aplican solas al arrancar)
└── desplegar.sh           (instala/actualiza todo en el VPS con un comando)
```

## PASO A PASO DESDE CERO

### 1. Crea tu cuenta de Meta Developers
- Entra a `developers.facebook.com` → crea una App tipo "Business".
- Dentro de la App, agrega el producto "WhatsApp".
- En "API Setup" verás un **número de prueba gratis** y un **token temporal** (dura 24h,
  luego generas uno permanente en "System Users").
- Copia: `Phone Number ID` y el `Token de acceso` — van en tu `.env`.

### 2. Crea las plantillas de mensaje en Meta
Ve a WhatsApp Manager → Plantillas de mensajes → Crear plantilla.
Crea una llamada **`mensaje_diario`**, categoría "Marketing" o "Utilidad", idioma
Español (MX), con este cuerpo (3 variables):
```
¡Feliz {{1}}! 🥩 Carnicería El Campesino les ofrece:

{{2}}

📍 Estamos ubicados en {{3}}
```
Envíala a aprobación (tarda de minutos a 24h). Sin esto, el Workflow 6 no funciona.

### 3. Levanta la infraestructura
```bash
git clone https://github.com/TU_USUARIO/whatsapp-crm-ia.git
cd whatsapp-crm-ia
cp .env.example .env
```
Llena `.env` con tus datos de Meta, Gemini y una contraseña de Postgres.

```bash
docker compose up -d
```
Esto levanta Postgres (con `schema.sql` aplicado automáticamente), n8n en el puerto
5678, y la webapp en el puerto 5000.

### 4. Conecta el webhook de Meta a la App de Pedidos
El webhook de Meta ahora llega a la **App de Pedidos**, que revisa las palabras clave,
te avisa, y **reenvía el mensaje a n8n** para que el bot con IA conteste igual que antes.
- En Meta Developers → WhatsApp → Configuration → Webhook pon:
  `https://TU_PEDIDOS_DOMAIN/webhook/meta` y el mismo `META_VERIFY_TOKEN` del `.env`.
- Suscríbete al campo `messages`.
- (Recomendado) Copia el **App secret** (App → Configuración → Básica) a
  `META_APP_SECRET` en el `.env` para rechazar webhooks falsos.

`workflow0_webhook_verificacion.json` ya no es necesario (la App de Pedidos responde
la verificación de Meta). Los workflows 2 y 3 ahora escuchan en rutas separadas
(`meta-webhook-catalogo` y `meta-webhook-clientes`): antes compartían la misma ruta y
n8n solo permite activar uno de los dos.

### 5. Importa el resto de los workflows
En n8n (`http://localhost:5678`): menú (☰) → Import from File → uno por uno, del 1 al 7.
Si ya los tenías importados, **bórralos y vuelve a importarlos**: se corrigieron los
cuerpos JSON (los mensajes con saltos de línea o comillas rompían el envío a Meta y a
Gemini) y la campaña ahora usa la plantilla y la foto del día que prepara el panel.
Activa cada uno (toggle arriba a la derecha). Configura las credenciales de Postgres
en los nodos que lo pidan (host: `postgres`, mismas del `.env`).

### 6. Usa el panel web
Entra a `http://localhost:5000`:
- Arriba: agrega/edita productos, precio, stock aproximado, y si está disponible o no.
- Abajo, en "Mensaje del día": pon el nombre y dirección del negocio una sola vez,
  dale a "Rellenar automático desde inventario" (jala los productos marcados como
  disponibles), edítalo si quieres, y "Guardar mensaje del día" — eso es lo que el
  Workflow 6 va a mandar en la próxima campaña.

### 7. Da de alta contactos para la campaña (desde el panel)
En el panel web ahora hay una sección **"Contactos de difusión"**: agrega el número y
nombre del cliente dándole clic. Cada contacto tiene dos interruptores:
- **Activo**: si está `Sí`, recibe campañas; `No` lo saca de la lista.
- **Opt-in**: quiere decir que el cliente **aceptó recibir mensajes**. Solo los que
  tengan `opt-in = Sí` reciben la difusión (protección anti-baneo).

Para excluir a alguien por completo:
```sql
INSERT INTO contactos_excluidos (numero_whatsapp, motivo) VALUES ('521XXXXXXXXXX', 'pidió no recibir mensajes');
```

### 8. Corre la campaña (botón "Publicar")
El Workflow 6 ahora corre **solo** (cron cada 10 min) y ya no se dispara a mano:
1. En el panel, edita precios, sube la **foto del corte**, marca si está **en oferta**
   (con su precio de oferta) y anota las **opciones** (ej: "con sal, sin sal, con
   manteca, sin manteca, bistec delgado, bistec grueso").
2. En "Mensaje del día", dale a **"Rellenar automático desde inventario"** (incluye
   las ofertas con 🔥 y su precio rebajado).
3. Cuando estés seguro, dale **"▶ Publicar a clientes"**. El mensaje queda en cola y
   el Workflow 6 lo difunde solo: 20 contactos, espera 40 min, otros 20, etc., sin
   reenviar a quien ya no tiene opt-in ni a los excluidos.
4. Todo se guarda registrado en `campana_envios` y el mensaje se marca como enviado
   cuando termina (no se vuelve a mandar).

### 9. Instala la app en tu Android (PWA)
No es una app nativa de Play Store — es una PWA, que en la práctica se instala y se
ve igual, sin necesidad de cuenta de desarrollador ni proceso de aprobación:
1. Abre `http://tu-dominio-o-ip:5000` en **Chrome** desde tu Android.
2. Toca el menú de 3 puntos (arriba a la derecha) → **"Instalar app"** o
   **"Agregar a pantalla de inicio"**.
3. Confirma. Ya te queda el ícono azul "MiNegocio" en tu pantalla de inicio, abre en
   pantalla completa sin barra de navegador.

Nota: para que funcione bien desde el celular (fuera de tu wifi local), la webapp
necesita estar en un servidor accesible por internet (Render, un VPS, etc.), no en
`localhost`.

### 10. Conecta tu Página de Facebook
1. En `developers.facebook.com`, dentro de tu misma App, agrega el producto
   "Facebook Login" o usa el token de página desde Meta Business Suite → Configuración
   → Páginas conectadas → Generar token de acceso de página (permanente, no de 24h).
2. Copia el **ID de tu página** y el **token** a tu `.env`:
   `FACEBOOK_PAGE_ID` y `FACEBOOK_PAGE_ACCESS_TOKEN`.
3. Cuando das **"▶ Publicar a clientes"** en el panel, el mensaje se publica en tu
   Página de Facebook (con foto) y queda listo para la campaña de WhatsApp del
   Workflow 6. "Solo guardar" ya **no** publica nada.
4. Además, la **publicación automática diaria** (paso 15) publica sola cada día.

### 11. Despliega n8n (y todo el stack) en un VPS con HTTPS real

n8n necesita estar prendido 24/7 con una URL pública en HTTPS — Meta rechaza webhooks
en `http://` o `localhost`. Este paso lo resuelve con un VPS barato + certificados
automáticos gratis (Caddy + Let's Encrypt).

**a) Renta un VPS**
- Hetzner Cloud (`hetzner.com`) o DigitalOcean (`digitalocean.com`), el plan más
  barato (~$5-6 USD/mes) alcanza de sobra. Elige Ubuntu 24.04 como sistema operativo.
- Al crearlo, te dan una **IP pública** — cópiala.

**b) Consigue un dominio gratis apuntando a tu VPS**
- Entra a `duckdns.org`, inicia sesión con GitHub/Google.
- Crea tres subdominios, ej. `n8n-minegocio`, `panel-minegocio` y `pedidos-minegocio`.
- En cada uno, pon la IP de tu VPS y dale "update ip". Ya tienes:
  `n8n-minegocio.duckdns.org`, `panel-minegocio.duckdns.org` y
  `pedidos-minegocio.duckdns.org` (van en `N8N_DOMAIN`, `WEBAPP_DOMAIN` y `PEDIDOS_DOMAIN`).

> **Atajo:** en el VPS puedes hacer todo lo de abajo (d, e, f) con un solo comando:
> `curl -fsSL https://raw.githubusercontent.com/IvettePerezP/whatsapp-crm-ia/master/desplegar.sh | bash`
> La primera vez crea el `.env` con contraseñas aleatorias y te pide llenarlo; córrelo
> otra vez y levanta todo.

**c) Conéctate a tu VPS**
```bash
ssh root@TU_IP_PUBLICA
```
(te pide la contraseña que configuraste al crear el VPS)

**d) Instala Docker en el VPS**
```bash
curl -fsSL https://get.docker.com | sh
```

**e) Trae tu proyecto desde GitHub**
```bash
git clone https://github.com/TU_USUARIO/whatsapp-crm-ia.git
cd whatsapp-crm-ia
cp .env.example .env
nano .env
```
Llena todos los valores reales, y en `N8N_DOMAIN` y `WEBAPP_DOMAIN` pon los dos
subdominios de DuckDNS que creaste. Guarda con `Ctrl+O`, Enter, y sal con `Ctrl+X`.

**f) Levanta todo**
```bash
docker compose up -d
```
Caddy va a pedir automáticamente los certificados HTTPS a Let's Encrypt para tus dos
dominios — tarda uno o dos minutos la primera vez.

**g) Verifica**
- `https://panel-minegocio.duckdns.org` → debe abrir tu panel de inventario.
- `https://n8n-minegocio.duckdns.org` → debe abrir n8n.

**h) Configura el webhook de Meta con la URL real**
En Meta Developers → WhatsApp → Configuration → Webhook, usa:
```
https://n8n-minegocio.duckdns.org/webhook/meta-webhook
```
con tu mismo `META_VERIFY_TOKEN`. Ahora sí queda funcionando 24/7, sin depender de
que tu compu esté prendida.

**i) Actualiza tu app instalada en el Android**
Si ya habías instalado la PWA apuntando a otra URL (Render), desinstálala y vuelve a
instalarla ahora desde `https://panel-minegocio.duckdns.org` para que apunte al VPS.

### 12. Cómo actualizar el proyecto después (rutina normal)
Cada vez que edites algo en VSCode y quieras que se refleje en el VPS:
```bash
git add .
git commit -m "describe tu cambio aquí"
git push
```
Y en el VPS (por SSH):
```bash
cd whatsapp-crm-ia
./desplegar.sh
```
(hace `git pull` + `docker compose up -d --build`; las tablas nuevas se crean solas).

### 13. App de Pedidos (avisos al celular)
1. En tu Android abre `https://TU_PEDIDOS_DOMAIN` en **Chrome** (usuario y contraseña:
   `PANEL_USUARIO` / `PANEL_PASSWORD` del `.env`).
2. ⋮ → **Instalar app**. Te queda un ícono rojo con una campana: "Pedidos".
3. Ábrela → **Ajustes** → **Activar notificaciones** → Permitir → **Enviar prueba**.
4. Listo: cuando un cliente escriba algo como *"¿a cómo el kilo de bistec?"* o
   *"quiero hacer un pedido"*, te llega la notificación. Al tocarla se abre el aviso con
   las palabras resaltadas y un botón **💬 Responder** que abre el chat en WhatsApp.
5. Marca cada aviso como **En proceso**, **Atendido** o **No es pedido**.
6. En **Ajustes → Palabras** puedes agregar o quitar palabras (separadas por comas) y
   probar un mensaje para ver si avisaría. Cantidades como "2 kg" o "medio kilo"
   siempre avisan.
7. Para no llenarte de avisos, si el mismo cliente manda varios mensajes seguidos solo
   te llega 1 notificación cada `NOTIF_ESPERA_MIN` minutos (todos quedan en la lista).
8. Opcional: `NTFY_TOPIC` (app gratis *ntfy*) o `NOTIFICAR_WHATSAPP_DUENO=true` para
   recibir el aviso también por esos canales.

La pestaña **Pedidos** muestra los pedidos completos que registró el bot (Workflow 4).

### 14. Conecta tu WhatsApp personal (opcional)
1. Abre la App de Pedidos → **Ajustes** → sección **WhatsApp personal**: aparece un QR.
2. En tu celular: WhatsApp → ⋮ → **Dispositivos vinculados** → **Vincular dispositivo**
   → escanea el QR.
3. Desde ese momento, los mensajes de tu número personal con palabras clave también te
   avisan (con etiqueta **Personal**). Los grupos se ignoran (`INCLUIR_GRUPOS=false`).
4. Si cierras la sesión desde el celular, te llega un aviso y aparece un QR nuevo.

> Funciona igual si tu "número personal" es el mismo que usas para el negocio en la app
> WhatsApp Business del celular.

### 15. Publicación automática diaria (Facebook + WhatsApp)
En el panel, sección **🤖 Publicación automática diaria**:
1. Activa **Publicar automáticamente**, elige la **hora** y los canales (Facebook /
   WhatsApp) y da **Guardar**.
2. En **📸 Fotos para promociones** sube varias fotos (cortes, vitrina, ofertas). Cada
   día se usa **la foto que lleva más tiempo sin publicarse**, así siempre cambia. Puedes
   **pausar** o borrar fotos. Si no subes ninguna, se usan las fotos de los productos.
3. A la hora indicada el contenedor `publicador`:
   - arma el texto con los productos disponibles (las ofertas 🔥 primero),
   - publica **foto + texto** en tu Página de Facebook,
   - deja la difusión de WhatsApp en cola; el Workflow 6 la manda en lotes de 20 cada
     40 min a los contactos con opt-in,
   - te manda una notificación a la App de Pedidos con el resultado.
4. **▶ Publicar ahora** lo hace en el momento (útil para probar). Abajo ves el historial.

**Para que la foto también llegue por WhatsApp:** crea en Meta una plantilla de
Marketing con **encabezado de tipo Imagen** y el mismo cuerpo de 3 variables (ej.
`promo_diaria`), espera la aprobación y en el `.env` pon
`META_PLANTILLA_PROMO=promo_diaria` y `META_PLANTILLA_CON_IMAGEN=true`. Sin eso se manda
la plantilla de solo texto `mensaje_diario`.

> Meta **no permite publicar Estados de WhatsApp por API**; por eso la "publicación" en
> WhatsApp es la difusión a tus contactos con opt-in.

## Flujo completo del negocio
1. Workflow 1 (8am) → pide catálogo al dueño.
2. Dueño responde → Workflow 2 lo valida y guarda en la base.
3. Dueño entra al panel web → sube **fotos de los cortes**, ajusta precios, marca
   **ofertas** y las **opciones** de cada corte (sal, manteca, delgado/grueso...).
4. Dueño agrega **contactos** (con opt-in) y da clic en **"Publicar a clientes"** →
   Workflow 6 difunde el mensaje en lotes de 20/40 min a quienes aceptaron recibirlo.
5. Cliente responde si quiere carne o no → Workflow 3 clasifica la intención.
6. Si pregunta por un producto → responde citando solo el catálogo (con Revisor).
7. Si quiere **hacer un pedido** → Workflow 4 registra el pedido (cortes, cantidades,
   preferencias como "con sal"/"bistec delgado", hora y nombre de recogida), notifica
   al dueño con el detalle completo y pregunta método de pago.
8. Workflow 5 cierra el pago: transferencia (manda número de cuenta) o efectivo
   (confirma el total) — y pregunta a qué hora y a nombre de quién pasa a recoger.
9. Si el cliente responde datos de recogida → Workflow 7 los guarda y avisa al dueño:
   "🕓 Hora: 5 pm, 👤 A nombre de: Juan".
10. El dueño recibe **notificaciones tipo canal** de cada pedido: qué cortes, con qué
    preparación, método de pago, total, cliente, hora y nombre de recogida.
11. Cualquier mensaje (negocio o personal) con palabras de pedido → **notificación
    inmediata** en la App de Pedidos.
12. Cada día, a la hora elegida → ofertas con **foto nueva** en Facebook y WhatsApp.
