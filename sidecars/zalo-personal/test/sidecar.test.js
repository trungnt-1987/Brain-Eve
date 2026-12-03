// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtemp, readFile, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { EventEmitter } from 'node:events';
import { test } from 'node:test';

import { AccountManager } from '../src/accounts.js';
import { Bridge, QrEvent, ThreadType } from '../src/bridge.js';
import { EveClient } from '../src/eve-client.js';
import { SendLimiter } from '../src/limiter.js';
import { buildServer } from '../src/server.js';
import { ReplayGuard, sign, signedHeaders, verify } from '../src/signing.js';
import { CredentialStore } from '../src/store.js';

const SECRET = 'x'.repeat(40);

class FakeListener extends EventEmitter {
  start() {
    this.started = true;
  }
  stop() {
    this.stopped = true;
  }
}

function fakeApi() {
  const api = { listener: new FakeListener(), sent: [] };
  api.sendMessage = async (content, threadId, type) => {
    api.sent.push({ content, threadId, type });
    return { message: { msgId: 1 } };
  };
  return api;
}

function fakeEve() {
  return { events: [], async event(e) { this.events.push(e); return 200; } };
}

async function tempStore(secret = SECRET) {
  return new CredentialStore(await mkdtemp(join(tmpdir(), 'zp-')), secret);
}

const instantLimiter = () => new SendLimiter({ minIntervalMs: 0, jitterMs: 0, sleep: async () => {} });

test('signing round trip, freshness and replay', () => {
  const body = Buffer.from('{"a":1}');
  const now = 1_800_000_000_000;
  const headers = Object.fromEntries(
    Object.entries(signedHeaders(SECRET, body, now)).map(([k, v]) => [k.toLowerCase(), v]),
  );
  const guard = new ReplayGuard();
  assert.ok(verify(SECRET, headers, body, guard, now));
  assert.ok(!verify(SECRET, headers, body, guard, now), 'replay refused');
  assert.ok(!verify(SECRET, headers, body, new ReplayGuard(), now + 10 * 60_000), 'stale');
  assert.ok(!verify('other'.repeat(10), headers, body, new ReplayGuard(), now));
  assert.ok(!verify(SECRET, { ...headers, 'x-eve-timestamp': 'abc' }, body, new ReplayGuard(), now));
  // Matches Eve's Python implementation: HMAC(secret, "<ts>." + body).
  assert.equal(sign('k', 1, Buffer.from('b')), 'v1=2946e37a45bb02a0bf1bf1a7d9219543801fedd301f9f485aebd72c928639bea');
});

test('credential store encrypts, rejects a wrong key and clears', async () => {
  const store = await tempStore();
  assert.equal(await store.load(), null);
  await store.save({ imei: 'i', cookie: [{ name: 'zpw', value: 'secret-cookie' }], userAgent: 'ua' });
  const raw = await readFile(store.path, 'utf8');
  assert.ok(!raw.includes('secret-cookie'));
  assert.equal((await stat(store.path)).mode & 0o777, 0o600);
  assert.equal((await store.load()).imei, 'i');
  const wrong = new CredentialStore(store.dir, 'y'.repeat(40));
  assert.equal(await wrong.load(), null);
  const record = JSON.parse(await readFile(store.path, 'utf8'));
  record.tag = Buffer.from(record.tag, 'base64').subarray(0, 4).toString('base64');
  await writeFile(store.path, JSON.stringify(record));
  assert.equal(await store.load(), null, 'truncated tag refused');
  await writeFile(store.path, 'garbage');
  assert.equal(await store.load(), null);
  await store.clear();
  assert.equal(await store.load(), null);
});

test('limiter paces and caps', async () => {
  let clock = 0;
  const waits = [];
  const limiter = new SendLimiter({
    minIntervalMs: 3000,
    jitterMs: 0,
    maxPerHour: 2,
    now: () => clock,
    sleep: async (ms) => { waits.push(ms); clock += ms; },
  });
  clock = 10_000;
  await limiter.schedule(async () => 'a');
  await limiter.schedule(async () => 'b');
  assert.deepEqual(waits, [3000]);
  await assert.rejects(limiter.schedule(async () => 'c'), { code: 'hourly_limit' });
  clock += 3_600_001;
  assert.equal(await limiter.schedule(async () => 'd'), 'd');
});

