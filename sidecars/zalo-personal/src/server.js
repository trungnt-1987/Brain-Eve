// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Control API for Eve, reachable only on the private Docker network. Every request except
// GET /health must carry Eve's HMAC signature (src/signing.js). Eve puts a random nonce in
// every body, so a repeated signature is always a replay.

import { createServer } from 'node:http';

import { SidecarError } from './bridge.js';
import { log } from './log.js';
import { ReplayGuard, TOLERANCE_SECONDS, verify } from './signing.js';

const MAX_BODY = 64 * 1024;
// A file for zalo_send_file travels base64 in the signed body: 25 MB of bytes, plus JSON.
const MAX_FILE_BODY = 36 * 1024 * 1024;
const BIG_BODY = new Set(['/accounts/send_file']);
const BIG_AT_ONCE = 2;
const REF = /^[0-9a-f]{16,64}$/;
const MAX_WAIT_MS = 15_000;
const SIGNATURE = /^v1=[0-9a-f]{64}$/;

/** Cheap checks before a body is read: a fresh timestamp and a well-formed signature header, so
 * a caller without the secret's headers cannot make the sidecar buffer big bodies (review 3D, 4). */
function plausible(headers, now) {
  const stamp = Number(headers['x-eve-timestamp']);
  return Number.isFinite(stamp) && Math.abs(now / 1000 - stamp) <= TOLERANCE_SECONDS && SIGNATURE.test(String(headers['x-eve-signature'] ?? ''));
}

function reply(res, status, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    'Content-Type': 'application/json',
    'Content-Length': Buffer.byteLength(body),
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function readBody(req, max = MAX_BODY) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size <= max) chunks.push(chunk); // over the cap: drain, then answer 413
    });
    req.on('end', () =>
      size > max
        ? reject(new SidecarError('too_large', 'body too large'))
        : resolve(Buffer.concat(chunks)),
    );
    req.on('error', reject);
  });
}

const STATUS = {
  not_logged_in: 409,
  not_allowed: 403,
  retry_later: 409,
  invalid_text: 400,
  busy: 409,
  logged_in: 409,
  account_changed: 409,
  hourly_limit: 429,
  too_large: 413,
  not_found: 404,
  bad_media: 400,
  media_unavailable: 502,
  refused: 502,
};

/** A time boundary from Eve: epoch ms, or null. */
function ms(value) {
  const n = Number(value);
  return value === null || value === undefined || value === '' || !Number.isFinite(n) ? null : n;
}

function int(value, fallback, min, max) {
  const n = Number(value);
  return Number.isInteger(n) ? Math.max(min, Math.min(n, max)) : fallback;
}

