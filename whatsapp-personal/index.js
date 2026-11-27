// Conector del WhatsApp PERSONAL (o WhatsApp Business App del celular).
//
// Se vincula como "dispositivo vinculado" (igual que WhatsApp Web) y SOLO LEE los
// mensajes que te llegan: nunca contesta ni envía nada desde tu número. Cada
// mensaje de texto se manda a la app de Pedidos, que decide si es un pedido
// (palabras clave) y te notifica.
//
// El código QR para vincular aparece en la app de Pedidos → Ajustes.

const fs = require('fs');
const path = require('path');
const pino = require('pino');
const QRCode = require('qrcode');
const {
  default: makeWASocket,
  useMultiFileAuthState,
  fetchLatestBaileysVersion,
  DisconnectReason,
  Browsers,
  isJidGroup,
  isJidBroadcast,
  isJidNewsletter,
  isJidUser,
  jidNormalizedUser,
} = require('@whiskeysockets/baileys');

const PEDIDOS_URL = (process.env.PEDIDOS_URL || 'http://pedidos:5000').replace(/\/$/, '');
const INTERNAL_TOKEN = process.env.INTERNAL_TOKEN || '';
const AUTH_DIR = process.env.AUTH_DIR || path.join(__dirname, 'sesion');
const INCLUIR_GRUPOS = (process.env.INCLUIR_GRUPOS || 'false').toLowerCase() === 'true';

const logger = pino({ level: process.env.LOG_LEVEL || 'warn' });

async function avisar(ruta, datos) {
  for (let intento = 0; intento < 3; intento++) {
    try {
      const r = await fetch(PEDIDOS_URL + ruta, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Token': INTERNAL_TOKEN },
        body: JSON.stringify(datos),
      });
      if (r.ok) return await r.json();
      console.error(`[pedidos] ${ruta} respondió ${r.status}`);
      return null;
    } catch (e) {
      console.error(`[pedidos] no responde (${e.message}), reintento...`);
      await new Promise((ok) => setTimeout(ok, 3000));
    }
  }
  return null;
}

const estado = (estado, extra = {}) => avisar('/interno/whatsapp-personal/estado', { estado, ...extra });

function textoDe(m) {
  const msg = m.message || {};
  const interno = msg.ephemeralMessage?.message || msg.viewOnceMessage?.message || msg.viewOnceMessageV2?.message || msg;
  return (
    interno.conversation ||
    interno.extendedTextMessage?.text ||
    interno.imageMessage?.caption ||
    interno.videoMessage?.caption ||
    interno.documentMessage?.caption ||
    interno.buttonsResponseMessage?.selectedDisplayText ||
    interno.listResponseMessage?.title ||
    ''
  );
}

// Número real del remitente (WhatsApp a veces solo da un ID interno "@lid")
function numeroDe(m) {
  const k = m.key;
  const candidatos = [k.participantPn, k.senderPn, k.participant, k.remoteJid];
  for (const jid of candidatos) {
    if (jid && isJidUser(jid)) return jidNormalizedUser(jid).split('@')[0];
  }
  return null;
}

let reintentos = 0;

async function iniciar() {
  fs.mkdirSync(AUTH_DIR, { recursive: true });
  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
  const { version } = await fetchLatestBaileysVersion().catch(() => ({ version: undefined }));

  const sock = makeWASocket({
    version,
    auth: state,
    logger,
    browser: Browsers.ubuntu('Pedidos'),
    markOnlineOnConnect: false, // no te pone "en línea" ni quita las notificaciones del celular
    syncFullHistory: false,
    generateHighQualityLinkPreview: false,
  });

  sock.ev.on('creds.update', saveCreds);

  sock.ev.on('connection.update', async ({ connection, lastDisconnect, qr }) => {
    if (qr) {
      console.log('[whatsapp] Escanea el QR desde la app de Pedidos → Ajustes');
      await estado('esperando_qr', { qr: await QRCode.toDataURL(qr, { margin: 1, width: 300 }) });
    }
    if (connection === 'open') {
      reintentos = 0;
      const numero = sock.user?.id ? jidNormalizedUser(sock.user.id).split('@')[0] : null;
      console.log(`[whatsapp] Conectado como ${numero}`);
      await estado('conectado', { numero });
    }
    if (connection === 'close') {
      const codigo = lastDisconnect?.error?.output?.statusCode;
      if (codigo === DisconnectReason.loggedOut) {
        console.log('[whatsapp] Sesión cerrada desde el celular. Se pedirá un QR nuevo.');
        fs.rmSync(AUTH_DIR, { recursive: true, force: true });
        await estado('desconectado', { detalle: 'Se cerró la sesión desde el celular. Escanea el QR nuevo.' });
      } else {
        await estado('reconectando', { detalle: `Código ${codigo ?? 'desconocido'}` });
      }
      reintentos++;
      const espera = Math.min(60000, 2000 * reintentos);
      setTimeout(() => iniciar().catch(fatal), espera);
    }
  });

  sock.ev.on('messages.upsert', async ({ messages, type }) => {
    if (type !== 'notify') return; // solo mensajes nuevos, no el historial
    for (const m of messages) {
      const jid = m.key?.remoteJid;
      if (!jid || m.key.fromMe) continue;
      if (isJidBroadcast(jid) || isJidNewsletter(jid)) continue; // estados y canales
      if (isJidGroup(jid) && !INCLUIR_GRUPOS) continue;
      const texto = textoDe(m).trim();
      if (!texto) continue;
      await avisar('/interno/mensaje', {
        origen: 'personal',
        message_id: m.key.id,
        numero: numeroDe(m),
        nombre: m.pushName || null,
        texto,
      });
    }
  });
}

function fatal(e) {
  console.error('[whatsapp] Error:', e);
  setTimeout(() => iniciar().catch(fatal), 10000);
}

if (!INTERNAL_TOKEN) console.warn('[whatsapp] Falta INTERNAL_TOKEN: la app de Pedidos rechazará los mensajes.');
estado('iniciando').finally(() => iniciar().catch(fatal));
