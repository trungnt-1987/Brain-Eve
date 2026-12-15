// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The picture address of a Zalo chat (v0.1.5): a group's photo (getGroupInfo) or a person's
// avatar (getAvatarUrlProfile). Asked from Zalo once per chat, remembered for a while, with a
// timeout and a back-off after a failure, so a broken lookup cannot turn into a Zalo call per
// message (the same care as the group names). The picture itself is fetched by media.js, which
// only goes to Zalo's own hosts.
import { log } from './log.js';

const TIMEOUT_MS = 12_000;
const RETRY_MS = 10 * 60_000;
const KEEP_MS = 6 * 60 * 60_000;
const CACHE_MAX = 2000;
const SIZE = 120;

export class Avatars {
  constructor({ now = Date.now, timeoutMs = TIMEOUT_MS, retryMs = RETRY_MS, keepMs = KEEP_MS, profiles = null } = {}) {
    this.now = now;
    this.profiles = profiles; // UserProfiles: a second way to the same address (v0.1.6)
    this.timeoutMs = timeoutMs;
    this.retryMs = retryMs;
    this.keepMs = keepMs;
    this.urls = new Map(); // "user:12" -> { url, at }
    this.inflight = new Map();
    this.failedAt = new Map();
  }

  clear() {
    this.urls.clear();
    this.failedAt.clear();
  }

  /** The picture address of a chat: from memory, else from Zalo. Resolves to null when there is
   * none (no api, a failure, a timeout, a chat without a picture); never rejects. */
  async ensure(api, threadId, type) {
    const id = String(threadId ?? '');
    const kind = type === 'group' ? 'group' : 'user';
    if (!id) return null;
    const key = `${kind}:${id}`;
    const known = this.urls.get(key);
    if (known && this.now() - known.at < this.keepMs) return known.url;
    const pending = this.inflight.get(key);
    if (pending) return pending;
    const failed = this.failedAt.get(key);
    if (failed !== undefined && this.now() - failed < this.retryMs) return null;
    let timer;
    const lookup = Promise.race([
      Promise.resolve().then(() => this.ask(api, id, kind)),
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('timeout')), this.timeoutMs);
      }),
    ])
      .then((url) => {
        if (!url) throw new Error('no picture');
        this.urls.delete(key);
        this.urls.set(key, { url, at: this.now() });
        this.failedAt.delete(key);
        while (this.urls.size > CACHE_MAX) this.urls.delete(this.urls.keys().next().value);
        return url;
      })
      .catch((error) => {
        this.failedAt.set(key, this.now());
        log('warning', 'avatar lookup failed', { thread: id, kind, error: String(error?.message ?? error) });
        return null;
      })
      .finally(() => {
        clearTimeout(timer);
        this.inflight.delete(key);
      });
    this.inflight.set(key, lookup);
    return lookup;
  }

  async ask(api, id, kind) {
    if (kind === 'group') {
      if (typeof api?.getGroupInfo !== 'function') return null;
      const info = (await api.getGroupInfo(id))?.gridInfoMap?.[id];
      return clean(info?.avt) || clean(info?.fullAvt);
    }
    // A person: getUserInfo gives the name and the avatar in one call (and also for people who
    // are not friends); getAvatarUrlProfile is the second way. A reply is read in the shapes
    // Zalo has used (the id as key, or wrapped in "data").
    const profile = await this.profiles?.ensure(api, id);
    if (clean(profile?.avatar)) return clean(profile.avatar);
    if (typeof api?.getAvatarUrlProfile !== 'function') return null;
    const got = await api.getAvatarUrlProfile([id], SIZE);
    const entry = got?.[id] ?? got?.data?.[id] ?? got?.[`${id}_0`] ?? (typeof got?.avatar === 'string' ? got : null);
    return clean(entry?.avatar);
  }
}

function clean(value) {
  const text = String(value ?? '').trim();
  return text.length > 0 && text.length <= 2000 ? text : null;
}
