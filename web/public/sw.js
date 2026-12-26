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
 * To switch the frame off on every device, ship the pass-through sw.js of docs/ops/van-hanh.md
 * section 5.5: it keeps the notification handlers, deletes the "eve-" caches and has no fetch
 * handler, so push subscriptions stay as they are.
 *
 * Only the worker's own request for /index.html becomes the frame, never the page that was
 * opened: that page may carry a token in its address, or be an error or block page. */

const SHELL = 'eve-shell-v1';
const SHELL_PAGE = '/index.html';
/** How long a page may take before the kept frame is shown instead. */
const WAIT_MS = 5000;
/** Never answered from the cache, not even as a page: the API, live updates, webhooks. */
const NEVER = /^\/(api|ws|webhooks|healthz)(\/|$)/;
/** A built file: one flat name under /assets/, the way Vite writes them. */
const BUILT = /^\/assets\/[\w-][\w.-]*$/;
/** Eve's own index.html carries its build id (vite.config.ts, buildStamp). */
const BUILD_META = /<meta name="eve-build" content="[0-9a-f]{8,64}">/;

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
      await refreshShell().catch(() => undefined); // offline now: the next page load fills it
    })(),
  );
});

/** The path the way nginx and the Eve server read it: percent codes decoded, "." and ".."
 * applied, repeated slashes merged, any case. null when it does not decode. */
function serverPath(pathname) {
  let decoded;
  try {
    decoded = decodeURIComponent(pathname);
  } catch {
    return null;
  }
  const parts = [];
  for (const part of decoded.split('/')) {
    if (part === '' || part === '.') continue;
    if (part === '..') parts.pop();
    else parts.push(part);
  }
  const tail = decoded.endsWith('/') && parts.length > 0 ? '/' : '';
  return `/${parts.join('/')}${tail}`.toLowerCase();
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  const path = serverPath(url.pathname);
  if (path === null || NEVER.test(path)) return;
  if (request.mode === 'navigate') {
    // A file such as /robots.txt or /licenses/*.txt is not a screen of the app.
    if (/\.[^/]*$/.test(path)) return;
    event.respondWith(openPage(event));
  } else if (BUILT.test(url.pathname)) {
    event.respondWith(builtFile(event));
  }
});

/** nginx or Cloudflare saying the server behind them is down (502, 503, 504, 520-530): their
 * pages are HTML, Eve's own errors are JSON. */
function isGatewayDown(response) {
  return response.status >= 500 && !(response.headers.get('content-type') || '').includes('json');
}

/** A plain HTML page from this server. */
function isFrame(response) {
  return (
    response.ok &&
    response.status === 200 &&
    response.type === 'basic' &&
    !response.redirected &&
    (response.headers.get('content-type') || '').startsWith('text/html')
  );
}

/** Ask the server first; the kept frame only when it fails, says it is down, or takes longer
 * than WAIT_MS. Whenever the server answers, even late, the frame is refreshed. */
async function openPage(event) {
  const network = fetch(event.request);
  event.waitUntil(network.then(() => refreshShell()).catch(() => undefined));
  const late = new Promise((resolve) => setTimeout(() => resolve(null), WAIT_MS));
  let response = null;
  try {
    response = await Promise.race([network, late]);
  } catch {
    // no answer: fall back to the kept frame below
  }
  if (response && !isGatewayDown(response)) return response;
  const kept = await caches.match(SHELL_PAGE, { cacheName: SHELL });
  if (kept) return kept;
  return response || network; // nothing kept yet: the browser shows what the server or it has
}

/** Built files have content hashes in their names, so a kept copy is always right. */
async function builtFile(event) {
  const cache = await caches.open(SHELL);
  const kept = await cache.match(event.request);
  if (kept) return kept;
  const response = await fetch(event.request);
  const type = response.headers.get('content-type') || '';
  if (response.ok && response.type === 'basic' && !response.redirected && !type.startsWith('text/html')) {
    event.waitUntil(cache.put(event.request, response.clone()).catch(() => undefined));
  }
  return response;
}

