// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Glue between the Zalo client (zca-js) and Eve. Safeguards for an API that is not yet official (risk R02):
// - only private 1:1 messages from other people go to Eve's chat channel;
// - the channel can reply only to accounts that wrote to us in the last 24 hours;
// - Eve's Zalo tools (owner confirms each send in Eve) can message, react and send files to any
//   chat of the account, with no hourly cap, like ma_nguon-mau (keep/remove 3D, D2, 06/12/2026);
// - outgoing messages are paced by SendLimiter;
// - login data is kept only encrypted (CredentialStore).
// Several accounts (M12a, Trung 03/12): one Bridge per Zalo account (AccountManager). Only the
// account marked for chat talks to Eve as a channel; every account keeps a short buffer (500
// entries, 2 hours) and an encrypted history on disk (30 days, MessageHistory) that Eve's Zalo
// tools read.
// Zalo cá nhân đầy đủ (v0.0.3 Đợt 3, 3D, like ma_nguon-mau's javis-zalo 1.12.0): every kind of
// message is kept (photos, files, voice, stickers, links; own messages too, marked from_self),
// with reactions, recalls and group events (joins, leaves, join requests); after each connect
// Zalo's replay of recent messages fills what was missed while the connection was down, and a
// sync log says when coverage may be incomplete. Eve is told when new entries arrive (a wake-up
// with no content; Eve reads them through the tools).

import { Aliases, cleanAlias } from './aliases.js';
import { Avatars } from './avatars.js';
import { UserProfiles } from './profiles.js';
import { GroupNames } from './group-names.js';
import { log } from './log.js';
import { imageSize } from './imagesize.js';
import { fetchMedia } from './media.js';
import { applyLabelOps, fold, fromGroupEvent, fromMessage, fromReaction, fromUndo, labelsFrom, MEDIA_KINDS, reactionCode, reviewOutcome } from './normalize.js';
import { HEARTBEAT_MS } from './synclog.js';

export const ThreadType = { User: 0, Group: 1 };
export const QrEvent = {
  Generated: 0,
  Expired: 1,
  Scanned: 2,
  Declined: 3,
  GotLoginInfo: 4,
};
const REPLY_WINDOW_MS = 24 * 3_600_000;
const MAX_TEXT = 2000;
const OUTBOX_MAX = 5000;
const QR_MAX_CHARS = 200_000;
const MAX_RECENT = 10_000;
const BUFFER_MAX = 500;
const BUFFER_AGE_MS = 2 * 3_600_000;
const FRIENDS_TTL_MS = 10 * 60_000;
const LABELS_TTL_MS = 60_000;
const AVATAR_MAX_BYTES = 300 * 1024;
const AVATAR_TYPES = new Set(['image/jpeg', 'image/png', 'image/webp', 'image/gif']);
const IDS_MAX = 50_000;
const REPLAY_PAGES = 5;
const REPLAY_SLACK_MS = 5 * 60_000;
// The saved login is tried again after these waits while Zalo cannot be reached (v0.1.34); the
// waits start over once a connection has held for longer than the last of them.
const RECONNECT_MS = [10_000, 30_000, 60_000, 5 * 60_000, 15 * 60_000];
// Zalo's own "stop": closed on purpose, another connection of this login, kicked out.
const CLOSED_FOR_GOOD = new Set([1000, 3000, 3003]);
const FILE_MAX_BYTES = 25 * 1024 * 1024;
const STYLES = new Set(['b', 'i', 'u', 's', 'c_db342e', 'c_f27806', 'c_f7b503', 'c_15a85f', 'f_13', 'f_18', 'lst_1', 'lst_2']);
const MESSAGE_KINDS = new Set(['text', 'photo', 'video', 'voice', 'file', 'sticker', 'gif', 'link', 'location', 'todo', 'card', 'other']);
const THREAD_ID = /^[0-9]{1,40}$/;

const RECEIVED_FRIEND_REQUEST = 2; // zca-js FriendRecommendationsType.ReceivedFriendRequest

/** What a limit leaves of entries in order: the newest ones, or the oldest (``oldestFirst``). */
function capped(entries, { limit, max = 100, oldestFirst = false }) {
  const cap = Math.max(1, Math.min(Number(limit) || 50, max));
  return { messages: oldestFirst ? entries.slice(0, cap) : entries.slice(-cap), more: entries.length > cap };
}

function clip(value, limit) {
  return String(value ?? '').replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, limit);
}

/** A tag for one group member: { uid, name } with a plain one-line name, else null. */
function cleanMention(mention) {
  if (!mention || typeof mention !== 'object') return null;
  const uid = String(mention.uid ?? '');
  const name = clip(mention.name, 80).replace(/\s+/g, ' ');
  if (!THREAD_ID.test(uid) || !name) return null;
  return { uid, name };
}

/** Whether a failed alias change is Zalo refusing it for good (QA S2). zca-js throws its
 * ZaloApiError (name "ZcaApiError") with ``code`` set to Zalo's own ``error_code`` when Zalo
 * answered with an error, and without a code when the request failed on the way (HTTP status,
 * a reply it could not read); the network fails with other errors. Zalo's codes are not
 * documented, so only an answer that says what it is — no permission, not a friend, blocked —
 * counts as a refusal; anything else (a timeout, the network, a rate limit, an expired
 * session) can be tried again. */
function aliasRefused(error) {
  if (error?.name !== 'ZcaApiError' || error.code === null || error.code === undefined) return false;
  const text = String(error.message ?? '');
  if (/time ?out|timed out|too many|rate|limit|busy|try again|thử lại|session|expired|đăng nhập|login|network|socket/i.test(text))
    return false;
  return /permission|not ?allowed|forbidden|denied|quyền|not.{0,4}friend|không phải bạn|chưa (là|kết) bạn|block|chặn/i.test(text);
}

/** Whether a saved login failed on the way to Zalo (no network, a gateway error, a page that is not
 * Zalo's answer) and not because Zalo refused it: only then is it worth another try. */
function unreachable(error) {
  const text = String(error?.message ?? '');
  if (error?.name === 'ZcaApiError') {
    return /^Failed to fetch (login|server) info: (bad gateway|service |gateway |internal server|too many)/i.test(text);
  }
  if (['AbortError', 'TimeoutError', 'SyntaxError'].includes(error?.name) || text === 'fetch failed') return true;
  return /^(ENOTFOUND|EAI_AGAIN|ECONN|ETIMEDOUT|ENET|EHOST|EPIPE|UND_ERR_)/.test(String(error?.cause?.code ?? error?.code ?? ''));
}

export class SidecarError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

function qrDataUrl(image) {
  const raw = String(image ?? '').replace(/^data:image\/png;base64,/, '');
  if (!raw || raw.length > QR_MAX_CHARS || !/^[A-Za-z0-9+/=]+$/.test(raw)) return null;
  return `data:image/png;base64,${raw}`;
}

