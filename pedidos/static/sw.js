// Service worker de la app de Pedidos: recibe las notificaciones push.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

self.addEventListener('push', (event) => {
  let d = {};
  try { d = event.data ? event.data.json() : {}; } catch (e) { d = { cuerpo: event.data && event.data.text() }; }
  event.waitUntil((async () => {
    await self.registration.showNotification(d.titulo || '🥩 Nuevo aviso de pedido', {
      body: d.cuerpo || '',
      icon: '/static/icon-192.png',
      badge: '/static/icon-192.png',
      tag: d.tag || undefined,
      renotify: !!d.tag,
      vibrate: [200, 100, 200, 100, 300],
      requireInteraction: true,
      data: { url: d.url || '/' },
    });
    const ventanas = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    ventanas.forEach((c) => c.postMessage({ tipo: 'nuevo-aviso' }));
  })());
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = new URL(event.notification.data.url || '/', self.location.origin).href;
  event.waitUntil((async () => {
    const ventanas = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const c of ventanas) {
      if (new URL(c.url).origin === self.location.origin) { await c.focus(); return c.navigate(url); }
    }
    return self.clients.openWindow(url);
  })());
});
