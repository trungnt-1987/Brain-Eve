// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// v0.1.16: friends' aliases (tên gợi nhớ) <-> the customer's name in Eve's Hội thoại.
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import { AccountManager } from '../src/accounts.js';
import { Aliases, cleanAlias, stampOf } from '../src/aliases.js';
import { Bridge } from '../src/bridge.js';
import { SendLimiter } from '../src/limiter.js';
import { buildServer } from '../src/server.js';
import { signedHeaders } from '../src/signing.js';
import { CredentialStore } from '../src/store.js';

const SECRET = 'a'.repeat(40);
const T0 = Date.parse('2026-12-18T08:00:00Z');

class FakeListener extends EventEmitter {
  start() {}
  stop() {}
}

function aliasApi(pages = [[{ userId: '42', alias: 'Chị Hà\u202e VIP' }]], updateTime = '1766044800000') {
  const api = { listener: new FakeListener(), calls: [] };
  api.getAliasList = async (count, page) => {
    api.calls.push(['list', count, page]);
    return { items: pages[page - 1] ?? [], updateTime };
  };
  api.changeFriendAlias = async (alias, id) => api.calls.push(['change', alias, id]);
  api.removeFriendAlias = async (id) => api.calls.push(['remove', id]);
  api.getAllFriends = async () => [{ userId: '42', displayName: 'Hà' }, { userId: '43', displayName: 'Nam' }];
  return api;
}

test('cleanAlias: no control, bidi or zero-width tricks, one line, 60 characters', () => {
  assert.equal(cleanAlias(' Lan\n\tAnh\u0000 '), 'Lan Anh');
  assert.equal(cleanAlias('A\u202eB\u200bC'), 'ABC');
  assert.equal(cleanAlias('👨\u200d👩\u200d👧 nhà'), '👨\u200d👩\u200d👧 nhà', 'emoji joiners stay');
  assert.equal(cleanAlias('x'.repeat(80)).length, 60);
  // Cut by code point as Eve counts (QA S4): an emoji is never split into a lone surrogate.
  const emoji = '😀'.repeat(70);
  assert.equal(Array.from(cleanAlias(emoji)).length, 60);
  assert.equal(cleanAlias(emoji), '😀'.repeat(60));
  assert.equal(cleanAlias('a' + '😀'.repeat(60)), 'a' + '😀'.repeat(59));
  assert.ok(!/[\uD800-\uDBFF](?![\uDC00-\uDFFF])/.test(cleanAlias('x'.repeat(59) + '😀😀')), 'no lone surrogate');
  assert.equal(cleanAlias(null), '');
  assert.equal(stampOf('1766044800'), 1766044800000, 'seconds become ms');
  assert.equal(stampOf('1766044800000'), 1766044800000);
  assert.equal(stampOf(''), null);
  assert.equal(stampOf('abc'), null);
});

test('Aliases: pages, once per 15 minutes, a forced pull at most once a minute, back-off', async () => {
  let now = T0;
  const full = Array.from({ length: 100 }, (_, i) => ({ userId: String(1000 + i), alias: `A${i}` }));
  const api = aliasApi([full, [{ userId: '42', alias: 'Hà' }, { userId: 'bad', alias: 'x' }, { userId: '7', alias: '  ' }]]);
  const aliases = new Aliases({ now: () => now, sleep: async () => {} });
  const [a, b] = await Promise.all([aliases.refresh(api), aliases.refresh(api)]);
  assert.equal(a, true);
  assert.equal(b, true, 'one pull for both callers');
  assert.deepEqual(api.calls, [['list', 100, 1], ['list', 100, 2]]);
  assert.equal(aliases.snapshot().aliases.length, 101);
  assert.deepEqual(aliases.snapshot('42'), { aliases: [{ user_id: '42', alias: 'Hà' }], update_time: 1766044800000, fetched_at: T0, complete: true });
  assert.deepEqual(aliases.snapshot('9').aliases, []);
  now += 30_000;
  assert.equal(await aliases.refresh(api, { force: true }), false, 'debounced');
  now += 31_000;
  assert.equal(await aliases.refresh(api), false, 'not stale yet');
  assert.equal(await aliases.refresh(api, { force: true }), true);
  api.getAliasList = async () => {
    throw new Error('boom');
  };
  now += 16 * 60_000;
  assert.equal(await aliases.refresh(api), false);
  assert.equal(aliases.snapshot().aliases.length, 101, 'a failure keeps the last list');
  api.getAliasList = async () => ({ items: [], updateTime: '' });
  now += 60_000;
  assert.equal(await aliases.refresh(api, { force: true }), false, 'backing off after a failure');
  now += 5 * 60_000;
  assert.equal(await aliases.refresh(api), true);
  assert.equal(aliases.snapshot().update_time, null);
  assert.equal(await aliases.refresh({}), false, 'an older zca-js without the call');
});

