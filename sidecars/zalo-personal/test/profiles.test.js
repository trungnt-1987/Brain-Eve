// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// v0.1.6: a person's name and avatar from Zalo's profile, for the chats that showed only an id.
import assert from 'node:assert/strict';
import { test } from 'node:test';

import { Avatars } from '../src/avatars.js';
import { UserProfiles } from '../src/profiles.js';

const URL1 = 'https://s120-ava-talk.zadn.vn/a/b/p.jpg';
const T0 = Date.parse('2026-12-15T08:00:00Z');

test('UserProfiles: name and avatar, asked once, read from the shapes Zalo has used', async () => {
  const calls = [];
  const api = {
    getUserInfo: async (id, size) => (
      calls.push([id, size]),
      { changed_profiles: { [`${id}_0`]: { userId: id, displayName: '  Lan   Anh ', zaloName: 'z', avatar: URL1 } } }
    ),
  };
  const profiles = new UserProfiles();
  const both = await Promise.all([profiles.ensure(api, '42'), profiles.ensure(api, '42')]);
  assert.equal(both[0].name, 'Lan Anh');
  assert.equal(both[0].avatar, URL1);
  await profiles.ensure(api, '42');
  assert.deepEqual(calls, [['42', 120]]);
  const plain = { getUserInfo: async (id) => ({ changed_profiles: { [id]: { zaloName: 'Nam' } } }) };
  assert.deepEqual(await new UserProfiles().ensure(plain, '7').then(({ name, avatar }) => ({ name, avatar })), { name: 'Nam', avatar: '' });
});

test('UserProfiles: a failure, an empty reply or no such call gives null and backs off', async () => {
  let now = T0;
  let fail = true;
  const api = { getUserInfo: async (id) => { if (fail) throw new Error('boom'); return { changed_profiles: { [id]: { displayName: 'X' } } }; } };
  const profiles = new UserProfiles({ now: () => now, retryMs: 60_000 });
  assert.equal(await profiles.ensure(api, '5'), null);
  fail = false;
  assert.equal(await profiles.ensure(api, '5'), null, 'backing off');
  now += 61_000;
  assert.equal((await profiles.ensure(api, '5')).name, 'X');
  assert.equal(await profiles.ensure({}, '6'), null);
  assert.equal(await new UserProfiles().ensure({ getUserInfo: async () => ({}) }, '8'), null);
});

test('Avatars: a person without getAvatarUrlProfile data still gets the address from the profile', async () => {
  const api = {
    getUserInfo: async (id) => ({ changed_profiles: { [id]: { displayName: 'A', avatar: URL1 } } }),
    getAvatarUrlProfile: async () => { throw new Error('should not be needed'); },
  };
  const avatars = new Avatars({ profiles: new UserProfiles() });
  assert.equal(await avatars.ensure(api, '9', 'user'), URL1);
});

test('Avatars: when the profile has none, getAvatarUrlProfile is read in either reply shape', async () => {
  const noProfile = { getUserInfo: async () => ({ changed_profiles: {} }) };
  const wrapped = { ...noProfile, getAvatarUrlProfile: async (ids) => ({ data: { [ids[0]]: { avatar: URL1 } } }) };
  assert.equal(await new Avatars({ profiles: new UserProfiles() }).ensure(wrapped, '3', 'user'), URL1);
  const plain = { ...noProfile, getAvatarUrlProfile: async (ids) => ({ [ids[0]]: { avatar: URL1 } }) };
  assert.equal(await new Avatars({ profiles: new UserProfiles() }).ensure(plain, '4', 'user'), URL1);
});