test('bridge forwards only private text and replies only to recent senders', async () => {
  const api = fakeApi();
  const eve = fakeEve();
  const store = await tempStore();
  await store.save({ imei: 'i', cookie: [], userAgent: 'ua' });
  const bridge = new Bridge({
    createZalo: () => ({ login: async () => api }),
    store,
    eve,
    limiter: instantLimiter(),
  });
  await bridge.start();
  assert.equal(bridge.state, 'logged_in');
  assert.ok(api.listener.started);
  await assert.rejects(bridge.send('u1', 'hi'), { code: 'not_allowed' });

  await bridge.onMessage({ type: ThreadType.Group, threadId: 'g', isSelf: false, data: { content: 'x' } });
  await bridge.onMessage({ type: ThreadType.User, threadId: 'u1', isSelf: true, data: { content: 'x' } });
  await bridge.onMessage({
    type: ThreadType.User,
    threadId: 'u1',
    isSelf: false,
    data: { msgId: 'm1', uidFrom: 'u1', dName: 'Trung', content: 'xin chào' },
  });
  await bridge.onMessage({
    type: ThreadType.User,
    threadId: 'u1',
    isSelf: false,
    data: { msgId: 'm2', uidFrom: 'u1', content: { href: 'photo' } },
  });
  const messages = eve.events.filter((e) => e.type === 'message');
  assert.equal(messages.length, 2);
  assert.equal(messages[0].text, 'xin chào');
  assert.equal(messages[1].text, null);

  assert.deepEqual(await bridge.send('u1', 'chào anh'), { status: 'sent' });
  assert.deepEqual(api.sent[0], { content: { msg: 'chào anh' }, threadId: 'u1', type: ThreadType.User });
  await assert.rejects(bridge.send('u1', ''), { code: 'invalid_text' });
  await assert.rejects(bridge.send('u1', 'x'.repeat(2001)), { code: 'invalid_text' });

  api.listener.emit('closed', 3000, 'dup');
  assert.equal(bridge.api, null);
  await assert.rejects(bridge.send('u1', 'hi'), { code: 'not_logged_in' });
});

test('bridge QR login reports QR, saves credentials and handles expiry', async () => {
  const api = fakeApi();
  const eve = fakeEve();
  const store = await tempStore();
  const bridge = new Bridge({
    createZalo: () => ({
      async loginQR(_opts, cb) {
        await cb({ type: QrEvent.Generated, data: { image: 'iVBORw0KGgo=' } });
        await cb({ type: QrEvent.Scanned, data: { display_name: 'Trung phụ' } });
        await cb({ type: QrEvent.GotLoginInfo, data: { cookie: [], imei: 'im', userAgent: 'ua' } });
        return api;
      },
    }),
    store,
    eve,
    limiter: instantLimiter(),
  });
  await bridge.start();
  assert.equal(eve.events.at(-1).state, 'logged_out');
  assert.deepEqual(await bridge.loginQR(), { state: 'starting' });
  await bridge.pending;
  const states = eve.events.map((e) => e.state);
  assert.deepEqual(states.slice(1), ['qr', 'scanned', 'logged_in']);
  assert.equal(eve.events[1].qr, 'data:image/png;base64,iVBORw0KGgo=');
  assert.equal((await store.load()).imei, 'im');
  await assert.rejects(bridge.loginQR(), { code: 'logged_in' });
  await bridge.logout();
  assert.equal(await store.load(), null);
  assert.ok(api.listener.stopped);

  let aborted = false;
  const expiring = new Bridge({
    createZalo: () => ({
      async loginQR(_opts, cb) {
        await cb({ type: QrEvent.Generated, data: { image: '<script>' } });
        await cb({ type: QrEvent.Expired, data: null, actions: { abort: () => { aborted = true; } } });
        return undefined;
      },
    }),
    store,
    eve: fakeEve(),
    limiter: instantLimiter(),
  });
  await expiring.loginQR();
  await expiring.pending;
  assert.ok(aborted);
  assert.equal(expiring.eve.events[0].qr, undefined, 'invalid QR data dropped');
  assert.equal(expiring.state, 'logged_out');
});