export class Bridge {
  constructor({
    createZalo,
    store,
    eve,
    limiter,
    now = () => Date.now(),
    id = 'main',
    chat = true,
    onChange = () => {},
    history = null,
    syncLog = null,
    onFeed = () => {},
    replayTimeoutMs = 8000,
    fetch = fetchMedia,
    mediaMaxBytes = FILE_MAX_BYTES,
    reconnectMs = RECONNECT_MS,
  }) {
    this.id = id;
    this.chat = chat;
    this.onChange = onChange;
    this.history = history;
    this.qr = null;
    this.reason = null;
    this.displayName = null;
    this.ownId = null;
    this.buffer = [];
    this.seq = 0;
    // Every message with a seq above this one that a read may ask for is in ``buffer``: the
    // sidecar has just started, so the history of earlier runs lies below it.
    this.floor = now() * 1000;
    this.createZalo = createZalo;
    this.store = store;
    this.eve = eve;
    this.limiter = limiter;
    this.now = now;
    this.api = null;
    this.state = 'logged_out';
    this.loginRunning = false;
    this.loginGeneration = 0;
    this.reconnectMs = reconnectMs;
    this.reconnects = 0; // tries since the connection last held
    this.reconnectTimer = null;
    this.upSince = null;
    this.recent = new Map(); // 1:1 senders, for the channel's reply window
    this.contacts = new Map(); // thread id -> { type, at }: chats that wrote in the last 24 h
    this.friends = null; // { at, list } cached friend list
    this.syncLog = syncLog;
    this.onFeed = onFeed; // (kinds) -> tells Eve new entries arrived (no content)
    this.replayTimeoutMs = replayTimeoutMs;
    this.fetch = fetch;
    this.mediaMaxBytes = mediaMaxBytes;
    this.outbox = new Map(); // ref -> { answer, error, done }: the texts Eve named (sendNamed)
    this.ids = new Map(); // "<kind>:<msg id>" -> time kept, so a replayed message is kept once
    this.idsPrimed = false;
    this.readMark = 0; // cursor of zalo_mark_read: a read without ``since`` starts after it
    this.groups = null; // { at, list } cached group names
    this.groupNames = new GroupNames({ now }); // one group's name, asked when its first message comes
    this.profiles = new UserProfiles({ now }); // a person's name and avatar address (getUserInfo)
    this.avatars = new Avatars({ now, profiles: this.profiles }); // the picture address of a chat, asked when Eve wants the picture
    this.aliases = new Aliases({ now }); // friends' aliases (tên gợi nhớ), pulled every 15 minutes
    this.labelCache = null; // { at, value }
    this.lastDropAt = null;
    this.wasConnected = false; // since this process started
    this.leftTimes = 0; // logouts so far: what waited for its turn before one is not sent after it
    this.replayGeneration = 0;
    this.heartbeat = null;
  }

  async report(state, extra = {}) {
    this.state = state;
    this.qr = state === 'qr' ? (extra.qr ?? null) : null;
    this.reason = extra.reason ?? null;
    if (extra.display_name) this.displayName = extra.display_name;
    if (!this.chat) return; // only the chat account reports to Eve's channel
    try {
      await this.eve.event({ type: 'status', state, ...extra });
    } catch (error) {
      log('warning', 'cannot reach eve', { error: error?.code ?? error?.message });
    }
  }

  /** Log in with saved credentials, if any. */
  async start() {
    if (this.loginRunning || this.api) return;
    clearTimeout(this.reconnectTimer);
    // Counts as a running login, so a QR login or a cancel cannot race it (security review L4).
    this.loginRunning = true;
    const generation = ++this.loginGeneration;
    try {
      const credentials = await this.store.load();
      if (!credentials) {
        await this.report('logged_out');
        return;
      }
      const api = await this.createZalo().login(credentials);
      if (generation !== this.loginGeneration) {
        api?.listener?.stop?.(); // logged out meanwhile: do not keep this login
        return;
      }
      this.attach(api);
      await this.learnSelf();
      await this.report('logged_in');
    } catch (error) {
      const retry = unreachable(error);
      log('warning', retry ? 'zalo not reached' : 'saved login rejected', { error: error?.cause?.code ?? error?.name });
      if (generation === this.loginGeneration) {
        if (retry) await this.reconnect();
        else await this.report('logged_out', { reason: 'session_expired' });
      }
    } finally {
      if (generation === this.loginGeneration) this.loginRunning = false;
    }
  }

  /** Log in with the saved login again a little later: Zalo could not be reached. */
  async reconnect() {
    const wait = this.reconnectMs[Math.min(this.reconnects, this.reconnectMs.length - 1)];
    this.reconnects += 1;
    clearTimeout(this.reconnectTimer);
    this.reconnectTimer = setTimeout(() => void this.start(), wait);
    this.reconnectTimer.unref?.();
    await this.report('logged_out', { reason: 'reconnecting' });
  }

  /** Start a QR login. QR images go to Eve, which shows them in the web UI. */
  async loginQR() {
    if (this.loginRunning) throw new SidecarError('busy', 'a login is already running');
    if (this.api) throw new SidecarError('logged_in', 'already logged in; log out first');
    clearTimeout(this.reconnectTimer);
    this.loginRunning = true;
    const generation = ++this.loginGeneration;
    const current = () => generation === this.loginGeneration;
    const done = (async () => {
      try {
        const api = await this.createZalo().loginQR({}, (event) => this.onQrEvent(event, current));
        if (!api) throw new Error('login aborted');
        if (!current()) {
          // The owner logged out while the QR was still valid: do not keep this login.
          api.listener?.stop?.();
          if (!this.loginRunning && !this.api) await this.store.clear();
          return;
        }
        this.attach(api);
        if (!(await this.learnSelf())) {
          await this.reject('duplicate');
          return;
        }
        await this.report('logged_in');
      } catch (error) {
        log('warning', 'qr login failed', { error: error?.name });
        if (current() && this.state !== 'logged_out') await this.report('logged_out', { reason: 'login_failed' });
      } finally {
        if (current()) {
          this.loginRunning = false;
          this.abortLogin = null;
        }
      }
    })();
    this.pending = done;
    return { state: 'starting' };
  }

  async onQrEvent(event, current = () => true) {
    try {
      await this.handleQrEvent(event, current);
    } catch (error) {
      // zca-js may not await this callback; never let a failure become an unhandled rejection.
      log('warning', 'qr event failed', { error: error?.name });
    }
  }

  async handleQrEvent(event, current) {
    if (!current()) {
      event?.actions?.abort?.();
      return;
    }
    if (event?.actions?.abort) this.abortLogin = () => event.actions.abort();
    switch (event?.type) {
      case QrEvent.Generated: {
        const qr = qrDataUrl(event.data?.image);
        await this.report('qr', qr ? { qr } : {});
        break;
      }
      case QrEvent.Scanned:
        await this.report('scanned', { display_name: String(event.data?.display_name ?? '').slice(0, 100) });
        break;
      case QrEvent.Expired:
      case QrEvent.Declined:
        event.actions?.abort?.();
        await this.report('logged_out', { reason: event.type === QrEvent.Expired ? 'qr_expired' : 'qr_declined' });
        break;
      case QrEvent.GotLoginInfo:
        if (!current()) break;
        await this.store.save({
          cookie: event.data.cookie,
          imei: event.data.imei,
          userAgent: event.data.userAgent,
        });
        break;
      default:
        break;
    }
  }

  /** Own id and Zalo name of the logged-in account (best effort: older zca-js lack them). */
  async learnSelf() {
    try {
      const own = this.api?.getOwnId?.();
      if (own) this.ownId = String(own);
      const info = await this.api?.fetchAccountInfo?.();
      const name = info?.profile?.displayName ?? info?.displayName;
      if (typeof name === 'string' && name) this.displayName = name.slice(0, 100);
    } catch (error) {
      log('warning', 'account info failed', { error: error?.name });
    }
    return (await this.onChange(this)) !== false;
  }

