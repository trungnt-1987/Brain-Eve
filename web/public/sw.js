// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
/* Eve One service worker: shows Web Push notifications (EVE-039).
 * Payloads arrive encrypted (RFC 8291) and are decrypted by the browser. Only same-origin
 * paths are opened on click, so a payload cannot send the owner to another site. */
self.addEventListener('push', (event) => {
  let data = { title: 'Eve One', body: '', url: '/', tag: undefined };
  try {
    data = { ...data, ...event.data.json() };
  } catch {
    // keep the default text
  }
  event.waitUntil(
    self.registration.showNotification(String(data.title).slice(0, 200), {
      body: String(data.body || '').slice(0, 1000),
      tag: data.tag,
      icon: '/android-chrome-192x192.png',
      data: { url: data.url },
    }),
  );
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const raw = (event.notification.data && event.notification.data.url) || '/';
  const target = new URL(raw, self.location.origin);
  const url = target.origin === self.location.origin ? target.href : self.location.origin + '/';
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clients) => {
      for (const client of clients) {
        if (client.url.startsWith(self.location.origin) && 'focus' in client) {
          client.postMessage({ type: 'eve-open', url });
          return client.focus();
        }
      }
      return self.clients.openWindow(url);
    }),
  );
});