test('bridge start with rejected saved login reports logged_out', async () => {
  const store = await tempStore();
  await store.save({ imei: 'i', cookie: [], userAgent: 'ua' });
  const eve = fakeEve();
  const bridge = new Bridge({
    createZalo: () => ({ login: async () => { throw new Error('expired'); } }),
    store,
    eve,
    limiter: instantLimiter(),
  });
  await bridge.start();
  assert.deepEqual(eve.events[0], { type: 'status', state: 'logged_out', reason: 'session_expired' });
});

async function withServer(bridge, fn) {
  const server = buildServer({ bridge, secret: SECRET });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    await fn(base);
  } finally {
    server.close();
  }
}

async function post(base, path, payload, secret = SECRET, op = path) {
  const body = Buffer.from(JSON.stringify({ ...payload, op, nonce: Math.random().toString(36) }));
  const res = await fetch(base + path, {
    method: 'POST',
    body,
    headers: { 'Content-Type': 'application/json', ...signedHeaders(secret, body) },
  });
  return { status: res.status, json: await res.json() };
}

test('control server requires signatures and maps errors', async () => {
  const calls = [];
  const bridge = {
    state: 'logged_in',
    async send(thread, text) {
      calls.push([thread, text]);
      if (thread === 'nope') {
        const e = new Error('x');
        e.code = 'not_allowed';
        throw e;
      }
      return { status: 'sent' };
    },
    async loginQR() { return { state: 'starting' }; },
    async logout() { return { status: 'logged_out' }; },
    loginRunning: false,
  };
  await withServer(bridge, async (base) => {
    assert.equal((await fetch(`${base}/health`)).status, 200);
    assert.equal((await fetch(`${base}/send`)).status, 405);
    assert.equal((await post(base, '/send', { thread_id: 'u1', text: 'hi' }, 'z'.repeat(40))).status, 401);
    assert.deepEqual(await post(base, '/send', { thread_id: 'u1', text: 'hi' }), { status: 200, json: { status: 'sent' } });
    assert.equal((await post(base, '/send', { thread_id: 'nope', text: 'hi' })).status, 403);
    assert.equal((await post(base, '/login', {})).status, 202);
    assert.equal((await post(base, '/logout', {})).status, 200);
    assert.deepEqual((await post(base, '/status', {})).json, { state: 'logged_in', login_running: false });
    // A signed body made for another endpoint (or an event without op) is refused.
    assert.equal((await post(base, '/logout', {}, SECRET, '/send')).status, 400);
    assert.equal((await post(base, '/send', { thread_id: 'u1', text: 'hi' }, SECRET, null)).status, 400);
    assert.equal((await post(base, '/other', {})).status, 404);
    const big = await post(base, '/send', { text: 'x'.repeat(70_000) });
    assert.equal(big.status, 413);
  });
  assert.equal(calls.length, 2);
});

