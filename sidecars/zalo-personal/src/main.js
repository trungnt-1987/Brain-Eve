// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Entry point. Eve links itself to the sidecar (src/link.js); environment variables
// (deploy/zalo-personal.env.example) only override that or tune pacing.

import { readFileSync, renameSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';

import { AccountManager } from './accounts.js';
import { EveClient } from './eve-client.js';
import { adoptLegacy } from './legacy.js';
import { SendLimiter } from './limiter.js';
import { readLink } from './link.js';
import { log } from './log.js';
import { buildServer } from './server.js';

const LINK_POLL_MS = 2000;
const LINK_FOLLOW_MS = 5000;

function setting(name, fallback) {
  const value = process.env[name];
  return value === undefined || value === '' ? fallback : value;
}

/** A secret set by hand (older setup script), or '' when Eve's link supplies it. */
function ownSecret() {
  const file = setting('EVE_SIDECAR_SECRET_FILE');
  return file ? readFileSync(file, 'utf8').trim() : setting('EVE_SIDECAR_SECRET', '');
}

/** Until the owner switches Zalo cá nhân on, only the health check answers: the container stays
 * healthy and idle, and Zalo is never contacted. */
function waitForLink(file, port, host) {
  return new Promise((resolve) => {
    const server = createServer((req, res) => {
      const ok = req.method === 'GET' && req.url === '/health';
      res.writeHead(ok ? 200 : 503, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify(ok ? { ok: true, linked: false } : { error: 'not_linked' }));
    });
    server.listen(port, host, () => log('info', 'waiting for Eve to switch Zalo on', { port }));
    const timer = setInterval(() => {
      const link = readLink(file);
      if (!link) return;
      clearInterval(timer);
      server.close(() => resolve(link));
      server.closeAllConnections();
    }, LINK_POLL_MS);
  });
}

/** Eve for Windows lets the system choose the port (PORT=0) and reads it here, in a folder only
 * the owner opens: no other program can wait on a known port in this one's place. */
function tellPort(port) {
  log('info', 'listening', { port });
  const file = setting('EVE_PORT_FILE');
  if (!file) return;
  writeFileSync(`${file}.tmp`, JSON.stringify({ port, pid: process.pid }), { mode: 0o600 });
  renameSync(`${file}.tmp`, file);
}

async function main() {
  const port = Number(setting('PORT', '3000'));
  // Eve for Windows sets 127.0.0.1: there is no container network around it.
  const host = setting('HOST', '0.0.0.0');
  const linkFile = setting('EVE_LINK_FILE', '/link/link.json');
  let secret = ownSecret();
  let webhookPath = setting('EVE_WEBHOOK_PATH', '');
  const linkedSecret = !secret;
  const linkedPath = !webhookPath;
  if (linkedSecret || linkedPath) {
    const link = readLink(linkFile) ?? (await waitForLink(linkFile, port, host));
    if (linkedSecret) secret = link.secret;
    if (linkedPath) webhookPath = link.webhookPath;
  }
  if (secret.length < 32) {
    throw new Error('EVE_SIDECAR_SECRET must be at least 32 characters (openssl rand -hex 32)');
  }
  const dataDir = setting('DATA_DIR', '/data');
  if (await adoptLegacy(dataDir, setting('EVE_LEGACY_DIR', '/legacy'))) {
    log('info', 'copied the logins of the old ./volumes/zalo-personal folder');
  }
  const { Zalo } = await import('zca-js');
  const limiters = new Map();
  const eve = new EveClient({
    baseUrl: setting('EVE_URL', 'http://eve-server:8000'),
    webhookPath,
    secret,
  });
  const accounts = new AccountManager({
    dir: dataDir,
    secret,
    createZalo: () => new Zalo({ selfListen: true, checkUpdate: false, logging: false }),
    eve,
    // Message history for the Zalo tools, encrypted, in days (0 = memory only, 2 hours).
    historyDays: Number(setting('ZALO_HISTORY_DAYS', '30')),
    // Pacing and the hourly cap are per Zalo account.
    limiterFor: (id) => {
      if (!limiters.has(id)) {
        limiters.set(
          id,
          new SendLimiter({
            minIntervalMs: Number(setting('SEND_MIN_INTERVAL_MS', '3000')),
            maxPerHour: Number(setting('SEND_MAX_PER_HOUR', '60')),
          }),
        );
      }
      return limiters.get(id);
    },
  });
  await accounts.load();
  const server = buildServer({ accounts, secret });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(port, host, resolve);
  });
  tellPort(server.address().port);
  await accounts.start();
  await accounts.pruneHistory();
  setInterval(() => void accounts.pruneHistory(), 3_600_000).unref();
  // Follow Eve's link: a new webhook path (rotated, or Zalo moved to another Brain) applies at
  // once; a new secret needs a fresh start (Docker restarts the container).
  if (linkedSecret || linkedPath) {
    setInterval(() => {
      const link = readLink(linkFile);
      if (!link) return;
      if (linkedSecret && link.secret !== secret) {
        log('info', 'eve changed the link secret: restarting');
        stop();
      }
      if (linkedPath && link.webhookPath !== eve.url.pathname) {
        eve.setPath(link.webhookPath);
        log('info', 'eve changed the webhook path');
      }
    }, LINK_FOLLOW_MS).unref();
  }
  function stop() {
    for (const { bridge } of accounts.accounts.values()) bridge.api?.listener?.stop?.();
    process.exit(0);
  }
  process.on('SIGTERM', stop);
  process.on('SIGINT', stop);
}

process.on('unhandledRejection', (error) => {
  log('error', 'unhandled rejection', { error: error?.name ?? String(error) });
});

main().catch((error) => {
  log('error', 'startup failed', { error: error?.message });
  process.exit(1);
});
