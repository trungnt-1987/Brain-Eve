// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Group names for the messages of a group. Zalo's message event carries the group id but not its
// name, so a chat list built from the messages alone showed the bare id. The name is asked from
// Zalo once per group (getGroupInfo), remembered, and renewed when a group event carries a new
// one. Like ma_nguon-mau (thread-name-cache): one lookup per group at a time, a timeout, and a
// back-off after a failure so a broken group cannot turn every message into a Zalo call.
import { log } from './log.js';

const NAME_MAX = 200;
const TIMEOUT_MS = 4000;
const RETRY_MS = 10 * 60_000;
const CACHE_MAX = 2000;

export class GroupNames {
  constructor({ now = Date.now, timeoutMs = TIMEOUT_MS, retryMs = RETRY_MS } = {}) {
    this.now = now;
    this.timeoutMs = timeoutMs;
    this.retryMs = retryMs;
    this.names = new Map(); // group id -> name
    this.inflight = new Map(); // group id -> Promise<string | null>
    this.failedAt = new Map(); // group id -> time of the last failed lookup
  }

  clear() {
    this.names.clear();
    this.failedAt.clear();
  }

  /** The name already known, or null. */
  get(groupId) {
    return this.names.get(String(groupId)) ?? null;
  }

  /** A name seen in a live event (a rename, a join...). An empty name changes nothing. */
  note(groupId, name) {
    const text = String(name ?? '').trim().slice(0, NAME_MAX);
    const key = String(groupId ?? '');
    if (!key || !text) return;
    this.names.delete(key); // re-inserted last: the map stays in least-recently-set order
    this.names.set(key, text);
    this.failedAt.delete(key);
    while (this.names.size > CACHE_MAX) this.names.delete(this.names.keys().next().value);
  }

  /** The group's name: from memory, else from Zalo. Resolves to null when unknown (no api, a
   * failure, a timeout, a group without a name); never rejects. */
  async ensure(api, groupId) {
    const key = String(groupId ?? '');
    if (!key) return null;
    const known = this.names.get(key);
    if (known) return known;
    if (typeof api?.getGroupInfo !== 'function') return null;
    const pending = this.inflight.get(key);
    if (pending) return pending;
    const failed = this.failedAt.get(key);
    if (failed !== undefined && this.now() - failed < this.retryMs) return null;
    let timer;
    const lookup = Promise.race([
      Promise.resolve().then(() => api.getGroupInfo(key)),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('timeout')), this.timeoutMs);
      }),
    ])
      .then((info) => {
        const name = String(info?.gridInfoMap?.[key]?.name ?? '').trim();
        if (!name) throw new Error('no name in the reply');
        this.note(key, name);
        return this.names.get(key) ?? null;
      })
      .catch((error) => {
        this.failedAt.set(key, this.now());
        log('warning', 'group name lookup failed', { group: key, error: String(error?.message ?? error) });
        return null;
      })
      .finally(() => {
        clearTimeout(timer);
        this.inflight.delete(key);
      });
    this.inflight.set(key, lookup);
    return lookup;
  }
}
