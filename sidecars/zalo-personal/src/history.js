// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Message history of one Zalo account for Eve's Zalo tools (Z7, Trung 03/12/2026: keep 30 days,
// encrypted, like javis-zalo's 30 days). One file per UTC day, one AES-256-GCM record per line,
// so a message is written once and never rewritten. The key is derived from the sidecar secret
// (its own HKDF label), so a copy of the data volume alone cannot be read. Day files older than
// the retention are deleted; removing the account deletes its folder, history included. Each
// record is bound to its account and day (GCM associated data), so it cannot be moved elsewhere.

import { createCipheriv, createDecipheriv, hkdfSync, randomBytes } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { appendFile, chmod, mkdir, readdir, rm, stat } from 'node:fs/promises';
import { createInterface } from 'node:readline';
import { join } from 'node:path';

import { log } from './log.js';
import { fold } from './normalize.js';

const DAY = /^(\d{4}-\d{2}-\d{2})\.log$/;
const DAY_MS = 86_400_000;
const TAG_LENGTH = 16;
// At most 16 MB a day per account (about 1,000 long messages): beyond that the day's messages
// stay only in memory, so a busy group cannot fill the disk (30 days: under 0.5 GB an account).
const DAY_MAX_BYTES = 16 * 1024 * 1024;

function deriveKey(secret) {
  return Buffer.from(hkdfSync('sha256', secret, 'eve-zalo-personal', 'history-v1', 32));
}

export class MessageHistory {
  /** ``days`` 0 turns history off (nothing is written to disk). */
  constructor(dir, secret, { days = 30, now = () => Date.now(), label = '' } = {}) {
    this.dir = dir;
    this.label = String(label);
    this.full = null; // the day already at DAY_MAX_BYTES (logged once)
    this.key = deriveKey(secret);
    this.days = Math.max(0, Math.min(Math.floor(Number(days) || 0), 365));
    this.now = now;
    this.chain = Promise.resolve();
  }

  get enabled() {
    return this.days > 0;
  }

  aad(day) {
    return Buffer.from(`eve-zalo-history|${this.label}|${day}`);
  }

  seal(value, day) {
    const iv = randomBytes(12);
    const cipher = createCipheriv('aes-256-gcm', this.key, iv, { authTagLength: TAG_LENGTH });
    cipher.setAAD(this.aad(day));
    const data = Buffer.concat([cipher.update(Buffer.from(JSON.stringify(value))), cipher.final()]);
    return Buffer.concat([iv, cipher.getAuthTag(), data]).toString('base64');
  }

  open(line, day) {
    try {
      const raw = Buffer.from(line, 'base64');
      if (raw.length <= 12 + TAG_LENGTH) return null;
      const decipher = createDecipheriv('aes-256-gcm', this.key, raw.subarray(0, 12), { authTagLength: TAG_LENGTH });
      decipher.setAAD(this.aad(day));
      decipher.setAuthTag(raw.subarray(12, 12 + TAG_LENGTH));
      const plain = Buffer.concat([decipher.update(raw.subarray(12 + TAG_LENGTH)), decipher.final()]);
      return JSON.parse(plain.toString('utf8'));
    } catch {
      return null; // wrong secret or a damaged line: skip it
    }
  }

  /** Write one message (writes run one after another, so lines never mix). */
  append(message) {
    if (!this.enabled) return Promise.resolve();
    const write = async () => {
      await mkdir(this.dir, { recursive: true, mode: 0o700 });
      const day = new Date(this.now()).toISOString().slice(0, 10);
      const path = join(this.dir, `${day}.log`);
      const size = await stat(path).then((info) => info.size, () => 0);
      if (size >= DAY_MAX_BYTES) {
        if (this.full !== day) log('warning', 'history day full, kept in memory only', { day });
        this.full = day;
        return;
      }
      await appendFile(path, `${this.seal(message, day)}\n`, { mode: 0o600 });
      await chmod(path, 0o600);
    };
    const result = this.chain.then(write, write);
    this.chain = result.catch((error) => log('warning', 'history write failed', { error: error?.code }));
    return this.chain;
  }

  /** Day files still inside the retention, newest first. */
  async files() {
    let names = [];
    try {
      names = await readdir(this.dir);
    } catch {
      return [];
    }
    const oldest = new Date(this.now() - this.days * DAY_MS).toISOString().slice(0, 10);
    return names
      .map((name) => DAY.exec(name)?.[1])
      .filter((day) => day && day >= oldest)
      .sort()
      .reverse();
  }

  /** Messages after ``since`` (a seq), one thread when given, at most ``limit``, newest last. */
  async read({ threadId = null, since = 0, limit = 50 } = {}) {
    return (await this.query({ threadId, since, limit })).messages;
  }