  /** Drop a login the account manager refused (an account that is already here). */
  async reject(reason) {
    this.api?.listener?.stop?.();
    this.api = null;
    this.forget();
    await this.store.clear();
    await this.history?.clear();
    await this.report('error', { reason });
  }

  attach(api) {
    this.api = api;
    this.upSince = this.now();
    // One bad event must never stop the others (zca-js emits a frame's messages in one loop).
    const guard = (name, handler) => (...args) => {
      try {
        Promise.resolve(handler(...args)).catch((error) => log('warning', `${name} failed`, { error: error?.code ?? error?.name }));
      } catch (error) {
        log('warning', `${name} failed`, { error: error?.code ?? error?.name });
      }
    };
    api.listener.on('message', guard('message', (message) => this.onMessage(message)));
    api.listener.on('reaction', guard('reaction', (reaction) => this.onEntries([fromReaction(reaction, this.now())])));
    api.listener.on('undo', guard('undo', (undo) => this.onEntries([fromUndo(undo, this.now())])));
    api.listener.on('group_event', guard('group event', (event) => this.onGroupEvent(event)));
    api.listener.on('connected', guard('connected', () => this.onConnected(api)));
    api.listener.on('disconnected', guard('disconnected', () => this.onDropped()));
    api.listener.on('closed', (code) => {
      if (this.api !== api) return; // logged out, or another login has taken over
      log('warning', 'zalo connection closed', { code });
      this.api = null;
      void this.onDropped();
      if (CLOSED_FOR_GOOD.has(code)) {
        void this.report('logged_out', { reason: `closed_${code}` });
        return;
      }
      if (this.now() - this.upSince > this.reconnectMs.at(-1)) this.reconnects = 0;
      void this.reconnect();
    });
    api.listener.on('error', (error) => log('warning', 'zalo listener error', { error: error?.name }));
    api.listener.start({ retryOnClose: true });
  }

  async onMessage(message) {
    if (!message || !this.api) return; // nothing after logout
    const data = message.data ?? {};
    const entry = fromMessage(message, this.now());
    if (entry) await this.keep(entry);
    if (message.isSelf || !this.chat || message.type !== ThreadType.User) return;
    const text = typeof data.content === 'string' ? data.content : null;
    this.remember(String(message.threadId));
    await this.eve.event({
      type: 'message',
      msg_id: String(data.msgId ?? ''),
      sender_id: String(data.uidFrom ?? message.threadId),
      sender_name: String(data.dName ?? '').slice(0, 100),
      thread_id: String(message.threadId),
      text,
    });
  }

  async onEntries(entries) {
    if (!this.api) return;
    for (const entry of entries) if (entry) await this.keep(entry);
  }

  async onGroupEvent(event) {
    if (!this.api) return;
    const entries = fromGroupEvent(event, this.ownId ?? '', this.now());
    if (event?.type === 'join_request' && entries.length) {
      // The event carries ids only: names come from the waiting list (needs admin rights).
      try {
        const names = new Map((await this.joinRequests(entries[0].thread_id)).requests.map((r) => [r.user_id, r.name]));
        for (const entry of entries) entry.sender_name = names.get(entry.sender_id) ?? '';
      } catch {
        // not an admin, or Zalo did not answer: the id stands in for the name
      }
    }
    await this.onEntries(entries);
  }

  /** Keep one entry (any kind) for the Zalo tools: in memory (500, 2 hours) and in the
   * encrypted history. A seq grows with time, so cursors stay valid after a restart. A message
   * id already kept is skipped (Zalo's replay repeats messages). Returns false when skipped. */
  async keep(entry, { replayed = false, recovered = false } = {}) {
    // Zalo's message event has the group id but not its name: the name is added here, so the chat
    // list shows it instead of the id. A name the event carries (a rename) is remembered.
    if (entry.thread_type === 'group') {
      if (entry.group_name) this.groupNames.note(entry.thread_id, entry.group_name);
      else {
        const name = await this.groupNames.ensure(this.api, entry.thread_id);
        if (name) entry.group_name = name;
      }
    }
    const now = this.now();
    if (entry.msg_id) {
      const key = `${entry.kind ?? 'text'}:${entry.msg_id}`;
      if (this.ids.has(key)) return false;
      this.ids.set(key, now);
      while (this.ids.size > IDS_MAX) this.ids.delete(this.ids.keys().next().value);
    }
    this.seq = Math.max(this.seq + 1, now * 1000);
    const kept = { seq: this.seq, ...entry };
    if (replayed) kept.replayed = true;
    if (recovered) kept.recovered = true;
    // Like the sample's live feed: stickers and emoji-only scraps (under 3 characters) stay in
    // the history but are not new messages (zalo_messages skips them; no wake-up).
    if (isNoise(kept)) kept.noise = true;
    this.buffer.push(kept);
    const kind = kept.kind ?? 'text';
    if (!kept.from_self && MESSAGE_KINDS.has(kind) && (!replayed || recovered)) {
      note(this.contacts, kept.thread_id, { type: kept.thread_type, at: Math.min(now, Date.parse(kept.at) || now) }, now);
    }
    this.prune();
    await this.history?.append(kept); // never rejects: a failed write is logged
    if ((!replayed || recovered) && !kept.noise) this.onFeed(kind);
    return true;
  }

  /** Connected (first time or again): close the gap in the sync log and fill it from Zalo's
   * replay of recent messages, which Zalo sends only right after a connect. */
  async onConnected(api) {
    await this.syncLog?.load();
    const first = this.syncLog ? this.syncLog.state.tracking_since === null : false;
    // This process has seen no drop yet: its coverage ends at the last heartbeat of the one before,
    // also when that was only seconds ago (R3A-01).
    const before = this.wasConnected ? null : (this.syncLog?.state.heartbeat ?? null);
    this.wasConnected = true;
    const gap = (await this.syncLog?.connected()) ?? null;
    clearInterval(this.heartbeat);
    if (this.api === api && !this.aliases.timer) this.aliases.start(() => this.api);
    if (this.syncLog) {
      this.heartbeat = setInterval(() => void this.syncLog.beat(), HEARTBEAT_MS);
      this.heartbeat.unref?.();
    }
    const starts = [gap?.from, this.lastDropAt, before].filter((v) => typeof v === 'number');
    const feedFrom = starts.length ? Math.min(...starts) - REPLAY_SLACK_MS : null;
    if (!first && feedFrom === null) return;
    const generation = ++this.replayGeneration;
    if (!this.idsPrimed && this.history?.enabled) {
      this.idsPrimed = true;
      const hours = feedFrom === null ? 72 : Math.min(Math.ceil((this.now() - feedFrom) / 3_600_000) + 24, 24 * 31);
      // Oldest first, so the newest ids (the ones a replay repeats) are the last to be evicted.
      const known = await this.history.recentIds(hours, IDS_MAX);
      for (const key of known) if (!this.ids.has(key)) this.ids.set(key, 0);
      while (this.ids.size > IDS_MAX) this.ids.delete(this.ids.keys().next().value);
    }
    const runs = [];
    for (const type of [ThreadType.User, ThreadType.Group]) {
      const run = await this.replay(api, type, generation, first ? null : feedFrom);
      if (!run || generation !== this.replayGeneration) return; // a newer connect took over
      runs.push(run);
    }
    this.lastDropAt = null; // covered: the next replay starts from the next drop
    await this.syncLog?.replayed(runs, first);
  }

