// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
/* Eve One service worker.
 *
 * 1. Web Push notifications (EVE-039). Payloads arrive encrypted (RFC 8291) and are decrypted
 *    by the browser. Only same-origin paths are opened on click, so a payload cannot send the
 *    owner to another site.
 *
 * 2. The app frame (round 12 P2). Eve keeps only the frame on the device: index.html and the
 *    built files under /assets/ (code, styles, fonts). Pages always ask the server first; the
 *    kept frame is used only when the server does not answer, so Eve opens with a "Mất kết
 *    nối" band instead of the browser's error page. /api, /ws and /webhooks are never touched:
 *    nothing the owner wrote or received (chats, notes, tasks, notifications) is stored here.
 *
 * To switch the frame off on every device, ship a sw.js whose activate step deletes the
 * "eve-" caches and calls self.registration.unregister() (docs/ops/van-hanh.md). */

const SHELL = 'eve-shell-v1';
const SHELL_PAGE = '/index.html';
/** How long a page may take before the kept frame is shown instead. */
const WAIT_MS = 5000;
/** Never answered from the cache, not even as a page: the API, live updates, webhooks. */
const NEVER = /^\/(api|ws|webhooks|healthz)(\/|$)/;

self.addEventListener('install', (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys()) {
        if (key.startsWith('eve-') && key !== SHELL) await caches.delete(key);
      }
      await self.clients.claim();
      try {
        const page = await fetch(SHELL_PAGE, { cache: 'no-store', credentials: 'same-origin' });
        await keepShell(page);
      } catch {
        // offline now: the next page that loads fills the cache
      }
    })(),
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || NEVER.test(url.pathname)) return;
  if (request.mode === 'navigate') {
    event.respondWith(openPage(event));
  } else if (url.pathname.startsWith('/assets/')) {
    event.respondWith(builtFile(event));
  }
});

/** A plain HTML page from this server, safe to show again later. */
function isFrame(response) {
  return (
    response.ok &&
    response.status === 200 &&
    response.type === 'basic' &&
    !response.redirected &&
    (response.headers.get('content-type') || '').startsWith('text/html')
  );
}

/** Ask the server first; the kept frame only when it fails or takes longer than WAIT_MS. */
async function openPage(event) {
  const network = fetch(event.request);
  network.catch(() => undefined); // a late failure is handled below, not reported as unhandled
  const late = new Promise((resolve) => setTimeout(() => resolve(null), WAIT_MS));
  try {
    const response = await Promise.race([network, late]);
    if (response) {
      if (isFrame(response)) event.waitUntil(keepShell(response.clone()).catch(() => undefined));
      return response;
    }
  } catch {
    // no answer: fall back to the kept frame below
  }
  const kept = await caches.match(SHELL_PAGE, { cacheName: SHELL });
  if (kept) return kept;
  return network; // nothing kept yet: the browser shows its own error
}

/** Built files have content hashes in their names, so a kept copy is always right. */
async function builtFile(event) {
  const cache = await caches.open(SHELL);
  const kept = await cache.match(event.request);
  if (kept) return kept;
  const response = await fetch(event.request);
  if (response.ok && response.type === 'basic') {
    event.waitUntil(cache.put(event.request, response.clone()).catch(() => undefined));
  }
  return response;
}

/** The files a page loads at once, read from its HTML. */
function framePaths(html) {
  const found = new Set();
  for (const match of html.matchAll(/(?:src|href)="(\/assets\/[^"?#]+)"/g)) found.add(match[1]);
  return [...found];
}

/** Keep this page as the frame with the files it needs; drop files of older builds. */
async function keepShell(response) {
  if (!isFrame(response)) return;
  const html = await response.clone().text();
  const cache = await caches.open(SHELL);
  const before = await cache.match(SHELL_PAGE);
  if (before && (await before.text()) === html) return;
  const paths = framePaths(html);
  await cache.addAll(paths);
  await cache.put(SHELL_PAGE, response);
  const keep = new Set(paths.map((path) => new URL(path, self.location.origin).href));
  for (const request of await cache.keys()) {
    const url = new URL(request.url);
    if (url.pathname.startsWith('/assets/') && !keep.has(url.href)) await cache.delete(request);
  }
}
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
