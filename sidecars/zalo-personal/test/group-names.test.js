// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// v0.1.5: a group's messages carry its name, so the chat list shows it and not the group id.
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import { Bridge, ThreadType } from '../src/bridge.js';
import { GroupNames } from '../src/group-names.js';
import { SendLimiter } from '../src/limiter.js';
import { CredentialStore } from '../src/store.js';

const SECRET = 'y'.repeat(40);
const T0 = Date.parse('2026-12-14T08:00:00Z');

const infoOf = (names) => async (id) => ({ gridInfoMap: names[id] ? { [id]: { name: names[id] } } : {} });

test('GroupNames: one lookup per group, then from memory', async () => {
  let calls = 0;
  const api = { getGroupInfo: async (id) => (calls++, infoOf({ 900: 'Khách VIP' })(id)) };
  const names = new GroupNames();
  const both = await Promise.all([names.ensure(api, '900'), names.ensure(api, '900')]);
  assert.deepEqual(both, ['Khách VIP', 'Khách VIP']);
  assert.equal(await names.ensure(api, '900'), 'Khách VIP');
  assert.equal(calls, 1, 'a burst of messages asks Zalo once');
});

test('GroupNames: a failure or an empty name backs off for 10 minutes, then asks again', async () => {
  let now = T0;
  let calls = 0;
  let reply = async () => {
    calls++;
    throw new Error('boom');
  };
  const api = { getGroupInfo: (id) => reply(id) };
  const names = new GroupNames({ now: () => now });
  assert.equal(await names.ensure(api, '7'), null);
  assert.equal(await names.ensure(api, '7'), null);
  assert.equal(calls, 1, 'no second call during the back-off');
  now += 11 * 60_000;
  reply = async (id) => (calls++, infoOf({ 7: 'Nhóm 7' })(id));
  assert.equal(await names.ensure(api, '7'), 'Nhóm 7');
  assert.equal(calls, 2);
  assert.equal(await new GroupNames().ensure({}, '7'), null, 'no api: unknown, never throws');
});

test('GroupNames: a timeout gives null, a rename in an event replaces the name', async () => {
  const slow = { getGroupInfo: () => new Promise(() => {}) };
  const names = new GroupNames({ timeoutMs: 10 });
  assert.equal(await names.ensure(slow, '5'), null);
  names.note('5', '  Tên mới ');
  assert.equal(names.get('5'), 'Tên mới');
  names.note('5', '');
  assert.equal(names.get('5'), 'Tên mới', 'an empty name changes nothing');
  names.note('5', 'Đổi tên');
  assert.equal(await names.ensure(slow, '5'), 'Đổi tên');
});

async function bridgeWith() {
  const bridge = new Bridge({
    store: new CredentialStore(await mkdtemp(join(tmpdir(), 'zg-')), SECRET),
    eve: { async event() { return 200; } },
    limiter: new SendLimiter({ minIntervalMs: 0, jitterMs: 0, sleep: async () => {} }),
    now: () => T0,
    chat: false,
    history: null,
    syncLog: null,
    onFeed: () => {},
    replayTimeoutMs: 50,
  });
  return bridge;
}

function api(names) {
  const a = { listener: new EventEmitter(), asked: [] };
  a.listener.start = () => {};
  a.listener.stop = () => {};
  a.getGroupInfo = async (id) => (a.asked.push(id), infoOf(names)(id));
  return a;
}

function groupMessage(threadId, msgId, content) {
  return { type: ThreadType.Group, threadId, isSelf: false, data: { msgId, uidFrom: '55', dName: 'Lan', content, ts: String(T0), msgType: 'webchat' } };
}

test('bridge: a group message is kept with the group name; a private one is not asked', async () => {
  const bridge = await bridgeWith();
  const zalo = api({ 900: 'Hội chợ Đà Nẵng' });
  bridge.attach(zalo);
  await bridge.onMessage(groupMessage('900', '1', 'chào cả nhà'));
  await bridge.onMessage(groupMessage('900', '2', 'còn hàng không?'));
  await bridge.onMessage({ type: ThreadType.User, threadId: '42', isSelf: false, data: { msgId: '3', uidFrom: '42', dName: 'Hà', content: 'alo', ts: String(T0), msgType: 'webchat' } });
  const group = bridge.buffer.filter((m) => m.thread_type === 'group');
  assert.deepEqual(group.map((m) => m.group_name), ['Hội chợ Đà Nẵng', 'Hội chợ Đà Nẵng']);
  assert.equal(bridge.buffer.find((m) => m.thread_type === 'user').group_name, undefined);
  assert.deepEqual(zalo.asked, ['900'], 'Zalo is asked once');
});

test('bridge: a group whose name cannot be found is still kept (the id stays)', async () => {
  const bridge = await bridgeWith();
  bridge.attach(api({}));
  await bridge.onMessage(groupMessage('901', '1', 'x'));
  assert.equal(bridge.buffer.length, 1);
  assert.equal(bridge.buffer[0].group_name, undefined);
});
