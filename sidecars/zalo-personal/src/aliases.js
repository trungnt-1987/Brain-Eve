// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Friend aliases ("tên gợi nhớ", v0.1.16): the name the owner gave a friend on Zalo. Eve shows
// it as the customer's name and the owner can change it from Eve's Hội thoại. The list is pulled
// from Zalo every 15 minutes per logged-in account and kept here; Eve reads the copy (cheap).
// An explicit refresh (a conversation opened in Eve) pulls again at most once a minute; a
// failure backs off for 5 minutes, so a broken call never turns into a Zalo call per request.
import { log } from './log.js';

export const ALIAS_MAX = 60;
const PAGE = 100;
const MAX_PAGES = 50;
const EVERY_MS = 15 * 60_000;
const MIN_MS = 60_000;
const RETRY_MS = 5 * 60_000;

/** An alias as Eve and Zalo get it: no control or format characters (the joiners emoji and some
 * scripts need are kept), one line, at most 60 characters. */
export function cleanAlias(value) {
  return String(value ?? '')
    .normalize('NFC')
    .replace(/[\p{Cc}\u2028\u2029]/gu, ' ')
    .replace(/(?![\u200c\u200d])[\p{Cf}\p{Co}\p{Cs}]/gu, '') // bidi overrides, zero-width tricks
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, ALIAS_MAX);
}

/** Zalo's updateTime (a string) as epoch ms, or null. Seconds are turned into ms. */
export function stampOf(value) {
  const n = Number(String(value ?? '').trim());
  if (!Number.isFinite(n) || n <= 0) return null;
  return n < 1e11 ? Math.round(n * 1000) : Math.round(n);
}

export class Aliases {
  constructor({ now = Date.now, everyMs = EVERY_MS, minMs = MIN_MS, retryMs = RETRY_MS } = {}) {
    this.now = now;
    this.everyMs = everyMs;
    this.minMs = minMs;
    this.retryMs = retryMs;
    this.known = new Map(); // user id -> alias
    this.updateTime = null;
    this.fetchedAt = null;
    this.failedAt = null;
    this.inflight = null;
    this.timer = null;
  }

  clear() {
    this.stop();
    this.known.clear();
    this.updateTime = null;
    this.fetchedAt = null;
    this.failedAt = null;
  }

  /** Pull every 15 minutes while the account is logged in (``getApi`` gives null otherwise). */
  start(getApi) {
    this.stop();
    void this.refresh(getApi());
    this.timer = setInterval(() => {
      const api = getApi();
      if (api) void this.refresh(api);
    }, this.everyMs);
    this.timer.unref?.();
  }

  stop() {
    clearInterval(this.timer);
    this.timer = null;
  }

  /** What is known: every alias, or one person's. */
  snapshot(userId = null) {
    const rows = userId === null ? [...this.known] : this.known.has(userId) ? [[userId, this.known.get(userId)]] : [];
    return {
      aliases: rows.map(([user_id, alias]) => ({ user_id, alias })),
      update_time: this.updateTime,
      fetched_at: this.fetchedAt,
    };
  }

  /** Pull the list from Zalo when it is older than 15 minutes (``force``: older than a minute).
   * Resolves true when a new list came; never rejects. */
  async refresh(api, { force = false } = {}) {
    if (typeof api?.getAliasList !== 'function') return false;
    if (this.inflight) return this.inflight;
    const now = this.now();
    if (this.fetchedAt !== null && now - this.fetchedAt < (force ? this.minMs : this.everyMs)) return false;
    if (this.failedAt !== null && now - this.failedAt < this.retryMs) return false;
    this.inflight = this.pull(api).finally(() => {
      this.inflight = null;
    });
    return this.inflight;
  }

  async pull(api) {
    try {
      const found = new Map();
      let updateTime = null;
      for (let page = 1; page <= MAX_PAGES; page += 1) {
        const reply = await api.getAliasList(PAGE, page);
        if (page === 1) updateTime = stampOf(reply?.updateTime);
        const items = Array.isArray(reply?.items) ? reply.items : [];
        for (const item of items) {
          const id = String(item?.userId ?? '');
          const alias = cleanAlias(item?.alias);
          if (/^[0-9]{1,40}$/.test(id) && alias) found.set(id, alias);
        }
        if (items.length < PAGE) break;
      }
      this.known = found;
      this.updateTime = updateTime;
      this.fetchedAt = this.now();
      this.failedAt = null;
      return true;
    } catch (error) {
      this.failedAt = this.now();
      log('warning', 'alias list failed', { error: error?.code ?? error?.name });
      return false;
    }
  }

  /** Our own change went through on Zalo: keep the copy in step without a pull. */
  note(userId, alias) {
    if (alias) this.known.set(userId, alias);
    else this.known.delete(userId);
  }
}