  /** One thread type's replay, page by page: keep what is new. ``feedFrom`` null keeps all as
   * old history (first connect ever); else only messages from ``feedFrom`` on, marked recovered. */
  async replay(api, type, generation, feedFrom) {
    let cursor = null;
    let oldest = null;
    let exhausted = false;
    const oldestKept = this.now() - (this.history?.days ?? 0) * 86_400_000;
    for (let page = 0; page < REPLAY_PAGES; page += 1) {
      if (generation !== this.replayGeneration || this.api !== api) return null;
      const batch = await new Promise((resolve) => {
        const handler = (messages, threadType) => {
          if (threadType !== type) return;
          clearTimeout(timer);
          api.listener.off?.('old_messages', handler);
          resolve(Array.isArray(messages) ? messages : []);
        };
        const timer = setTimeout(() => {
          api.listener.off?.('old_messages', handler);
          resolve(null);
        }, this.replayTimeoutMs);
        api.listener.on('old_messages', handler);
        try {
          api.listener.requestOldMessages(type, cursor);
        } catch {
          clearTimeout(timer);
          api.listener.off?.('old_messages', handler);
          resolve(null);
        }
      });
      if (batch === null) break;
      if (!batch.length) {
        exhausted = true;
        break;
      }
      const entries = batch.map((raw) => fromMessage(raw, this.now())).filter(Boolean);
      entries.sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
      for (const entry of entries) {
        if (generation !== this.replayGeneration || this.api !== api) return null; // logged out meanwhile
        const at = Date.parse(entry.at);
        oldest = oldest === null ? at : Math.min(oldest, at);
        if (feedFrom !== null && at < feedFrom) continue;
        if (feedFrom === null && at < oldestKept) continue;
        await this.keep(entry, { replayed: true, recovered: feedFrom !== null });
      }
      const last = batch.at(-1);
      const next = last?.data?.actionId || last?.data?.msgId;
      if (!next || String(next) === String(cursor)) {
        exhausted = true;
        break;
      }
      cursor = next;
      if (feedFrom !== null && oldest !== null && oldest < feedFrom) break; // reached back far enough
    }
    return { oldest, exhausted };
  }

  async onDropped() {
    if (this.lastDropAt === null) this.lastDropAt = this.now(); // the earliest drop not yet replayed
    clearInterval(this.heartbeat);
    this.heartbeat = null;
    await this.syncLog?.disconnected();
  }

  /** Drop buffered messages older than 2 hours or beyond 500 (also on reads: a quiet account). */
  prune() {
    const oldest = this.now() - BUFFER_AGE_MS;
    while (this.buffer.length > BUFFER_MAX || (this.buffer[0] && Date.parse(this.buffer[0].at) < oldest)) {
      this.floor = Math.max(this.floor, this.buffer.shift().seq);
    }
  }

  /** Forget what this login saw (logout, refused login). */
  forget() {
    this.leftTimes += 1;
    this.recent.clear();
    this.contacts.clear();
    this.friends = null;
    this.groups = null;
    this.groupNames.clear();
    this.avatars.clear();
    this.profiles.clear();
    this.aliases.clear();
    this.labelCache = null;
    this.buffer = [];
    this.floor = Math.max(this.floor, this.seq);
    this.ids.clear();
    this.idsPrimed = false;
    this.readMark = 0;
    clearInterval(this.heartbeat);
    this.heartbeat = null;
  }

  requireLogin() {
    if (!this.api) throw new SidecarError('not_logged_in', 'the Zalo account is not logged in');
    return this.api;
  }

  /** The account's friends, asked from Zalo at most every 10 minutes. */
  async friendList() {
    if (this.friends && this.friends.at > this.now() - FRIENDS_TTL_MS) return this.friends.list;
    const api = this.api;
    const raw = (await api.getAllFriends?.()) ?? [];
    const list = [];
    for (const f of Array.isArray(raw) ? raw : []) {
      const id = String(f?.userId ?? '');
      if (THREAD_ID.test(id)) list.push({ id, name: String(f.displayName || f.zaloName || '').slice(0, 100) });
    }
    if (this.api === api) this.friends = { at: this.now(), list };
    return list;
  }

  /** The account's groups with their names, asked from Zalo at most every 10 minutes. */
  async groupList() {
    if (this.groups && this.groups.at > this.now() - FRIENDS_TTL_MS) return this.groups.list;
    const api = this.api;
    const ids = Object.keys((await api.getAllGroups?.())?.gridVerMap ?? {})
      .filter((id) => THREAD_ID.test(id))
      .slice(0, 1000);
    const list = [];
    for (let i = 0; i < ids.length; i += 50) {
      const chunk = ids.slice(i, i + 50);
      const info = (await api.getGroupInfo?.(chunk))?.gridInfoMap ?? {};
      for (const id of chunk) {
        const g = info[id] ?? {};
        this.groupNames.note(id, g.name);
        list.push({ id, name: String(g.name ?? '').slice(0, 100), members: Number.isFinite(Number(g.totalMember)) ? Number(g.totalMember) : null });
      }
    }
    if (this.api === api) this.groups = { at: this.now(), list };
    return list;
  }

  /** Entries matching ``filter`` (see MessageHistory.query): from the history (30 days) when it
   * is on, with what memory (2 hours) has and the files do not (the day's file is full, the disk
   * refused a write), else from memory. */
  async select(filter) {
    this.prune();
    const live = this.fromBuffer(filter);
    if (!this.history?.enabled) return live;
    const kept = await this.history.query(filter);
    const seqs = new Set(kept.messages.map((m) => m.seq));
    const extra = live.messages.filter((m) => !seqs.has(m.seq));
    const { messages, more } = capped([...kept.messages, ...extra].sort((a, b) => a.seq - b.seq), filter);
    return { messages, has_more: more || kept.has_more || live.has_more };
  }

  /** The same, from memory. */
  fromBuffer(filter) {
    const wanted = filter.text ? fold(filter.text).trim() : '';
    const below = filter.before ?? Infinity;
    const picked = this.buffer.filter(
      (m) =>
        m.seq > (Number(filter.since) || 0) &&
        m.seq < below &&
        (!filter.threadId || m.thread_id === String(filter.threadId)) &&
        (!filter.senderId || m.sender_id === String(filter.senderId)) &&
        (!filter.msgId || m.msg_id === String(filter.msgId)) &&
        (!filter.noNoise || !m.noise) &&
        (!filter.kinds?.length || filter.kinds.includes(m.kind ?? 'text')) &&
        (filter.from == null || Date.parse(m.at) >= filter.from) &&
        (filter.until == null || Date.parse(m.at) <= filter.until) &&
        (!wanted || fold(m.text).includes(wanted) || fold(m.sender_name).includes(wanted)),
    );
    const { messages, more } = capped(picked, filter);
    return { messages, has_more: more };
  }

  sync(from = null, to = null) {
    return this.syncLog ? this.syncLog.status(from, to) : undefined;
  }

