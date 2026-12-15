// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// v0.1.5: the small picture of a chat (a group's photo, a person's avatar) for Eve's chat list.
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import { Avatars } from '../src/avatars.js';
import { Bridge, SidecarError } from '../src/bridge.js';
import { SendLimiter } from '../src/limiter.js';
import { CredentialStore } from '../src/store.js';

const SECRET = 'y'.repeat(40);
const T0 = Date.parse('2026-12-14T08:00:00Z');
const GROUP_URL = 'https://s120-ava-grp-talk.zadn.vn/a/b/c.jpg';
const USER_URL = 'https://s120-ava-talk.zadn.vn/a/b/d.jpg';

function zalo() {
  const a = { calls: [] };
  a.getGroupInfo = async (id) => (a.calls.push(['group', id]), { gridInfoMap: { [id]: { name: 'N', avt: GROUP_URL, fullAvt: 'https://x.zadn.vn/full.jpg' } } });
  a.getAvatarUrlProfile = async (ids, size) => (a.calls.push(['user', ids, size]), { [ids[0]]: { avatar: USER_URL } });
  return a;
}

test('Avatars: a group gives its small photo, a person the avatar, each asked once', async () => {
  const api = zalo();
  const avatars = new Avatars();
  assert.equal(await avatars.ensure(api, '900', 'group'), GROUP_URL);
  assert.equal(await avatars.ensure(api, '900', 'group'), GROUP_URL);
  const both = await Promise.all([avatars.ensure(api, '42', 'user'), avatars.ensure(api, '42', 'user')]);
  assert.deepEqual(both, [USER_URL, USER_URL]);
  assert.deepEqual(api.calls, [['group', '900'], ['user', ['42'], 120]]);
});

test('Avatars: no picture or a failure gives null and backs off; the address is renewed later', async () => {
  let now = T0;
  let fail = true;
  const api = {
    getAvatarUrlProfile: async (ids) => {
      if (fail) throw new Error('boom');
      return { [ids[0]]: { avatar: USER_URL } };
    },
  };
  const avatars = new Avatars({ now: () => now, retryMs: 60_000, keepMs: 1000 });
  assert.equal(await avatars.ensure(api, '5', 'user'), null);
  fail = false;
  assert.equal(await avatars.ensure(api, '5', 'user'), null, 'backing off');
  now += 61_000;
  assert.equal(await avatars.ensure(api, '5', 'user'), USER_URL);
  assert.equal(await avatars.ensure({}, '6', 'user'), null, 'no such call on this api');
});

async function bridgeWith(fetch) {
  const bridge = new Bridge({
    store: new CredentialStore(await mkdtemp(join(tmpdir(), 'zav-')), SECRET),
    eve: { async event() { return 200; } },
    limiter: new SendLimiter({ minIntervalMs: 0, jitterMs: 0, sleep: async () => {} }),
    now: () => T0,
    chat: false,
    history: null,
    syncLog: null,
    onFeed: () => {},
    replayTimeoutMs: 50,
    fetch,
  });
  const api = zalo();
  api.listener = new EventEmitter();
  api.listener.start = () => {};
  api.listener.stop = () => {};
  bridge.attach(api);
  return { bridge, api };
}

test('bridge.avatar: gives the picture as base64, at most 300 KB', async () => {
  const seen = [];
  const { bridge } = await bridgeWith(async (url, opts) => (seen.push([url, opts.maxBytes]), { data: Buffer.from('JPEGDATA'), content_type: 'image/jpeg; charset=x', size: 8 }));
  const out = await bridge.avatar('900', 'group');
  assert.deepEqual(out, { content_type: 'image/jpeg', size: 8, data: Buffer.from('JPEGDATA').toString('base64') });
  assert.deepEqual(seen, [[GROUP_URL, 300 * 1024]]);
});

test('bridge.avatar: something that is not an image is refused; a chat without picture is not_found', async () => {
  const { bridge } = await bridgeWith(async () => ({ data: Buffer.from('<html>'), content_type: 'text/html', size: 6 }));
  await assert.rejects(bridge.avatar('42', 'user'), (e) => e instanceof SidecarError && e.code === 'media_unavailable');
  const none = await bridgeWith(async () => ({}));
  none.api.getAvatarUrlProfile = async () => ({});
  await assert.rejects(none.bridge.avatar('43', 'user'), (e) => e instanceof SidecarError && e.code === 'not_found');
});

test('bridge.profile (v0.1.6): a friend is named from the list, anybody else from the profile', async () => {
  const { bridge, api } = await bridgeWith(async () => ({}));
  api.getAllFriends = async () => [{ userId: '11', displayName: 'Bạn Thân' }];
  api.getUserInfo = async (id) => ({ changed_profiles: { [id]: { displayName: 'Người Lạ' } } });
  assert.deepEqual(await bridge.profile('11'), { name: 'Bạn Thân' });
  assert.deepEqual(await bridge.profile('22'), { name: 'Người Lạ' });
  api.getUserInfo = async () => { throw new Error('no'); };
  assert.deepEqual(await bridge.profile('33'), { name: '' });
});
