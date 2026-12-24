// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readFile, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import { adoptLegacy } from '../src/legacy.js';

async function folders() {
  const root = await mkdtemp(join(tmpdir(), 'zalo-legacy-'));
  const data = join(root, 'data');
  const legacy = join(root, 'legacy');
  await mkdir(data);
  await mkdir(legacy);
  return { data, legacy };
}

test('an empty data volume takes the logins of the old folder, once', async () => {
  const { data, legacy } = await folders();
  await mkdir(join(legacy, 'accounts', 'a1'), { recursive: true });
  await writeFile(join(legacy, 'accounts', 'a1', 'session.enc'), 'x', { mode: 0o600 });
  assert.equal(await adoptLegacy(data, legacy), true);
  assert.equal(await readFile(join(data, 'accounts', 'a1', 'session.enc'), 'utf8'), 'x');
  if (process.platform !== 'win32') assert.equal((await stat(join(data, 'accounts', 'a1', 'session.enc'))).mode & 0o777, 0o600); // Windows: the folder's own permissions
  await writeFile(join(legacy, 'accounts', 'a1', 'session.enc'), 'newer');
  assert.equal(await adoptLegacy(data, legacy), false);
  assert.equal(await readFile(join(data, 'accounts', 'a1', 'session.enc'), 'utf8'), 'x');
});

test('nothing to copy: no old folder, an empty one, or the same folder', async () => {
  const { data, legacy } = await folders();
  assert.equal(await adoptLegacy(data, join(legacy, 'missing')), false);
  assert.equal(await adoptLegacy(data, legacy), false);
  await writeFile(join(data, 'store.enc'), 'y');
  assert.equal(await adoptLegacy(data, data), false);
});