  /** New entries after ``since`` (a seq; without it: after the zalo_mark_read cursor), newest
   * last; one thread when given. More than ``limit``: the newest ones (Eve's Zalo tool), or with
   * ``oldestFirst`` the oldest ones and a cursor right after them, so a reader that goes on while
   * ``has_more`` gets every entry once (Eve's chatbots, v0.1.34). */
  async messages({ threadId = null, since = null, limit = 50, oldestFirst = false } = {}) {
    const after = since === null || since === undefined ? this.readMark : Number(since) || 0;
    const filter = { threadId, since: after, limit, noNoise: true, oldestFirst };
    this.prune();
    let { floor, seq } = this;
    let found;
    if (after >= floor) {
      // Eve is up to date but for the last messages: no day files to read and decrypt.
      found = this.fromBuffer(filter);
    } else {
      await this.history?.chain; // what is in memory already is in the file too
      // From here on: a message that comes during the read is for the next one.
      ({ floor, seq } = this);
      found = await this.select({ ...filter, before: Math.max(seq, floor, after) + 1 });
      // Nothing there after ``after``: until a message leaves memory, the next read needs no file.
      if (!found.messages.length && !threadId && floor === this.floor) this.floor = after;
    }
    const { messages, has_more } = found;
    const last = messages.at(-1)?.seq ?? 0;
    const cursor = oldestFirst && has_more ? last : Math.max(seq, last, after);
    return { messages, cursor, has_more, sync: this.sync() };
  }

  /** zalo_mark_read: later reads without ``since`` start after ``cursor``; the memory buffer
   * drops what was read. The history keeps everything. */
  markRead(cursor) {
    const mark = Math.max(0, Number(cursor) || 0);
    this.readMark = Math.max(this.readMark, Math.min(mark, this.seq));
    const before = this.buffer.length;
    this.buffer = this.buffer.filter((m) => m.seq > this.readMark);
    this.floor = Math.max(this.floor, this.readMark);
    return { discarded: before - this.buffer.length, cursor: this.readMark };
  }

  /** One conversation's history, or a search across all (sender, time range, text, kinds).
   * Page back with ``before`` = the returned cursor. */
  async historyQuery({ threadId = null, senderId = null, from = null, until = null, text = null, kinds = null, limit = 50, before = null, max = 200 } = {}) {
    const { messages, has_more } = await this.select({ threadId, senderId, from, until, text, kinds, limit, before, max });
    return { messages, cursor: messages[0]?.seq ?? null, has_more, sync: this.sync(from, until) };
  }

  /** Friends, groups and the chats seen lately, filtered by a name fragment (accents ignored). */
  async threads(query = '', type = 'all') {
    this.requireLogin();
    const wanted = fold(query).trim();
    this.prune();
    const seen = new Map();
    for (const m of [...this.buffer].reverse()) {
      if (!seen.has(m.thread_id)) {
        const name = m.thread_type === 'user' && !m.from_self ? m.sender_name : m.group_name ?? '';
        seen.set(m.thread_id, { thread_id: m.thread_id, thread_type: m.thread_type, name, last_at: m.at });
      } else if (!seen.get(m.thread_id).name && m.thread_type === 'user' && !m.from_self) {
        seen.get(m.thread_id).name = m.sender_name;
      }
    }
    const add = (id, kind, name, extra = {}) => {
      const known = seen.get(id);
      if (known) {
        known.name ||= name;
        Object.assign(known, extra);
      } else seen.set(id, { thread_id: id, thread_type: kind, name, last_at: null, ...extra });
    };
    if (type !== 'group') {
      try {
        for (const { id, name } of await this.friendList()) add(id, 'user', name);
      } catch (error) {
        log('warning', 'friend list failed', { error: error?.name });
      }
    }
    if (type !== 'user') {
      try {
        for (const { id, name, members } of await this.groupList()) add(id, 'group', name, { members });
      } catch (error) {
        log('warning', 'group list failed', { error: error?.name });
      }
    }
    const all = [...seen.values()].filter(
      (t) => (type === 'all' || t.thread_type === type) && (!wanted || fold(t.name).includes(wanted) || t.thread_id === wanted),
    );
    return { threads: all.slice(0, 50) };
  }

  /** The labels the owner put on chats in the Zalo app (cached one minute). */
  async labels({ threadId = null, refresh = false } = {}) {
    const api = this.requireLogin();
    if (refresh || !this.labelCache || this.labelCache.at <= this.now() - LABELS_TTL_MS) {
      const value = labelsFrom(await api.getLabels());
      if (this.api === api) this.labelCache = { at: this.now(), value };
      else return { labels: [] };
    }
    const labels = this.labelCache.value;
    if (!threadId) return { labels };
    const id = String(threadId);
    return { labels: labels.filter((l) => l.threads.some((t) => t.thread_id === id)).map(({ threads: _t, ...rest }) => rest) };
  }

  /**
   * Changes the labels in the Zalo account (v0.1.13): reads the list fresh, applies the ops, sends
   * the whole list back with the version Zalo gave. One change at a time per account.
   */
  async editLabels(ops) {
    const api = this.requireLogin();
    const run = async () => {
      const raw = await api.getLabels();
      const { labelData, changed } = applyLabelOps(raw?.labelData, ops, this.now());
      if (!changed) {
        const value = labelsFrom({ labelData });
        if (this.api === api) this.labelCache = { at: this.now(), value };
        return { labels: value, changed: false };
      }
      const done = await api.updateLabels({ labelData, version: Number(raw?.version) || 0 });
      const value = labelsFrom({ labelData: Array.isArray(done?.labelData) ? done.labelData : labelData });
      if (this.api === api) this.labelCache = { at: this.now(), value };
      return { labels: value, changed: true };
    };
    const next = (this.labelChain ?? Promise.resolve()).then(run, run);
    this.labelChain = next.catch(() => {});
    return next;
  }

  /** People waiting to join a group that needs approval (the account must be an admin). */
  async joinRequests(groupId) {
    const api = this.requireLogin();
    const id = checkThread(groupId);
    let raw;
    try {
      raw = await api.getPendingGroupMembers(id);
    } catch {
      throw new SidecarError('not_allowed', 'Zalo refused: the account may not be an admin of this group');
    }
    const users = Array.isArray(raw?.users) ? raw.users.slice(0, 500) : [];
    return {
      requests: users
        .map((u) => ({ user_id: String(u?.uid ?? ''), name: String(u?.dpn ?? '').slice(0, 100) }))
        .filter((u) => THREAD_ID.test(u.user_id)),
    };
  }

  /** Approve or reject people waiting to join a group. */
  async reviewJoin(groupId, userIds, action) {
    const api = this.requireLogin();
    const id = checkThread(groupId);
    const ids = [...new Set((Array.isArray(userIds) ? userIds : []).map(String))].filter((u) => THREAD_ID.test(u)).slice(0, 100);
    if (!ids.length) throw new SidecarError('invalid_text', 'no user ids');
    if (action !== 'approve' && action !== 'reject') throw new SidecarError('invalid_text', 'action is approve or reject');
    let raw;
    try {
      raw = await api.reviewPendingMemberRequest({ members: ids, isApprove: action === 'approve' }, id);
    } catch {
      throw new SidecarError('not_allowed', 'Zalo refused: the account may not be an admin of this group');
    }
    return { results: ids.map((uid) => ({ user_id: uid, outcome: reviewOutcome(raw?.[uid]) })) };
  }