test('Aliases: the 15-minute tick pulls even when the last pull ended just under 15 minutes ago', async (t) => {
  t.mock.timers.enable({ apis: ['setInterval'] });
  let now = T0;
  const api = aliasApi();
  const pulls = [];
  const list = api.getAliasList;
  api.getAliasList = async (count, page) => {
    pulls.push(now);
    now += 2_000; // the pull takes two seconds: fetchedAt is set when it ends
    return list(count, page);
  };
  const aliases = new Aliases({ now: () => now });
  aliases.start(() => api);
  await aliases.inflight;
  assert.equal(pulls.length, 1);
  assert.equal(aliases.fetchedAt, T0 + 2_000);
  now = T0 + 15 * 60_000; // the tick: 14 min 58 s after the last pull ended
  t.mock.timers.tick(15 * 60_000);
  await aliases.inflight;
  assert.equal(pulls.length, 2, 'the scheduled pull is not skipped');
  now = T0 + 30 * 60_000;
  t.mock.timers.tick(15 * 60_000);
  await aliases.inflight;
  assert.equal(pulls.length, 3);
  // A failure still backs off the tick.
  api.getAliasList = async () => {
    throw new Error('boom');
  };
  now = T0 + 45 * 60_000;
  t.mock.timers.tick(15 * 60_000);
  await aliases.inflight;
  assert.equal(aliases.failedAt, now);
  aliases.stop();
});

test('Aliases: pages are read a moment apart; a list cut at 50 pages is not complete', async () => {
  const full = (n) => Array.from({ length: 100 }, (_, i) => ({ userId: String(n * 1000 + i), alias: `A${i}` }));
  const gaps = [];
  const api = aliasApi(Array.from({ length: 60 }, (_, i) => full(i + 1)));
  const aliases = new Aliases({ now: () => T0, sleep: async (ms) => gaps.push(ms) });
  assert.equal(await aliases.refresh(api), true);
  assert.equal(api.calls.length, 50, 'at most 50 pages');
  assert.equal(gaps.length, 49, 'a pause before each page after the first');
  assert.ok(gaps.every((ms) => ms >= 300));
  assert.equal(aliases.snapshot().complete, false);
  const short = aliasApi([full(1), [{ userId: '42', alias: 'Hà' }]]);
  const whole = new Aliases({ now: () => T0, sleep: async () => {} });
  await whole.refresh(short);
  assert.equal(whole.snapshot().complete, true);
  assert.equal(whole.snapshot('42').complete, true);
});

async function bridge(api) {
  const b = new Bridge({
    store: new CredentialStore(await mkdtemp(join(tmpdir(), 'za-')), SECRET),
    eve: { async event() { return 200; } },
    limiter: new SendLimiter({ minIntervalMs: 0, jitterMs: 0, sleep: async () => {} }),
    now: () => T0,
    chat: false,
  });
  b.attach(api);
  return b;
}

