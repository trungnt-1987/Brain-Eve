// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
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

const STATUS = {
  not_logged_in: 409,
  not_allowed: 403,
  invalid_text: 400,
  busy: 409,
  logged_in: 409,
  hourly_limit: 429,
  too_large: 413,
  not_found: 404,
  too_many: 409,
};

/** Account commands (M12a): one function per signed endpoint, each gets the parsed body. */
function accountRoutes(accounts) {
  return {
    '/accounts': () => accounts.list(),
    '/accounts/add': (input) => accounts.add(input.nickname),
    '/accounts/status': (input) => accounts.status(input.id),
    '/accounts/login': (input) => accounts.relogin(input.id),
    '/accounts/cancel': (input) => accounts.cancel(input.id),
    '/accounts/rename': (input) => accounts.rename(input.id, input.nickname),
    '/accounts/chat': (input) => accounts.setChat(input.id),
    '/accounts/remove': (input) => accounts.remove(input.id),
    '/accounts/threads': (input) => accounts.entry(input.id).bridge.threads(input.query),
    '/accounts/messages': (input) =>
      accounts.entry(input.id).bridge.messages({ threadId: input.thread_id, since: input.since, limit: input.limit }),
    '/accounts/send': (input) =>
      accounts.entry(input.id).bridge.sendTo(input.thread_id, input.text, input.thread_type),
  };
}

/** The chat account's bridge for the channel's own commands; a login makes the first account. */
function chatOf(accounts, bridge) {
  return accounts ? accounts.chatBridge() : bridge;
}

export function buildServer({ bridge = null, accounts = null, secret, now = () => Date.now() }) {
  const routes = accounts ? accountRoutes(accounts) : {};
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
      const chat = chatOf(accounts, bridge);
      if (Object.hasOwn(routes, req.url)) {
        reply(res, 200, await routes[req.url](input ?? {}));
      } else if (req.url === '/send') {
        if (!chat) throw Object.assign(new Error('no account'), { code: 'not_logged_in' });
        reply(res, 200, await chat.send(input.thread_id, input.text));
      } else if (req.url === '/login') {
        if (chat) reply(res, 202, await chat.loginQR());
        else reply(res, 202, { state: 'starting', id: (await accounts.add('')).id });
      } else if (req.url === '/logout') {
        reply(res, 200, chat ? await chat.logout() : { status: 'logged_out' });
      } else if (req.url === '/status') {
        reply(res, 200, chat ? { state: chat.state, login_running: chat.loginRunning } : { state: 'logged_out', login_running: false });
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