  /** The chat a tool acts in (logged in, a valid id). Any chat, like ma_nguon-mau (D2): Eve's
   * owner confirms each send; sends stay paced by SendLimiter. A chatbot (purpose "bot") only
   * reaches chats that wrote in the last 24 hours; the owner's Hộp thư reply (purpose "owner")
   * only chats this account has talked with (keep/remove 3B, B3). */
  async target(threadId, threadType, purpose = null) {
    if (purpose === 'bot') return this.requireWrote(threadId, threadType);
    if (purpose === 'owner') return this.requireOwnerChat(threadId, threadType);
    this.requireLogin();
    const id = checkThread(threadId);
    const kind = threadType === 'group' ? 'group' : 'user';
    return { id, kind, type: kind === 'group' ? ThreadType.Group : ThreadType.User };
  }

  /** A chatbot answers only chats that wrote in the last 24 hours (being a friend is not
   * enough; keep/remove 3A, A3); its replies are not counted in SendLimiter's hourly cap
   * (v0.0.3 Đợt 3 Q4). Memory forgets who wrote before a restart of the sidecar, the history
   * does not: a customer who was waiting then gets the answer too (v0.1.34). */
  async requireWrote(threadId, threadType) {
    this.requireLogin();
    const id = checkThread(threadId);
    const kind = threadType === 'group' ? 'group' : 'user';
    const contact = this.contacts.get(id);
    const from = this.now() - REPLY_WINDOW_MS;
    let wrote = contact?.type === kind && contact.at >= from;
    if (!wrote && this.history?.enabled) {
      const { messages } = await this.history.query({ threadId: id, from, kinds: [...MESSAGE_KINDS] });
      wrote = messages.some((m) => m.thread_type === kind && !m.from_self && (!m.replayed || m.recovered));
    }
    if (!wrote) {
      throw new SidecarError('not_allowed', 'a chatbot only answers chats that wrote in the last 24 hours');
    }
    return { id, kind, type: kind === 'group' ? ThreadType.Group : ThreadType.User };
  }

  /** The owner's own reply from Eve's Hộp thư (v0.0.3 Đợt 3, 3B): a friend, or a chat this
   * account has talked with (seen here, or in the kept history); not counted in the hourly cap. */
  async requireOwnerChat(threadId, threadType) {
    this.requireLogin();
    const id = checkThread(threadId);
    const kind = threadType === 'group' ? 'group' : 'user';
    const contact = this.contacts.get(id);
    if (contact && contact.type === kind) return { id, kind, type: kind === 'group' ? ThreadType.Group : ThreadType.User };
    let known = false;
    try {
      known = (await this.history?.read({ threadId: id, limit: 1 }))?.length > 0;
    } catch (error) {
      log('warning', 'history read failed', { error: error?.name });
    }
    if (!known && kind === 'user') {
      try {
        known = (await this.friendList()).some((f) => f.id === id);
      } catch (error) {
        log('warning', 'friend list failed', { error: error?.name });
      }
    }
    if (!known) throw new SidecarError('not_allowed', 'only friends and chats this account has talked with');
    return { id, kind, type: kind === 'group' ? ThreadType.Group : ThreadType.User };
  }

  /** A kept message to quote or react to. */
  async stored(threadId, msgId) {
    const id = String(msgId ?? '');
    if (!/^[0-9]{1,40}$/.test(id)) throw new SidecarError('invalid_text', 'bad message id');
    const live = [...this.buffer].reverse().find((m) => m.thread_id === threadId && m.msg_id === id && (m.kind ?? 'text') !== 'reaction');
    const found = live ?? (await this.history?.find(threadId, id));
    if (!found) throw new SidecarError('not_found', 'message not kept here; read it first with the Zalo tools');
    return found;
  }

  /** Send for a Zalo tool (any chat, like ma_nguon-mau, D2) or a chatbot's reply (only chats that
   * wrote in the last 24 hours). Eve asks the owner for every tool message; sends are paced.
   * Optional: a reply to an earlier text message (quoted), and text styles. */
  async sendTo(threadId, text, threadType = 'user', { replyTo = null, styles = null, purpose = null, mention = null } = {}) {
    if (!this.api) throw new SidecarError('not_logged_in', 'the Zalo account is not logged in');
    if (typeof text !== 'string' || !text.trim() || text.length > MAX_TEXT) {
      throw new SidecarError('invalid_text', `text must be 1..${MAX_TEXT} characters`);
    }
    const bot = purpose === 'bot' || purpose === 'owner';
    const { id, type, kind } = await this.target(threadId, threadType, purpose);
    const tag = kind === 'group' ? cleanMention(mention) : null;
    // A chatbot tags the person it answers in a group (v0.0.3 Đợt 3, 3B; ma_nguon-mau 0.65.7).
    const body = tag ? `@${tag.name} ${text}` : text;
    if (body.length > MAX_TEXT) throw new SidecarError('invalid_text', `text must be 1..${MAX_TEXT} characters`);
    const content = { msg: body };
    if (tag) content.mentions = [{ pos: 0, uid: tag.uid, len: tag.name.length + 1 }];
    const kept = cleanStyles(styles, text.length).map((st) => (tag ? { ...st, start: st.start + tag.name.length + 2 } : st));
    if (kept.length) content.styles = kept;
    let m = null;
    if (replyTo) {
      // A tool asked for this exact quote, so it hears why it cannot be had. The owner's own reply or a
      // chatbot's answer goes out without the quote instead of not going out at all: the message the
      // customer wrote last is often a link, a picture or something this account has not kept (v0.1.25).
      try {
        m = await this.stored(id, replyTo);
      } catch (error) {
        if (!bot) throw error;
      }
      if (m && ((m.kind ?? 'text') !== 'text' || !m.cli_msg_id || !m.sender_id)) {
        if (!bot) throw new SidecarError('invalid_text', 'only a text message with its ids can be quoted');
        m = null;
      }
    }
    if (replyTo && m) {
      content.quote = {
        content: m.text,
        msgType: 'webchat',
        propertyExt: undefined,
        uidFrom: m.sender_id,
        msgId: m.msg_id,
        cliMsgId: m.cli_msg_id,
        ts: String(Date.parse(m.at) || this.now()),
        ttl: 0,
      };
    }
    const result = await this.inTurn((api) => api.sendMessage(content, id, type), { capped: !bot });
    const msgId = result?.message?.msgId;
    return { status: 'sent', msg_id: msgId === undefined || msgId === null ? null : String(msgId) };
  }

  /** Send something when its turn comes, which may be long after it was asked: nothing goes out once
   * the account was logged out or removed (R3S-04), or another Zalo account logged in here (R4-01).
   * A login made again for the same account carries on. */
  inTurn(send, options) {
    const asked = this.api;
    const left = this.leftTimes;
    return this.limiter.schedule(() => {
      const api = this.api ?? asked;
      if (left !== this.leftTimes || (api !== asked && idOf(api) !== idOf(asked))) {
        throw new SidecarError('account_changed', 'the account was logged out before its turn');
      }
      return send(api);
    }, options);
  }

  /** A send Eve gave a name (``ref``, v0.1.34). Sends are paced, so one may wait behind many: the
   * answer comes after ``waitMs`` at the latest, "queued" while the message has not gone out, and
   * Eve asks on with ``sentState``. The same name is never sent twice, unless it failed. */
  async sendNamed(ref, waitMs, send) {
    if (!this.outbox.has(ref)) {
      const job = { answer: null, error: null };
      job.done = send().then(
        (answer) => (job.answer = answer),
        (error) => (job.error = error),
      );
      this.outbox.set(ref, job);
      while (this.outbox.size > OUTBOX_MAX) this.outbox.delete(this.outbox.keys().next().value);
    }
    return this.sentState(ref, waitMs);
  }

