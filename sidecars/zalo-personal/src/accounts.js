// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Several Zalo accounts in one sidecar (M12a, Trung 03/12/2026, like the sample's "Zalo Agent
// MCP"): each account has its own folder with its own encrypted login, a nickname the owner
// chooses, and the Zalo name it reports. One account at most is the "chat" account: the one
// Eve's Zalo personal channel talks through. The others only serve Eve's Zalo tools.
//
// Differences from the sample, on purpose (security review of the sample, M12a):
// - the login is encrypted at rest (CredentialStore), never plain JSON;
// - the nickname the owner typed is kept; the Zalo name is stored beside it;
// - closing the dialog cancels a login that was not scanned;
// - a second login of an account already here is refused (Zalo keeps one socket per account).
// No cap on the number of accounts (Z2, Trung 03/12): each one is a separate Zalo login the
// owner scans, and the send limits are per account.

import { randomBytes } from 'node:crypto';
import { chmod, mkdir, readFile, readdir, rename, rm, stat, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

import { Bridge, SidecarError } from './bridge.js';
import { log } from './log.js';
import { MessageHistory } from './history.js';
import { CredentialStore } from './store.js';
import { SyncLog } from './synclog.js';

const REGISTRY = 'accounts.json';
// One wake-up event every 5 seconds at most, for all accounts together, so wake-ups never use up
// Eve's webhook rate limit, which the owner's own chat messages share (security review 3D, 3).
const FEED_WINDOW_MS = 5000;
const FEED_BACKOFF_MS = 10 * 60_000;
const FEED_BUSY_MS = 60_000;
const ID = /^[a-f0-9]{12}$/;

export function cleanNickname(value) {
  // Letters, digits, spaces and common punctuation; no control or markup characters.
  return String(value ?? '')
    .replace(/[\u0000-\u001f\u007f<>]/g, '')
    .trim()
    .slice(0, 60);
}

export class AccountManager {
  constructor({ dir, secret, createZalo, eve, limiterFor, now = () => Date.now(), historyDays = 30, feedWindowMs = FEED_WINDOW_MS }) {
    this.dir = dir;
    this.secret = secret;
    this.createZalo = createZalo;
    this.eve = eve;
    this.limiterFor = limiterFor;
    this.now = now;
    this.historyDays = historyDays;
    this.accounts = new Map(); // id -> { meta, bridge }
    this.saving = Promise.resolve();
    this.feeds = new Map(); // id -> Set of kinds waiting for the next wake-up
    this.feedTimer = null;
    this.feedWindowMs = feedWindowMs;
    this.feedOffUntil = 0;
  }

  /** Tell Eve that accounts have new entries (v0.0.3 3D, like the sample's live push): a
   * wake-up with the kinds and the cursor per account, never content; Eve reads through the
   * tools. Everything in a 5-second window is one event. When Eve refuses (the channel is off),
   * pushes pause for 10 minutes; when it is busy (429), for a minute. */
  feed(id, kind) {
    if (this.now() < this.feedOffUntil) return;
    let pending = this.feeds.get(id);
    if (!pending) {
      pending = new Set();
      this.feeds.set(id, pending);
    }
    pending.add(kind);
    if (this.feedTimer) return;
    this.feedTimer = setTimeout(() => this.flushFeed(), this.feedWindowMs);
    this.feedTimer.unref?.();
  }

  flushFeed() {
    this.feedTimer = null;
    const accounts = [];
    for (const [id, kinds] of this.feeds) {
      const entry = this.accounts.get(id);
      if (!entry) continue;
      accounts.push({ account: id, kinds: [...kinds].slice(0, 20), cursor: entry.bridge.seq, connected: Boolean(entry.bridge.api) });
    }
    this.feeds.clear();
    if (!accounts.length) return Promise.resolve();
    return this.eve.event({ type: 'feed', accounts: accounts.slice(0, 50) }).then(
      (status) => {
        if ([401, 403, 404].includes(status)) this.feedOffUntil = this.now() + FEED_BACKOFF_MS;
        else if (status === 429) this.feedOffUntil = this.now() + FEED_BUSY_MS;
      },
      () => undefined,
    );
  }

  get registryPath() {
    return join(this.dir, REGISTRY);
  }

  storeFor(id) {
    return new CredentialStore(join(this.dir, 'accounts', id), this.secret);
  }

  bridgeFor(meta) {
    return new Bridge({
      id: meta.id,
      chat: meta.chat,
      createZalo: this.createZalo,
      store: this.storeFor(meta.id),
      eve: this.eve,
      limiter: this.limiterFor(meta.id),
      now: this.now,
      onChange: (bridge) => this.learned(bridge),
      history: new MessageHistory(join(this.dir, 'accounts', meta.id, 'history'), this.secret, {
        days: this.historyDays,
        now: this.now,
        label: meta.id,
      }),
      syncLog: new SyncLog(join(this.dir, 'accounts', meta.id, 'sync.json'), { now: this.now }),
      onFeed: (kind) => this.feed(meta.id, kind),
    });
  }

  /** Write the list, one save after another, so two saves never mix (security review L2). */
  save() {
    const write = async () => {
      const list = [...this.accounts.values()].map(({ meta }) => meta);
      await mkdir(this.dir, { recursive: true, mode: 0o700 });
      const tmp = `${this.registryPath}.${randomBytes(4).toString('hex')}.tmp`;
      await writeFile(tmp, JSON.stringify({ v: 1, accounts: list }), { mode: 0o600 });
      await chmod(tmp, 0o600);
      await rename(tmp, this.registryPath);
    };
    const result = this.saving.then(write, write);
    this.saving = result.catch(() => undefined);
    return result;
  }

  /** Read the list; a sidecar from before M12a (one credentials.enc) becomes one chat account.
   * A list that cannot be read is kept aside and rebuilt from the account folders, so no
   * saved login is forgotten. */
  async load() {
    let list = [];
    let text = null;
    try {
      text = await readFile(this.registryPath, 'utf8');
    } catch (error) {
      if (error?.code !== 'ENOENT') throw error;
    }
    if (text !== null) {
      try {
        const data = JSON.parse(text);
        if (!Array.isArray(data?.accounts)) throw new Error('no account list');
        list = data.accounts;
      } catch {
        const aside = `${this.registryPath}.bad-${this.now()}`;
        await rename(this.registryPath, aside);
        list = await this.rebuild();
        log('warning', 'account list unreadable: kept aside and rebuilt from the folders', { accounts: list.length });
      }
    } else {
      const legacy = join(this.dir, 'credentials.enc');
      if (await exists(legacy)) {
        const id = newId();
        await mkdir(join(this.dir, 'accounts', id), { recursive: true, mode: 0o700 });
        await rename(legacy, join(this.dir, 'accounts', id, 'credentials.enc'));
        list = [{ id, nickname: '', zalo_name: '', own_id: '', chat: true }];
        log('info', 'moved the single login into accounts/', { id });
      }
    }
    for (const raw of list) {
      if (!ID.test(String(raw?.id ?? ''))) continue;
      const meta = {
        id: raw.id,
        nickname: cleanNickname(raw.nickname),
        zalo_name: String(raw.zalo_name ?? '').slice(0, 100),
        own_id: String(raw.own_id ?? '').slice(0, 40),
        chat: raw.chat === true,
      };
      this.accounts.set(meta.id, { meta, bridge: this.bridgeFor(meta) });
    }
    await this.save();
  }

  /** Accounts from their folders (names are lost; the first becomes the chat account). */
  async rebuild() {
    let names = [];
    try {
      names = await readdir(join(this.dir, 'accounts'));
    } catch {
      return [];
    }
    return names
      .filter((name) => ID.test(name))
      .sort()
      .map((id, index) => ({ id, nickname: '', zalo_name: '', own_id: '', chat: index === 0 }));
  }

  /** Delete history older than the retention, for every account. */
  async pruneHistory() {
    for (const { bridge } of this.accounts.values()) {
      await bridge.history?.prune().catch((error) => log('warning', 'history prune failed', { error: error?.code }));
    }
  }

  /** Log every saved account in again (one at a time: Zalo dislikes bursts). */
  async start() {
    for (const { bridge } of this.accounts.values()) {
      await bridge.start();
    }
  }

  entry(id) {
    const found = this.accounts.get(String(id ?? ''));
    if (!found) throw new SidecarError('not_found', 'no such account');
    return found;
  }

  view({ meta, bridge }) {
    return {
      id: meta.id,
      nickname: meta.nickname,
      zalo_name: meta.zalo_name,
      chat: meta.chat,
      state: bridge.state,
      login_running: bridge.loginRunning,
      qr: bridge.state === 'qr' ? bridge.qr : null,
      reason: bridge.reason,
      display_name: bridge.displayName,
    };
  }

  list() {
    return { accounts: [...this.accounts.values()].map((entry) => this.view(entry)) };
  }

  status(id) {
    return this.view(this.entry(id));
  }

  /** The account the channel talks through, if any. */
  chatBridge() {
    for (const { meta, bridge } of this.accounts.values()) if (meta.chat) return bridge;
    return null;
  }

  /** A new account and its QR login. The first account is the chat account. */
  async add(nickname) {
    // No cap on accounts (Z2), but one new QR login at a time (review: a looping client cannot
    // open many Zalo connections at once).
    for (const { meta, bridge } of this.accounts.values()) {
      if (!meta.own_id && bridge.loginRunning) throw new SidecarError('busy', 'another new account is still logging in');
    }
    const meta = { id: newId(), nickname: cleanNickname(nickname), zalo_name: '', own_id: '', chat: this.chatBridge() === null };
    const entry = { meta, bridge: this.bridgeFor(meta) };
    this.accounts.set(meta.id, entry);
    await this.save();
    await entry.bridge.loginQR();
    return this.view(entry);
  }

  /** Log in again with a QR code (an account whose session ended). */
  async relogin(id) {
    const entry = this.entry(id);
    await entry.bridge.loginQR();
    return this.view(entry);
  }

  /** Close the dialog: stop a login still waiting; an account that never logged in goes away. */
  async cancel(id) {
    const entry = this.entry(id);
    if (entry.bridge.api) return this.view(entry);
    if (!entry.meta.own_id) return this.remove(id);
    await entry.bridge.logout();
    return this.view(entry);
  }

  async rename(id, nickname) {
    const entry = this.entry(id);
    entry.meta.nickname = cleanNickname(nickname);
    await this.save();
    return this.view(entry);
  }

  async setChat(id) {
    const chosen = this.entry(id);
    for (const { meta, bridge } of this.accounts.values()) {
      meta.chat = meta.id === chosen.meta.id;
      bridge.chat = meta.chat;
    }
    await this.save();
    await chosen.bridge.report(chosen.bridge.state);
    return this.view(chosen);
  }

  /** Log out, delete the saved login and forget the account. */
  async remove(id) {
    const entry = this.entry(id);
    const wasChat = entry.meta.chat;
    entry.bridge.chat = false; // its logout must not tell the channel "logged out" for another
    await entry.bridge.logout();
    this.accounts.delete(entry.meta.id);
    await entry.bridge.history?.clear(); // waits for a write still queued, so none comes back
    await rm(join(this.dir, 'accounts', entry.meta.id), { recursive: true, force: true });
    if (wasChat) {
      const next = [...this.accounts.values()][0];
      if (next) {
        next.meta.chat = true;
        next.bridge.chat = true;
      }
    }
    await this.save();
    if (wasChat) {
      const next = this.chatBridge();
      if (next) await next.report(next.state);
      else await this.eve.event({ type: 'status', state: 'logged_out', reason: 'logout' }).catch(() => undefined);
    }
    return { status: 'removed' };
  }

  /** After a login: keep the Zalo name, and refuse an account that is already here (false). */
  async learned(bridge) {
    const entry = this.accounts.get(bridge.id);
    if (!entry) return true;
    const twin = bridge.ownId
      ? [...this.accounts.values()].find((other) => other.meta.id !== bridge.id && other.meta.own_id === bridge.ownId)
      : null;
    if (twin) {
      log('warning', 'account already added', { id: bridge.id });
      // Zalo may close the first login's socket for the new one: open it again if so.
      setTimeout(() => {
        if (twin.bridge.api || twin.bridge.loginRunning || !this.accounts.has(twin.meta.id)) return;
        twin.bridge.start().catch((error) => log('warning', 'restart failed', { error: error?.name }));
      }, 3000).unref?.();
      return false;
    }
    if (entry.meta.own_id && bridge.ownId && entry.meta.own_id !== bridge.ownId) {
      // Another Zalo account logged in here: the old one's messages must not show under it.
      bridge.buffer = [];
      bridge.contacts.clear();
      bridge.ids.clear();
      await bridge.history?.clear();
      await bridge.syncLog?.reset();
    }
    entry.meta.own_id = bridge.ownId ?? entry.meta.own_id;
    entry.meta.zalo_name = bridge.displayName ?? entry.meta.zalo_name;
    await this.save();
    return true;
  }
}

function newId() {
  return randomBytes(6).toString('hex');
}

async function exists(path) {
  try {
    await stat(path);
    return true;
  } catch {
    return false;
  }
}