/** The built files a page loads at once, read from its HTML. */
function framePaths(html) {
  const found = new Set();
  for (const match of html.matchAll(/(?:src|href)="(\/assets\/[^"]*)"/g)) {
    if (BUILT.test(match[1])) found.add(match[1]);
  }
  return [...found];
}

/** Ask the server for index.html and keep it as the frame ("no-cache": an unchanged page is a short 304). */
async function refreshShell() {
  await keepShell(await fetch(SHELL_PAGE, { cache: 'no-cache', credentials: 'same-origin' }));
}

/** Keep Eve's index.html as the frame with the files it needs; drop everything else. */
async function keepShell(response) {
  if (!isFrame(response)) return;
  const html = await response.text();
  // Not Eve's own page (a proxy's error or block page), or no files to start with.
  if (!BUILD_META.test(html)) return;
  const paths = framePaths(html);
  if (paths.length === 0) return;
  const cache = await caches.open(SHELL);
  const before = await cache.match(SHELL_PAGE);
  if (before && (await before.text()) === html) return;
  await cache.addAll(paths);
  // A new response, so the kept copy carries no address of its own.
  await cache.put(SHELL_PAGE, new Response(html, { status: 200, headers: response.headers }));
  const keep = new Set([SHELL_PAGE, ...paths]);
  for (const request of await cache.keys()) {
    if (!keep.has(new URL(request.url).pathname)) await cache.delete(request);
  }
}

/** Which chat a page shows to the owner (pwa/presence.ts answers); null when it does not answer
 * within 600 ms (an older page). */
function askChat(client) {
  return new Promise((resolve) => {
    let done = false;
    const channel = new MessageChannel();
    const finish = (value) => {
      if (!done) {
        done = true;
        resolve(value);
      }
    };
    channel.port1.onmessage = (event) => finish(String((event.data && event.data.conversation) || ''));
    setTimeout(() => finish(null), 600);
    try {
      client.postMessage({ type: 'eve-which-chat' }, [channel.port2]);
    } catch {
      finish(null);
    }
  });
}

/** A push about one chat (2E table N4): a page of this device in front of the owner that shows
 * that chat already shows the answer, so no notification. Another chat on screen still gets it. */
async function chatOnScreen(conversation) {
  const list = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
  const front = list.filter((c) => c.visibilityState === 'visible' && c.focused);
  if (front.length === 0) return false;
  const shown = await Promise.all(front.map(askChat));
  return shown.some((id) => id === null || id === conversation);
}

self.addEventListener('push', (event) => {
  let data = { title: 'Eve', body: '', url: '/', tag: undefined };
  try {
    data = { ...data, ...event.data.json() };
  } catch {
    // keep the default text
  }
  const nid = /^[0-9a-f]{32}$/.test(String(data.nid || '')) ? String(data.nid) : '';
  event.waitUntil(
    (async () => {
      if (data.conversation && (await chatOnScreen(String(data.conversation)))) return;
      await self.registration.showNotification(String(data.title).slice(0, 200), {
        body: String(data.body || '').slice(0, 1000),
        tag: data.tag,
        icon: '/app-icons/android-chrome-192x192.png',
        data: { url: data.url, nid },
      });
    })(),
  );
});

/** What the owner did with a push (2E table N2): a tap or a swipe teaches Eve which kinds are
 * worth a buzz. Fire and forget: a lost report is one data point less. */
function engage(notification, ev) {
  const nid = notification && notification.data && notification.data.nid;
  if (!nid) return Promise.resolve();
  return fetch('/api/push/engage', {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ nid, ev }),
  }).catch(() => undefined);
}

self.addEventListener('notificationclose', (event) => {
  event.waitUntil(engage(event.notification, 'close'));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const raw = (event.notification.data && event.notification.data.url) || '/';
  const target = new URL(raw, self.location.origin);
  const url = target.origin === self.location.origin ? target.href : self.location.origin + '/';
  event.waitUntil(
    engage(event.notification, 'open').then(() =>
      self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clients) => {
        for (const client of clients) {
          if (client.url.startsWith(self.location.origin) && 'focus' in client) {
            client.postMessage({ type: 'eve-open', url });
            return client.focus();
          }
        }
        return self.clients.openWindow(url);
      }),
    ),
  );
});
