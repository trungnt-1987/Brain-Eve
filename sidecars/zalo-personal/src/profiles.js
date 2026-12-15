// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A person's name and avatar address, asked from Zalo once per person (getUserInfo), remembered
// for a while. Zalo's message event names the sender only when somebody else wrote: a chat that
// began with a message from the account itself (or whose sender sent no name) had only an id in
// Eve's chat list (v0.1.6). Like the group names: one lookup per person at a time, a timeout and
// a back-off after a failure, so a broken lookup cannot turn into a Zalo call per message.
import { log } from './log.js';

const NAME_MAX = 100;
const URL_MAX = 2000;
const TIMEOUT_MS = 6000;
const RETRY_MS = 15 * 60_000;
const KEEP_MS = 6 * 60 * 60_000;
const CACHE_MAX = 2000;
const SIZE = 120;

export class UserProfiles {
  constructor({ now = Date.now, timeoutMs = TIMEOUT_MS, retryMs = RETRY_MS, keepMs = KEEP_MS } = {}) {
    this.now = now;
    this.timeoutMs = timeoutMs;
    this.retryMs = retryMs;
    this.keepMs = keepMs;
    this.known = new Map(); // user id -> { name, avatar, at }
    this.inflight = new Map();
    this.failedAt = new Map();
  }

  clear() {
    this.known.clear();
    this.failedAt.clear();
  }

  /** { name, avatar } of a person ("" for what Zalo did not give), or null when unknown (no api,
   * a failure, a timeout, nothing in the reply); never rejects. */
  async ensure(api, userId) {
    const id = String(userId ?? '');
    if (!id || typeof api?.getUserInfo !== 'function') return null;
    const known = this.known.get(id);
    if (known && this.now() - known.at < this.keepMs) return known;
    const pending = this.inflight.get(id);
    if (pending) return pending;
    const failed = this.failedAt.get(id);
    if (failed !== undefined && this.now() - failed < this.retryMs) return null;
    let timer;
    const lookup = Promise.race([
      Promise.resolve().then(() => api.getUserInfo(id, SIZE)),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('timeout')), this.timeoutMs);
      }),
    ])
      .then((reply) => {
        const profile = pick(reply, id);
        if (!profile.name && !profile.avatar) throw new Error('nothing in the reply');
        const entry = { ...profile, at: this.now() };
        this.known.delete(id);
        this.known.set(id, entry);
        this.failedAt.delete(id);
        while (this.known.size > CACHE_MAX) this.known.delete(this.known.keys().next().value);
        return entry;
      })
      .catch((error) => {
        this.failedAt.set(id, this.now());
        log('warning', 'user profile lookup failed', { user: id, error: String(error?.message ?? error) });
        return null;
      })
      .finally(() => {
        clearTimeout(timer);
        this.inflight.delete(id);
      });
    this.inflight.set(id, lookup);
    return lookup;
  }
}

/** The person's entry in a getUserInfo reply. Zalo keys it by the bare id or by "<id>_0". */
function pick(reply, id) {
  const maps = [reply?.changed_profiles, reply?.unchanged_profiles, reply?.data?.changed_profiles];
  for (const map of maps) {
    if (!map || typeof map !== 'object') continue;
    const entry = map[id] ?? map[`${id}_0`] ?? Object.values(map).find((p) => String(p?.userId ?? '') === id);
    if (entry && typeof entry === 'object') {
      return {
        name: text(entry.displayName) || text(entry.zaloName) || text(entry.username),
        avatar: link(entry.avatar),
      };
    }
  }
  return { name: '', avatar: '' };
}

function text(value) {
  return String(value ?? '').replace(/\s+/g, ' ').trim().slice(0, NAME_MAX);
}

function link(value) {
  const t = String(value ?? '').trim();
  return t.length > 0 && t.length <= URL_MAX ? t : '';
}
