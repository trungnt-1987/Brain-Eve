// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
// Control API for Eve, reachable only on the private Docker network. Every request except
// GET /health must carry Eve's HMAC signature (src/signing.js). Eve puts a random nonce in
// every body, so a repeated signature is always a replay.

import { createServer } from 'node:http';

import { SidecarError } from './bridge.js';
import { log } from './log.js';
import { ReplayGuard, verify } from './signing.js';

const MAX_BODY = 64 * 1024;

function reply(res, status, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    'Content-Type': 'application/json',
    'Content-Length': Buffer.byteLength(body),
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size <= MAX_BODY) chunks.push(chunk); // over the cap: drain, then answer 413
    });
    req.on('end', () =>
      size > MAX_BODY
        ? reject(new SidecarError('too_large', 'body too large'))
        : resolve(Buffer.concat(chunks)),
    );
    req.on('error', reject);
  });
}

const STATUS = { not_logged_in: 409, not_allowed: 403, invalid_text: 400, busy: 409, logged_in: 409, hourly_limit: 429, too_large: 413 };

export function buildServer({ bridge, secret, now = () => Date.now() }) {
  const replay = new ReplayGuard();
  return createServer(async (req, res) => {
    try {
      if (req.method === 'GET' && req.url === '/health') {
        reply(res, 200, { ok: true });
        return;
      }
      if (req.method !== 'POST') {
        reply(res, 405, { error: 'method_not_allowed' });
        return;
      }
      const body = await readBody(req);
      if (!verify(secret, req.headers, body, replay, now())) {
        reply(res, 401, { error: 'unauthenticated' });
        return;
      }
      let input = {};
      if (body.length) {
        try {
          input = JSON.parse(body.toString('utf8'));
        } catch {
          reply(res, 400, { error: 'invalid_json' });
          return;
        }
      }
      // Eve binds every command body to its endpoint, so a captured event or another
      // command cannot be replayed here.
      if (input?.op !== req.url) {
        reply(res, 400, { error: 'op_mismatch' });
        return;
      }
      if (req.url === '/send') {
        reply(res, 200, await bridge.send(input.thread_id, input.text));
      } else if (req.url === '/login') {
        reply(res, 202, await bridge.loginQR());
      } else if (req.url === '/logout') {
        reply(res, 200, await bridge.logout());
      } else if (req.url === '/status') {
        reply(res, 200, { state: bridge.state, login_running: bridge.loginRunning });
      } else {
        reply(res, 404, { error: 'not_found' });
      }
    } catch (error) {
      const code = error?.code && STATUS[error.code] ? error.code : 'internal';
      if (code === 'internal') log('error', 'request failed', { error: error?.name });
      reply(res, STATUS[code] ?? 500, { error: code });
    }
  });
}
