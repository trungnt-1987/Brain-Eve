// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Entry point. Configuration comes from environment variables (see deploy/zalo-personal.env.example).

import { readFileSync } from 'node:fs';

import { AccountManager } from './accounts.js';
import { EveClient } from './eve-client.js';
import { SendLimiter } from './limiter.js';
import { log } from './log.js';
import { buildServer } from './server.js';

function setting(name, fallback) {
  const value = process.env[name];
  return value === undefined || value === '' ? fallback : value;
}

function readSecret() {
  const file = setting('EVE_SIDECAR_SECRET_FILE');
  const secret = file ? readFileSync(file, 'utf8').trim() : setting('EVE_SIDECAR_SECRET', '');
  if (secret.length < 32) {
    throw new Error('EVE_SIDECAR_SECRET must be at least 32 characters (openssl rand -hex 32)');
  }
  return secret;
}

async function main() {
  const secret = readSecret();
  const { Zalo } = await import('zca-js');
  const limiters = new Map();
  const accounts = new AccountManager({
    dir: setting('DATA_DIR', '/data'),
    secret,
    createZalo: () => new Zalo({ selfListen: false, checkUpdate: false, logging: false }),
    eve: new EveClient({
      baseUrl: setting('EVE_URL', 'http://eve-server:8000'),
      webhookPath: setting('EVE_WEBHOOK_PATH', ''),
      secret,
    }),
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
  const port = Number(setting('PORT', '3000'));
  buildServer({ accounts, secret }).listen(port, '0.0.0.0', () => log('info', 'listening', { port }));
  await accounts.start();
  await accounts.pruneHistory();
  setInterval(() => void accounts.pruneHistory(), 3_600_000).unref();
  const stop = () => {
    for (const { bridge } of accounts.accounts.values()) bridge.api?.listener?.stop?.();
    process.exit(0);
  };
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