  /** What became of a named send; "unknown": this sidecar has no such name (it was restarted). */
  async sentState(ref, waitMs) {
    const job = this.outbox.get(ref);
    if (!job) return { status: 'unknown' };
    let timer;
    await Promise.race([job.done, new Promise((resolve) => (timer = setTimeout(resolve, waitMs)))]);
    clearTimeout(timer);
    if (job.error) {
      this.outbox.delete(ref);
      throw job.error;
    }
    return job.answer ?? { status: 'queued' };
  }

  /** Send one file (bytes from Eve) with an optional caption. Same rules as sendTo. */
  async sendFile(threadId, threadType, { name, data, caption = '' } = {}, purpose = null) {
    this.requireLogin();
    const filename = cleanFilename(name);
    if (!filename) throw new SidecarError('invalid_text', 'a file name with an extension is required');
    const bytes = Buffer.from(String(data ?? ''), 'base64');
    if (!bytes.length || bytes.length > FILE_MAX_BYTES) throw new SidecarError('too_large', 'file must be 1 byte to 25 MB');
    if (typeof caption !== 'string' || caption.length > MAX_TEXT) throw new SidecarError('invalid_text', 'caption too long');
    const { id, type } = await this.target(threadId, threadType, purpose);
    // A picture sent from memory needs its size (zca-js cannot read it without a file), else Zalo gets
    // a photo of unknown size (v0.1.25). Any other file only needs its length.
    const metadata = { totalSize: bytes.length };
    if (/\.(jpe?g|png|webp|gif)$/i.test(filename)) {
      const size = imageSize(bytes);
      if (size) Object.assign(metadata, size);
    }
    const content = { msg: caption, attachments: [{ data: bytes, filename, metadata }] };
    // The owner's own file from Eve's Hộp thư is not counted in the hourly cap, like the owner's text.
    const uncapped = purpose === 'owner' || purpose === 'bot';
    await this.inTurn((api) => api.sendMessage(content, id, type), { capped: !uncapped });
    return { status: 'sent' };
  }

  /** Put a reaction on a message, or take this account's off ("none"). */
  async react(threadId, threadType, msgId, reaction, cliMsgId = null, purpose = null) {
    const code = reactionCode(reaction);
    if (code === null) throw new SidecarError('invalid_text', 'unknown reaction');
    const bot = purpose === 'bot' || purpose === 'owner';
    const { id, type } = await this.target(threadId, threadType, purpose);
    let cli = cliMsgId && /^[0-9]{1,40}$/.test(String(cliMsgId)) ? String(cliMsgId) : null;
    if (!cli) cli = (await this.stored(id, msgId)).cli_msg_id;
    if (!cli || !/^[0-9]{1,40}$/.test(String(msgId))) throw new SidecarError('invalid_text', 'the message has no client id');
    await this.inTurn((api) => api.addReaction(code, { data: { msgId: String(msgId), cliMsgId: cli }, threadId: id, type }), { capped: !bot });
    return { status: 'sent' };
  }

  /** Show "typing..." in a chat for a few seconds (same chats as sendTo). */
  async typing(threadId, threadType, purpose = null) {
    const { id, type } = await this.target(threadId, threadType, purpose);
    await this.api.sendTypingEvent(id, type);
    return { status: 'sent' };
  }

  /** Block or unblock a person (Eve's Hộp thư "Chặn", owner only). Paced, not counted. */
  async block(userId, on) {
    const api = this.requireLogin();
    const id = checkThread(userId);
    try {
      await this.limiter.schedule(() => (on ? api.blockUser(id) : api.unblockUser(id)), { capped: false });
    } catch {
      throw new SidecarError('not_allowed', 'Zalo refused to change the block');
    }
    return { status: 'done' };
  }

  /** Leave a group (Eve's Hộp thư "Rời nhóm", owner only). Paced, not counted. */
  async leaveGroup(groupId) {
    const api = this.requireLogin();
    const id = checkThread(groupId);
    try {
      await this.limiter.schedule(() => api.leaveGroup(id), { capped: false });
    } catch {
      throw new SidecarError('not_allowed', 'Zalo refused to leave the group');
    }
    this.contacts.delete(id);
    return { status: 'done' };
  }

  /** Friend requests waiting on this account, with the introduction each one carries. */
  async friendRequests() {
    const api = this.requireLogin();
    let raw;
    try {
      raw = await api.getFriendRecommendations();
    } catch {
      throw new SidecarError('not_allowed', 'Zalo did not list the friend requests');
    }
    const items = Array.isArray(raw?.recommItems) ? raw.recommItems : [];
    const requests = items
      .map((item) => item?.dataInfo)
      .filter((d) => d && d.recommType === RECEIVED_FRIEND_REQUEST && THREAD_ID.test(String(d.userId ?? '')))
      .slice(0, 100)
      .map((d) => ({
        user_id: String(d.userId),
        name: clip(d.displayName || d.zaloName || '', 100),
        message: clip(d.recommInfo?.message || '', 500),
        at: Number.isFinite(d.recommTime) ? new Date(d.recommTime).toISOString() : null,
      }));
    return { requests };
  }

  /** Accept one friend request. The person reached out, so the chatbot may answer them for
   * the next 24 hours like a chat that wrote. Paced, not counted. */
  async acceptFriend(userId) {
    const api = this.requireLogin();
    const id = checkThread(userId);
    try {
      await this.limiter.schedule(() => api.acceptFriendRequest(id), { capped: false });
    } catch {
      throw new SidecarError('not_allowed', 'Zalo refused to accept the request');
    }
    const now = this.now();
    note(this.contacts, id, { type: 'user', at: now }, now);
    this.friends = null;
    return { status: 'done' };
  }

  /** The photo, voice, video or file of a kept message: { name, content_type, size, data }. */
  async media(threadId, msgId) {
    this.requireLogin();
    const id = checkThread(threadId);
    const m = await this.stored(id, msgId);
    const url = m.attachment?.url ?? (m.kind === 'photo' ? m.attachment?.thumb : null);
    if (!MEDIA_KINDS.has(m.kind ?? 'text') || !url) throw new SidecarError('not_found', 'this message has no media');
    const got = await this.fetch(url, { maxBytes: this.mediaMaxBytes });
    return {
      kind: m.kind,
      name: m.attachment?.name ?? null,
      ext: m.attachment?.ext ?? null,
      content_type: got.content_type,
      size: got.size,
      at: m.at,
      sender_id: m.sender_id,
      data: got.data.toString('base64'),
    };
  }

  /** The small picture of a chat (a group's photo or a person's avatar) for Eve's chat list.
   * Only Zalo's own hosts are fetched, at most 300 KB, and only an image is passed on. */
  async avatar(threadId, type) {
    this.requireLogin();
    const id = checkThread(threadId);
    const url = await this.avatars.ensure(this.api, id, type);
    if (!url) throw new SidecarError('not_found', 'this chat has no picture');
    const host = hostOf(url);
    let got;
    try {
      got = await this.fetch(url, { maxBytes: AVATAR_MAX_BYTES });
    } catch (error) {
      // Logged (host only, never the address): a picture that exists but is not fetched was
      // silent until v0.1.6, so blank avatars could not be told apart from "no picture".
      log('info', 'avatar not fetched', { kind: type, host, reason: error?.code ?? error?.message });
      throw error;
    }
    // The bytes decide the type (v0.1.7): Zalo's picture hosts may label a JPEG "image/jpg" or
    // "application/octet-stream"; only a real JPEG, PNG, GIF or WebP passes.
    const kind = imageType(got.data);
    if (!kind || !AVATAR_TYPES.has(kind)) {
      log('info', 'avatar not an image', { kind: type, host, content_type: String(got.content_type ?? '').slice(0, 60), size: got.size });
      throw new SidecarError('media_unavailable', 'the picture is not an image');
    }
    return { content_type: kind, size: got.size, data: got.data.toString('base64') };
  }