test('bridge: setAlias changes or removes through the limiter, not for non-friends', async () => {
  const api = aliasApi();
  const b = await bridge(api);
  let paced = 0;
  const schedule = b.limiter.schedule.bind(b.limiter);
  b.limiter.schedule = (task, opts) => {
    paced += 1;
    assert.deepEqual(opts, { capped: false });
    return schedule(task, opts);
  };
  await b.aliasList(); // the copy first: Zalo's list has 42
  assert.deepEqual(await b.setAlias('42', ' Chị\u0000 Hà '), { status: 'done' });
  assert.deepEqual(await b.setAlias('99', 'Người lạ'), { status: 'not_friend' });
  assert.deepEqual(await b.setAlias('42', ''), { status: 'done' });
  assert.deepEqual(await b.setAlias('43', ''), { status: 'done' }, 'nothing to remove: Zalo is not asked');
  assert.deepEqual(api.calls, [['list', 100, 1], ['change', 'Chị Hà', '42'], ['remove', '42']]);
  assert.equal(paced, 2);
  assert.deepEqual((await b.aliasList('42')).aliases, [], 'a removed alias is gone from the copy');
  const zaloError = (message, code) => Object.assign(new Error(message), { name: 'ZcaApiError', code: code ?? null });
  api.changeFriendAlias = async () => {
    throw zaloError('Bạn không có quyền đổi tên gợi nhớ', 114);
  };
  await assert.rejects(b.setAlias('43', 'Nam'), { code: 'not_allowed' }, 'Zalo said no: refused');
  for (const failure of [
    Object.assign(new Error('fetch failed'), { code: 'ECONNRESET' }), // the network
    zaloError('Request failed with status code 502'), // no code from Zalo
    zaloError('Too many requests, try again later', 221), // a rate limit
    zaloError('Session expired', -1), // an expired session
    zaloError('Unknown error', 500), // not saying why: tried again, never "refused" for good
  ]) {
    api.changeFriendAlias = async () => {
      throw failure;
    };
    await assert.rejects(b.setAlias('43', 'Nam'), { code: 'retry_later' }, failure.message);
  }
  await assert.rejects(b.setAlias('abc', 'x'), { code: 'invalid_text' });
  b.api = null;
  await assert.rejects(b.setAlias('42', 'x'), { code: 'not_logged_in' });
  await assert.rejects(b.aliasList(), { code: 'not_logged_in' });
});

test('bridge: the alias pull starts when connected and stops at logout', async () => {
  const api = aliasApi();
  const b = await bridge(api);
  await b.onConnected(api);
  assert.ok(b.aliases.timer, 'pulling every 15 minutes');
  await b.aliases.inflight;
  assert.deepEqual((await b.aliasList('42')).aliases, [{ user_id: '42', alias: 'Chị Hà VIP' }]);
  assert.equal(api.calls.filter((c) => c[0] === 'list').length, 1, 'a fresh copy is not pulled again');
  b.forget();
  assert.equal(b.aliases.timer, null);
  assert.equal(b.aliases.snapshot().aliases.length, 0);
});

test('server: signed /accounts/aliases and /accounts/alias', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'zas-'));
  await new CredentialStore(dir, SECRET).save({ imei: 'i', cookie: [], userAgent: 'ua' });
  const api = aliasApi();
  const accounts = new AccountManager({
    dir,
    secret: SECRET,
    createZalo: () => ({ login: async () => api }),
    eve: { async event() { return 200; } },
    limiterFor: () => new SendLimiter({ minIntervalMs: 0, jitterMs: 0, sleep: async () => {} }),
  });
  await accounts.load();
  await accounts.start();
  const [acc] = accounts.list().accounts;
  const server = buildServer({ accounts, secret: SECRET });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  const call = async (path, payload) => {
    const body = Buffer.from(JSON.stringify({ ...payload, op: path }));
    const res = await fetch(`http://127.0.0.1:${port}${path}`, { method: 'POST', headers: signedHeaders(SECRET, body), body });
    return [res.status, await res.json()];
  };
  try {
    const [s1, one] = await call('/accounts/aliases', { id: acc.id, user_id: '42', refresh: true });
    assert.equal(s1, 200);
    assert.deepEqual(one.aliases, [{ user_id: '42', alias: 'Chị Hà VIP' }]);
    assert.equal(one.update_time, 1766044800000);
    const [s2, set] = await call('/accounts/alias', { id: acc.id, user_id: '43', alias: 'Anh Nam' });
    assert.equal(s2, 200);
    assert.deepEqual(set, { status: 'done' });
    assert.equal((await call('/accounts/alias', { id: acc.id, user_id: 'x', alias: 'a' }))[0], 400);
    const unsigned = await fetch(`http://127.0.0.1:${port}/accounts/alias`, { method: 'POST', body: '{}' });
    assert.equal(unsigned.status, 401);
    await unsigned.text();
  } finally {
    server.close();
    await accounts.stop?.();
  }
});

test('Aliases: a reply without a list is a failure and keeps the last copy', async () => {
  const api = { getAliasList: async () => ({ items: [{ userId: '1', alias: 'Lan' }], updateTime: '' }) };
  let now = T0;
  const aliases = new Aliases({ now: () => now, sleep: async () => {} });
  assert.equal(await aliases.refresh(api), true);
  api.getAliasList = async () => ({});
  now += 16 * 60_000;
  assert.equal(await aliases.refresh(api), false);
  assert.deepEqual(aliases.snapshot().aliases, [{ user_id: '1', alias: 'Lan' }]);
});
