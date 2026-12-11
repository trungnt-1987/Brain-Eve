// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Zero-setup link with Eve (v0.1.0): link.json written by eve-server, read by the sidecar.
import assert from 'node:assert/strict';
import { mkdtemp, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import { EveClient } from '../src/eve-client.js';
import { readLink } from '../src/link.js';

const SECRET = 'a'.repeat(64);
const PATH = '/webhooks/b/ab12cd34/ch/zalo_personal/AbC-dEf_0123456789abcdefghij';

async function linkFile(content) {
  const dir = await mkdtemp(join(tmpdir(), 'eve-link-'));
  const file = join(dir, 'link.json');
  if (content !== undefined) await writeFile(file, content);
  return file;
}

test('readLink: missing, broken or invalid link means "not linked yet"', async () => {
  assert.equal(readLink(await linkFile()), null);
  assert.equal(readLink(await linkFile('{not json')), null);
  assert.equal(readLink(await linkFile('[]')), null);
  assert.equal(readLink(await linkFile(JSON.stringify({ secret: 'short', webhook_path: PATH }))), null);
  assert.equal(readLink(await linkFile(JSON.stringify({ secret: `${'a'.repeat(40)} b`, webhook_path: PATH }))), null);
  assert.equal(readLink(await linkFile(JSON.stringify({ secret: SECRET, webhook_path: '/api/x' }))), null);
  assert.equal(
    readLink(await linkFile(JSON.stringify({ secret: SECRET, webhook_path: '/webhooks/b/AB/ch/zalo_personal/xxxxxxxxxx' }))),
    null,
  );
});

test('readLink: a valid link gives the secret and the webhook path', async () => {
  const file = await linkFile(JSON.stringify({ schema: 1, secret: SECRET, webhook_path: PATH }));
  assert.deepEqual(readLink(file), { secret: SECRET, webhookPath: PATH });
  // The Brain made from v0.0.x data has no Brain id in its path.
  const old = '/webhooks/ch/zalo_personal/AbC-dEf_0123456789';
  assert.equal(readLink(await linkFile(JSON.stringify({ secret: SECRET, webhook_path: old }))).webhookPath, old);
});

test('EveClient.setPath follows a new path and refuses a foreign one', () => {
  const client = new EveClient({ baseUrl: 'http://eve-server:8000', webhookPath: PATH, secret: SECRET });
  const next = '/webhooks/b/zz99yy88/ch/zalo_personal/newtoken123';
  client.setPath(next);
  assert.equal(client.url.pathname, next);
  assert.throws(() => client.setPath('/api/admin'));
  assert.equal(client.url.pathname, next);
});