  /** The name of a person (a chat whose name Eve does not know yet), from the friends' list when
   * the person is a friend, else from Zalo's profile. { name } ("" when unknown). */
  async profile(threadId) {
    const api = this.requireLogin();
    const id = checkThread(threadId);
    try {
      const friend = (await this.friendList()).find((f) => f.id === id);
      if (friend?.name) return { name: friend.name };
    } catch (error) {
      log('warning', 'friend list failed', { error: error?.name });
    }
    const got = await this.profiles.ensure(api, id);
    return { name: got?.name ?? '' };
  }

  /** Friends' aliases (tên gợi nhớ) as kept here, all or one person's. ``refresh`` (Eve opened a
   * conversation) pulls from Zalo when the copy is older than a minute; otherwise only a copy
   * older than 15 minutes is pulled again. */
  async aliasList(userId = null, refresh = false) {
    const api = this.requireLogin();
    const id = userId === null || userId === undefined ? null : checkThread(userId);
    await this.aliases.refresh(api, { force: refresh });
    return this.aliases.snapshot(id);
  }

  /** Set (or, with an empty alias, remove) a friend's alias on Zalo: the owner renamed the
   * customer in Eve's Hội thoại. Zalo keeps aliases for friends only, so a person known not to be
   * a friend is answered "not_friend" without asking Zalo. Paced, not counted. */
  async setAlias(userId, alias) {
    const api = this.requireLogin();
    const id = checkThread(userId);
    const clean = cleanAlias(alias);
    try {
      const friends = await this.friendList();
      if (friends.length && !friends.some((f) => f.id === id)) return { status: 'not_friend' };
    } catch (error) {
      log('warning', 'friend list failed', { error: error?.name });
    }
    if (!clean && !this.aliases.known.has(id) && this.aliases.fetchedAt !== null) return { status: 'done' };
    try {
      await this.limiter.schedule(() => (clean ? api.changeFriendAlias(clean, id) : api.removeFriendAlias(id)), { capped: false });
    } catch (error) {
      log('info', 'alias not changed', { error: error?.code ?? error?.name });
      // Only Zalo saying no for good is "not_allowed" (Eve keeps the name in Eve only); a
      // timeout, the network, a rate limit or an expired session is "retry_later", which Eve
      // tries again on its next rounds (a few times at most).
      if (aliasRefused(error)) throw new SidecarError('not_allowed', 'Zalo refused to change the alias');
      throw new SidecarError('retry_later', 'the alias could not be changed now');
    }
    this.aliases.note(id, clean);
    return { status: 'done' };
  }

  /** Note a sender for the 24-hour reply window; old and excess entries are dropped. */
  remember(threadId) {
    const now = this.now();
    note(this.recent, threadId, now, now);
  }

  async send(threadId, text) {
    if (!this.api) throw new SidecarError('not_logged_in', 'the Zalo account is not logged in');
    const seen = this.recent.get(String(threadId));
    if (!seen || seen < this.now() - REPLY_WINDOW_MS) {
      throw new SidecarError('not_allowed', 'only replies to accounts that wrote in the last 24 hours');
    }
    if (typeof text !== 'string' || !text.trim() || text.length > MAX_TEXT) {
      throw new SidecarError('invalid_text', `text must be 1..${MAX_TEXT} characters`);
    }
    await this.inTurn((api) => api.sendMessage({ msg: text }, String(threadId), ThreadType.User));
    return { status: 'sent' };
  }

  async logout() {
    // Cancel a QR login still waiting for a scan, so a later scan cannot log in again.
    this.loginGeneration += 1;
    this.loginRunning = false;
    clearTimeout(this.reconnectTimer);
    this.abortLogin?.();
    this.abortLogin = null;
    this.api?.listener?.stop?.();
    this.api = null;
    this.replayGeneration += 1;
    this.forget();
    await this.syncLog?.disconnected();
    await this.store.clear();
    await this.report('logged_out', { reason: 'logout' });
    return { status: 'logged_out' };
  }
}

/** Put ``key`` last in ``map`` (newest); drop entries older than 24 hours or beyond 10,000. */
function note(map, key, value, now) {
  map.delete(key);
  map.set(key, value);
  for (const [id, seen] of map) {
    const at = typeof seen === 'number' ? seen : seen.at;
    if (at >= now - REPLY_WINDOW_MS && map.size <= MAX_RECENT) break;
    map.delete(id); // Map keeps insertion order: oldest first
  }
}

function idOf(api) {
  return String(api.getOwnId?.() ?? '');
}

function isNoise(entry) {
  if (entry.kind === 'sticker') return true;
  const text = entry.kind === 'text' ? String(entry.text ?? '') : '';
  return text.length > 0 && text.length < 3 && /^[\s\p{Extended_Pictographic}\u200d\ufe0f]*$/u.test(text);
}

function checkThread(value) {
  const id = String(value ?? '');
  if (!THREAD_ID.test(id)) throw new SidecarError('invalid_text', 'bad thread id');
  return id;
}

/** Text styles a model asked for, kept only when valid and inside the text (Zalo rejects the
 * whole message for one style past its end). */
function cleanStyles(styles, length) {
  if (!Array.isArray(styles)) return [];
  return styles
    .slice(0, 100)
    .filter((x) => x && STYLES.has(x.st) && Number.isInteger(x.start) && Number.isInteger(x.len) && x.start >= 0 && x.len > 0 && x.start + x.len <= length)
    .map((x) => ({ start: x.start, len: x.len, st: x.st }));
}

/** A file name Zalo shows: no path, no control or direction characters, an extension, at most 120 chars. */
export function cleanFilename(value) {
  const base = String(value ?? '').split(/[\\/]/).pop().replace(/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}<>:"|?*]/gu, '').trim();
  if (!/^[^.].*\.[A-Za-z0-9]{1,10}$/.test(base) || base.length > 120) return null;
  return base;
}

/** The image type a picture's first bytes show (JPEG, PNG, GIF, WebP), or null. */
export function imageType(data) {
  const b = Buffer.isBuffer(data) ? data : Buffer.alloc(0);
  if (b.length >= 3 && b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) return 'image/jpeg';
  if (b.length >= 8 && b.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))) return 'image/png';
  if (b.length >= 6 && (b.subarray(0, 6).toString('latin1') === 'GIF87a' || b.subarray(0, 6).toString('latin1') === 'GIF89a')) return 'image/gif';
  if (b.length >= 12 && b.subarray(0, 4).toString('latin1') === 'RIFF' && b.subarray(8, 12).toString('latin1') === 'WEBP') return 'image/webp';
  return null;
}

function hostOf(url) {
  try {
    return new URL(String(url)).hostname.slice(0, 100);
  } catch {
    return '';
  }
}
