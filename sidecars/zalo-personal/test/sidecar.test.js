// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { mkdtemp, readFile, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { EventEmitter } from 'node:events';
import { test } from 'node:test';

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