  /** Search the history (v0.0.3 3D): entries after ``since`` and before ``before`` (seqs), of
   * one thread, one sender, some kinds, one message id, a time range on the message's own time
   * (``from``/``until`` in ms) and a text fragment (accents ignored). At most ``limit`` (cap
   * ``max``), newest last; ``has_more`` says older matches remain (page back with ``before`` =
   * the first seq returned). With ``oldestFirst`` the limit keeps the oldest matches instead, and
   * ``has_more`` says newer ones remain (page on with ``since`` = the last seq returned). */
  async query({
    threadId = null,
    since = 0,
    before = null,
    limit = 50,
    max = 100,
    senderId = null,
    from = null,
    until = null,
    kinds = null,
    text = null,
    msgId = null,
    noNoise = false,
    oldestFirst = false,
  } = {}) {
    const cap = Math.max(1, Math.min(Number(limit) || 50, max));
    const after = Number(since) || 0;
    const below = before === null || before === undefined ? Infinity : Number(before) || Infinity;
    const cutoff = new Date(this.now() - this.days * DAY_MS).toISOString();
    const wanted = text ? fold(text).trim() : '';
    const kindSet = kinds && kinds.length ? new Set(kinds) : null;
    const match = (m) =>
      m.seq > after &&
      m.seq < below &&
      String(m.at) >= cutoff &&
      (!threadId || m.thread_id === String(threadId)) &&
      (!senderId || m.sender_id === String(senderId)) &&
      (!msgId || m.msg_id === String(msgId)) &&
      (!noNoise || !m.noise) &&
      (!kindSet || kindSet.has(m.kind ?? 'text')) &&
      (from === null || Date.parse(m.at) >= from) &&
      (until === null || Date.parse(m.at) <= until) &&
      (!wanted || fold(m.text).includes(wanted) || fold(m.sender_name).includes(wanted));
    const picked = [];
    let more = false;
    // Newest day first. A seq grows with write time, so a day whose last message is at or before
    // ``since`` ends the scan. Lines are streamed, keeping only the newest ``cap + 1`` matches.
    // Oldest first: from the day of ``since`` on (with an hour for a clock set back a little),
    // and no further than one match over the limit.
    let days = await this.files();
    if (oldestFirst) {
      const start = new Date(Math.min(after / 1000, this.now()) - 3_600_000).toISOString().slice(0, 10);
      days = days.filter((day) => day >= start).reverse();
    }
    for (const day of days) {
      const found = [];
      let newest = 0;
      const input = createReadStream(join(this.dir, `${day}.log`));
      try {
        const lines = createInterface({ input, crlfDelay: Infinity });
        for await (const line of lines) {
          if (!line) continue;
          const m = this.open(line, day);
          if (!m || typeof m.seq !== 'number') continue;
          newest = Math.max(newest, m.seq);
          if (!match(m)) continue;
          found.push(m);
          if (oldestFirst && picked.length + found.length > cap) break;
          if (found.length > cap + 1) found.shift();
        }
      } catch (error) {
        log('warning', 'history day not read', { day, error: error?.code });
        continue;
      } finally {
        input.destroy();
      }
      if (oldestFirst) picked.push(...found);
      else picked.unshift(...found);
      if (picked.length > cap) {
        more = true;
        break;
      }
      if (!oldestFirst && newest && newest <= after) break;
    }
    return { messages: oldestFirst ? picked.slice(0, cap) : picked.slice(-cap), has_more: more };
  }

  /** The newest entry of a message id in a thread, or null. */
  async find(threadId, msgId) {
    if (!this.enabled || !msgId) return null;
    const { messages } = await this.query({ threadId, msgId, limit: 1 });
    return messages[0] ?? null;
  }

  /** Message ids written in the last ``hours``, oldest first, at most ``max`` (the newest), to
   * skip a replayed message already kept. */
  async recentIds(hours = 48, max = 50_000) {
    const ids = [];
    if (!this.enabled) return ids;
    const oldest = new Date(this.now() - hours * 3_600_000).toISOString().slice(0, 10);
    const days = (await this.files()).filter((day) => day >= oldest).reverse();
    for (const day of days) {
      try {
        const lines = createInterface({ input: createReadStream(join(this.dir, `${day}.log`)), crlfDelay: Infinity });
        for await (const line of lines) {
          const m = line ? this.open(line, day) : null;
          if (m?.msg_id) {
            ids.push(`${m.kind ?? 'text'}:${m.msg_id}`);
            if (ids.length > max * 2) ids.splice(0, ids.length - max);
          }
        }
      } catch {
        continue;
      }
    }
    return ids.slice(-max);
  }

  /** Delete day files older than the retention. */
  async prune() {
    let names = [];
    try {
      names = await readdir(this.dir);
    } catch {
      return;
    }
    const keep = new Set(await this.files());
    for (const name of names) {
      const day = DAY.exec(name)?.[1];
      if (day && !keep.has(day)) await rm(join(this.dir, name), { force: true });
    }
  }

  async clear() {
    await this.chain;
    await rm(this.dir, { recursive: true, force: true });
  }
}