function kindsOf(value) {
  return Array.isArray(value) ? value.map((k) => String(k).slice(0, 30)).slice(0, 20) : null;
}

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
    '/accounts/threads': (input) =>
      accounts.entry(input.id).bridge.threads(input.query, ['user', 'group'].includes(input.type) ? input.type : 'all'),
    '/accounts/messages': (input) => {
      // Only a chatbot reads oldest first: Eve wants the wake-ups again, whatever she said before.
      if (input.oldest_first === true) accounts.feedOffUntil = 0;
      return accounts.entry(input.id).bridge.messages({
        threadId: input.thread_id,
        since: ms(input.since),
        limit: int(input.limit, 50, 1, 100),
        oldestFirst: input.oldest_first === true,
      });
    },
    '/accounts/send': (input) => {
      const { bridge } = accounts.entry(input.id);
      const send = () =>
        bridge.sendTo(input.thread_id, input.text, input.thread_type, {
          replyTo: input.reply_to ?? null,
          styles: input.styles ?? null,
          purpose: purposeOf(input),
          mention: input.mention ?? null,
        });
      // An Eve before v0.1.34 gives no name and waits until the message is out.
      return refOf(input) ? bridge.sendNamed(refOf(input), waitOf(input), send) : send();
    },
    '/accounts/sent': async (input) => {
      const { bridge } = accounts.entry(input.id);
      try {
        return await bridge.sentState(refOf(input), waitOf(input));
      } catch (error) {
        return { status: 'failed', error: codeOf(error) }; // the send failed, not this question
      }
    },
    // v0.0.3 3D: Zalo cá nhân đầy đủ (the sample's 15 tools).
    '/accounts/mark_read': (input) => accounts.entry(input.id).bridge.markRead(input.cursor),
    '/accounts/history': (input) =>
      accounts.entry(input.id).bridge.historyQuery({
        threadId: input.thread_id ?? null,
        senderId: input.sender_id ?? null,
        from: ms(input.from),
        until: ms(input.until),
        text: typeof input.text === 'string' ? input.text.slice(0, 200) : null,
        kinds: kindsOf(input.kinds),
        limit: int(input.limit, 50, 1, 500),
        before: ms(input.before),
        max: Array.isArray(input.kinds) && input.kinds.length === 1 && input.kinds[0] === 'group.join' ? 500 : 200,
      }),
    '/accounts/labels': (input) =>
      accounts.entry(input.id).bridge.labels({ threadId: input.thread_id ?? null, refresh: input.refresh === true }),
    '/accounts/labels/edit': (input) => accounts.entry(input.id).bridge.editLabels(input.ops),
    '/accounts/join_requests': (input) => accounts.entry(input.id).bridge.joinRequests(input.thread_id),
    '/accounts/review_join': (input) =>
      accounts.entry(input.id).bridge.reviewJoin(input.thread_id, input.user_ids, input.action),
    '/accounts/typing': (input) => accounts.entry(input.id).bridge.typing(input.thread_id, input.thread_type, purposeOf(input)),
    '/accounts/react': (input) =>
      accounts
        .entry(input.id)
        .bridge.react(input.thread_id, input.thread_type, input.msg_id, input.reaction, input.cli_msg_id ?? null, purposeOf(input)),
    '/accounts/send_file': (input) =>
      accounts.entry(input.id).bridge.sendFile(input.thread_id, input.thread_type, {
        name: input.name,
        data: input.data,
        caption: input.caption ?? '',
      }, purposeOf(input)),
    '/accounts/media': (input) => accounts.entry(input.id).bridge.media(input.thread_id, input.msg_id),
    '/accounts/profile': (input) => accounts.entry(input.id).bridge.profile(input.thread_id),
    '/accounts/avatar': (input) => accounts.entry(input.id).bridge.avatar(input.thread_id, input.type),
    // v0.0.3 3B: Hộp thư (owner only on Eve's side) and friend requests for chatbots.
    '/accounts/block': (input) => accounts.entry(input.id).bridge.block(input.user_id, input.on === true),
    '/accounts/leave_group': (input) => accounts.entry(input.id).bridge.leaveGroup(input.thread_id),
    '/accounts/friend_requests': (input) => accounts.entry(input.id).bridge.friendRequests(),
    '/accounts/friend_accept': (input) => accounts.entry(input.id).bridge.acceptFriend(input.user_id),
    // v0.1.16: friends' aliases (tên gợi nhớ) <-> the customer's name in Eve's Hội thoại.
    '/accounts/aliases': (input) => accounts.entry(input.id).bridge.aliasList(input.user_id ?? null, input.refresh === true),
    '/accounts/alias': (input) => accounts.entry(input.id).bridge.setAlias(input.user_id, typeof input.alias === 'string' ? input.alias : ''),
  };
}

function refOf(input) {
  return typeof input.ref === 'string' && REF.test(input.ref) ? input.ref : null;
}

function waitOf(input) {
  return int(input.wait_ms, 0, 0, MAX_WAIT_MS);
}

/** "refused": Zalo answered no. "internal" says nothing about what Zalo did: a message may have
 * gone out (R3S-01). */
function codeOf(error) {
  if (error?.name === 'ZcaApiError' && Number.isInteger(error.code)) return 'refused';
  return error?.code && STATUS[error.code] ? error.code : 'internal';
}

/** "bot": a chatbot answering a chat that wrote (v0.0.3 Đợt 3, 3A); "owner": the owner's own
 * reply from Eve's Hộp thư (3B); anything else is a tool. */
function purposeOf(input) {
  return input.purpose === 'bot' || input.purpose === 'owner' ? input.purpose : null;
}

/** The chat account's bridge for the channel's own commands; a login makes the first account. */
function chatOf(accounts, bridge) {
  return accounts ? accounts.chatBridge() : bridge;
}

export function buildServer({ bridge = null, accounts = null, secret, now = () => Date.now() }) {
  const routes = accounts ? accountRoutes(accounts) : {};
  const replay = new ReplayGuard();
  let bigRunning = 0;
  const server = createServer(async (req, res) => {
    let big = false;
    try {
      if (req.method === 'GET' && req.url === '/health') {
        reply(res, 200, { ok: true });
        return;
      }
      if (req.method !== 'POST') {
        reply(res, 405, { error: 'method_not_allowed' });
        return;
      }
      if (!plausible(req.headers, now())) {
        req.resume();
        reply(res, 401, { error: 'unauthenticated' });
        return;
      }
      if (BIG_BODY.has(req.url)) {
        if (bigRunning >= BIG_AT_ONCE) {
          req.resume();
          reply(res, 409, { error: 'busy' });
          return;
        }
        bigRunning += 1;
        big = true;
      }
      const body = await readBody(req, big ? MAX_FILE_BODY : MAX_BODY);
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
      const code = codeOf(error);
      if (code === 'internal') log('error', 'request failed', { error: error?.name });
      reply(res, STATUS[code] ?? 500, { error: code });
    } finally {
      if (big) bigRunning -= 1;
    }
  });
  server.requestTimeout = 120_000; // a slow upload cannot hold memory for Node's default 5 minutes
  return server;
}