test('eve client signs events and sends Host localhost', async () => {
  const received = [];
  const server = createServer((req, res) => {
    const chunks = [];
    req.on('data', (c) => chunks.push(c));
    req.on('end', () => {
      received.push({ headers: req.headers, body: Buffer.concat(chunks), url: req.url });
      res.writeHead(200).end('{}');
    });
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  try {
    const client = new EveClient({
      baseUrl: `http://127.0.0.1:${server.address().port}`,
      webhookPath: '/webhooks/ch/zalo_personal/tok',
      secret: SECRET,
    });
    assert.equal(await client.event({ type: 'status', state: 'qr' }), 200);
    const [{ headers, body, url }] = received;
    assert.equal(url, '/webhooks/ch/zalo_personal/tok');
    assert.equal(headers.host, 'localhost');
    assert.ok(verify(SECRET, headers, body, new ReplayGuard()));
  } finally {
    server.close();
  }
  assert.throws(() => new EveClient({ baseUrl: 'http://x', webhookPath: '/api/x', secret: SECRET }));
  // A Brain other than the one made from v0.0.x data has its id in the path (ADR 0012).
  assert.ok(new EveClient({ baseUrl: 'http://x', webhookPath: '/webhooks/b/ab12cd34/ch/zalo_personal/t', secret: SECRET }));
  assert.throws(() => new EveClient({ baseUrl: 'http://x', webhookPath: '/webhooks/b/AB/ch/zalo_personal/t', secret: SECRET }));
  assert.throws(() => new EveClient({ baseUrl: 'ftp://x', webhookPath: '/webhooks/ch/zalo_personal/t', secret: SECRET }));
});

test('logout during a QR login cancels it; later scans do not log in', async () => {
  const api = fakeApi();
  const eve = fakeEve();
  const store = await tempStore();
  let release;
  const scanned = new Promise((r) => { release = r; });
  let aborted = false;
  const bridge = new Bridge({
    createZalo: () => ({
      async loginQR(_opts, cb) {
        await cb({ type: QrEvent.Generated, data: { image: 'iVBORw0KGgo=' }, actions: { abort: () => { aborted = true; } } });
        await scanned;
        await cb({ type: QrEvent.GotLoginInfo, data: { cookie: [], imei: 'im', userAgent: 'ua' } });
        return api;
      },
    }),
    store,
    eve,
    limiter: instantLimiter(),
  });
  await bridge.loginQR();
  await new Promise((r) => setImmediate(r));
  await bridge.logout();
  assert.ok(aborted, 'running QR login aborted');
  assert.equal(bridge.loginRunning, false);
  release();
  await bridge.pending;
  assert.equal(bridge.api, null, 'cancelled login not attached');
  assert.equal(await store.load(), null, 'credentials not kept');
  assert.equal(eve.events.at(-1).state, 'logged_out');
});

test('qr event failures are contained and the reply window is bounded', async () => {
  const bridge = new Bridge({
    createZalo: () => ({}),
    store: { save: async () => { throw new Error('EACCES'); } },
    eve: fakeEve(),
    limiter: instantLimiter(),
  });
  await bridge.onQrEvent({ type: QrEvent.GotLoginInfo, data: { cookie: [], imei: 'i', userAgent: 'u' } });
  let now = 0;
  bridge.now = () => now;
  bridge.remember('old');
  now = 25 * 3_600_000;
  bridge.remember('new');
  assert.deepEqual([...bridge.recent.keys()], ['new'], 'senders older than 24 h are dropped');
});

// ---- Several accounts (M12a) ------------------------------------------------------------

async function tempDir() {
  return mkdtemp(join(tmpdir(), 'zpa-'));
}

function qrZalo(api, { ownId = '111', name = 'Trung phụ' } = {}) {
  return () => ({
    async loginQR(_opts, cb) {
      await cb({ type: QrEvent.Generated, data: { image: 'iVBORw0KGgo=' } });
      await cb({ type: QrEvent.Scanned, data: { display_name: name } });
      await cb({ type: QrEvent.GotLoginInfo, data: { cookie: [], imei: 'im', userAgent: 'ua' } });
      api.getOwnId = () => ownId;
      return api;
    },
  });
}

test('accounts: add with a nickname, the first is the chat account, rename, chat, remove', async () => {
  const dir = await tempDir();
  const eve = fakeEve();
  let zalo = qrZalo(fakeApi(), { ownId: '111', name: 'Zalo A' });
  const accounts = new AccountManager({
    dir,
    secret: SECRET,
    createZalo: () => zalo(),
    eve,
    limiterFor: () => instantLimiter(),
  });
  await accounts.load();
  const first = await accounts.add('  Bán hàng <b> ');
  await accounts.entry(first.id).bridge.pending;
  let view = accounts.status(first.id);
  assert.equal(view.nickname, 'Bán hàng b');
  assert.equal(view.state, 'logged_in');
  assert.equal(view.zalo_name, 'Zalo A', 'the Zalo name is kept beside the nickname');
  assert.equal(view.chat, true);
  assert.ok(eve.events.some((e) => e.state === 'logged_in'), 'the chat account reports to Eve');

  zalo = qrZalo(fakeApi(), { ownId: '222', name: 'Zalo B' });
  const second = await accounts.add('Cá nhân');
  await accounts.entry(second.id).bridge.pending;
  assert.equal(accounts.status(second.id).chat, false);
  assert.equal(accounts.list().accounts.length, 2);

  await accounts.rename(second.id, 'Nhà');
  await accounts.setChat(second.id);
  assert.equal(accounts.status(second.id).chat, true);
  assert.equal(accounts.status(first.id).chat, false);
  const saved = JSON.parse(await readFile(join(dir, 'accounts.json'), 'utf8'));
  assert.deepEqual(saved.accounts.map((a) => [a.nickname, a.chat]), [['Bán hàng b', false], ['Nhà', true]]);
  assert.ok(!JSON.stringify(saved).includes('imei'), 'the registry holds no login data');

  // The same Zalo account twice is refused.
  zalo = qrZalo(fakeApi(), { ownId: '111', name: 'Zalo A' });
  const twin = await accounts.add('');
  await accounts.entry(twin.id).bridge.pending;
  assert.equal(accounts.status(twin.id).state, 'error', 'never shown as logged in');
  assert.equal(accounts.status(twin.id).reason, 'duplicate');
  assert.equal(accounts.entry(twin.id).bridge.api, null);
  await accounts.cancel(twin.id);
  assert.equal(accounts.list().accounts.length, 2, 'a cancelled account that never logged in is gone');

  await accounts.remove(second.id);
  assert.equal(accounts.status(first.id).chat, true, 'the chat role moves to the next account');
  await assert.rejects(async () => accounts.status(second.id), { code: 'not_found' });
});

test('accounts: a pre-M12a login becomes the chat account; tools read, list and send', async () => {
  const dir = await tempDir();
  await new CredentialStore(dir, SECRET).save({ imei: 'i', cookie: [], userAgent: 'ua' });
  const api = fakeApi();
  api.getAllFriends = async () => [{ userId: '42', displayName: 'Chị Hà' }];
  const accounts = new AccountManager({
    dir,
    secret: SECRET,
    createZalo: () => ({ login: async () => api }),
    eve: fakeEve(),
    limiterFor: () => instantLimiter(),
  });
  await accounts.load();
  await accounts.start();
  const [only] = accounts.list().accounts;
  assert.equal(only.chat, true);
  assert.equal(only.state, 'logged_in');
  const bridge = accounts.entry(only.id).bridge;
  await bridge.onMessage({ type: ThreadType.Group, threadId: '9', isSelf: false, data: { uidFrom: '5', dName: 'An', content: 'họp lúc 3h' } });
  await bridge.onMessage({ type: ThreadType.User, threadId: '42', isSelf: true, data: { content: 'mine' } });
  const read = bridge.messages({});
  assert.equal(read.messages.length, 1);
  assert.equal(read.messages[0].thread_type, 'group');
  assert.equal(bridge.messages({ since: read.cursor }).messages.length, 0);
  const found = await bridge.threads('ha');
  assert.deepEqual(found.threads.map((t) => t.thread_id), ['42']);
  assert.deepEqual(await bridge.sendTo('42', 'chào chị'), { status: 'sent' });
  await assert.rejects(bridge.sendTo('../x', 'hi'), { code: 'invalid_text' });

  const server = buildServer({ accounts, secret: SECRET });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  const call = async (path, payload) => {
    const body = Buffer.from(JSON.stringify({ ...payload, op: path }));
    const res = await fetch(`http://127.0.0.1:${port}${path}`, { method: 'POST', headers: signedHeaders(SECRET, body), body });
    return [res.status, await res.json()];
  };
  const [status, list] = await call('/accounts', {});
  assert.equal(status, 200);
  assert.equal(list.accounts[0].id, only.id);
  assert.equal((await call('/accounts/status', { id: 'ffffffffffff' }))[0], 404);
  assert.equal((await call('/status', {}))[1].state, 'logged_in');
  server.close();
});
