// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
// Zalo login data (cookies, imei, user agent) encrypted at rest with AES-256-GCM.
// The key is derived with HKDF from the sidecar secret, so a copy of the data volume alone
// cannot be used to log in. The file is written with mode 0600 and replaced atomically.

import { createCipheriv, createDecipheriv, hkdfSync, randomBytes } from 'node:crypto';
import { chmod, mkdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

const FILE = 'credentials.enc';
const VERSION = 1;
const TAG_LENGTH = 16;

function deriveKey(secret) {
  return Buffer.from(
    hkdfSync('sha256', secret, 'eve-zalo-personal', 'credentials-v1', 32),
  );
}

export class CredentialStore {
  constructor(dir, secret) {
    this.dir = dir;
    this.path = join(dir, FILE);
    this.key = deriveKey(secret);
  }

  async save(credentials) {
    const iv = randomBytes(12);
    const cipher = createCipheriv('aes-256-gcm', this.key, iv, { authTagLength: TAG_LENGTH });
    const plain = Buffer.from(JSON.stringify(credentials));
    const data = Buffer.concat([cipher.update(plain), cipher.final()]);
    const record = {
      v: VERSION,
      iv: iv.toString('base64'),
      tag: cipher.getAuthTag().toString('base64'),
      data: data.toString('base64'),
    };
    await mkdir(this.dir, { recursive: true, mode: 0o700 });
    const tmp = `${this.path}.tmp`;
    await writeFile(tmp, JSON.stringify(record), { mode: 0o600 });
    await chmod(tmp, 0o600);
    await rename(tmp, this.path);
  }

  /** Stored credentials, or null when there are none or they cannot be decrypted. */
  async load() {
    let raw;
    try {
      raw = await readFile(this.path, 'utf8');
    } catch {
      return null;
    }
    try {
      const record = JSON.parse(raw);
      if (record.v !== VERSION) return null;
      const tag = Buffer.from(record.tag, 'base64');
      if (tag.length !== TAG_LENGTH) return null; // never accept a truncated tag
      const decipher = createDecipheriv('aes-256-gcm', this.key, Buffer.from(record.iv, 'base64'), {
        authTagLength: TAG_LENGTH,
      });
      decipher.setAuthTag(tag);
      const plain = Buffer.concat([
        decipher.update(Buffer.from(record.data, 'base64')),
        decipher.final(),
      ]);
      return JSON.parse(plain.toString('utf8'));
    } catch {
      return null; // wrong secret or tampered file: log in again with a QR code
    }
  }

  async clear() {
    await rm(this.path, { force: true });
  }
}
