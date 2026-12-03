// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Glue between the Zalo client (zca-js) and Eve. Safeguards for an unofficial API (risk R02):
// - only private 1:1 text is forwarded; groups, own messages and attachments are not read;
// - Eve can reply only to accounts that wrote to us in the last 24 hours (no cold outreach,
//   no bulk messaging, even if Eve were compromised);
// - outgoing messages are paced by SendLimiter;
// - login data is kept only encrypted (CredentialStore).
// Several accounts (M12a, Trung 03/12): one Bridge per Zalo account (AccountManager). Only the
// account marked for chat talks to Eve as a channel; every account keeps a short buffer of the
// text it received, which Eve's Zalo tools read, and can send when the owner allows the tool.

import { log } from './log.js';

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
const QR_MAX_CHARS = 200_000;
const MAX_RECENT = 10_000;
const BUFFER_MAX = 500;
const BUFFER_AGE_MS = 2 * 3_600_000;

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
  constructor({ createZalo, store, eve, limiter, now = () => Date.now(), id = 'main', chat = true, onChange = () => {} }) {
    this.id = id;
    this.chat = chat;
    this.onChange = onChange;
    this.qr = null;
    this.reason = null;
    this.displayName = null;
    this.ownId = null;
    this.buffer = [];
    this.seq = 0;
    this.createZalo = createZalo;
    this.store = store;
    this.eve = eve;
    this.limiter = limiter;
    this.now = now;
    this.api = null;
    this.state = 'logged_out';
    this.loginRunning = false;
    this.loginGeneration = 0;
    this.recent = new Map();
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
    const credentials = await this.store.load();
    if (!credentials) {
      await this.report('logged_out');
      return;
    }
    try {
      this.attach(await this.createZalo().login(credentials));
      await this.learnSelf();
      await this.report('logged_in');
    } catch (error) {
      log('warning', 'saved login rejected', { error: error?.name });
      await this.report('logged_out', { reason: 'session_expired' });
    }
  }

  /** Start a QR login. QR images go to Eve, which shows them in the web UI. */
  async loginQR() {
    if (this.loginRunning) throw new SidecarError('busy', 'a login is already running');
    if (this.api) throw new SidecarError('logged_in', 'already logged in; log out first');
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
    this.buffer = [];
    await this.store.clear();
    await this.report('error', { reason });
  }

  attach(api) {
    this.api = api;
    api.listener.on('message', (message) => {
      this.onMessage(message).catch((error) => log('warning', 'forward failed', { error: error?.code ?? error?.message }));
    });
    api.listener.on('closed', (code) => {
      log('warning', 'zalo connection closed', { code });
      this.api = null;
      void this.report('logged_out', { reason: `closed_${code}` });
    });
    api.listener.on('error', (error) => log('warning', 'zalo listener error', { error: error?.name }));
    api.listener.start({ retryOnClose: true });
  }

  async onMessage(message) {
    if (!message || message.isSelf) return;
    const data = message.data ?? {};
    const text = typeof data.content === 'string' ? data.content : null;
    if (text) this.keep(message, data, text);
    if (!this.chat || message.type !== ThreadType.User) return;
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

  /** Keep received text for the Zalo tools: at most 500 messages, none older than 2 hours. */
  keep(message, data, text) {
    const now = this.now();
    this.buffer.push({
      seq: ++this.seq,
      at: new Date(now).toISOString(),
      thread_id: String(message.threadId),
      thread_type: message.type === ThreadType.Group ? 'group' : 'user',
      sender_id: String(data.uidFrom ?? message.threadId),
      sender_name: String(data.dName ?? '').slice(0, 100),
      text: text.slice(0, 4000),
    });
    const oldest = now - BUFFER_AGE_MS;
    while (this.buffer.length > BUFFER_MAX || (this.buffer[0] && Date.parse(this.buffer[0].at) < oldest)) {
      this.buffer.shift();
    }
  }

  /** Buffered messages after ``since`` (a seq), newest last; one thread when given. */
  messages({ threadId = null, since = 0, limit = 50 } = {}) {
    const max = Math.max(1, Math.min(Number(limit) || 50, 100));
    const picked = this.buffer.filter(
      (m) => m.seq > (Number(since) || 0) && (!threadId || m.thread_id === String(threadId)),
    );
    return { messages: picked.slice(-max), cursor: this.seq };
  }

  /** Friends and the chats seen lately, filtered by a name fragment. */
  async threads(query = '') {
    if (!this.api) throw new SidecarError('not_logged_in', 'the Zalo account is not logged in');
    const fold = (value) => String(value ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/gi, 'd').toLowerCase();
    const wanted = fold(query).trim();
    const seen = new Map();
    for (const m of [...this.buffer].reverse()) {
      if (!seen.has(m.thread_id)) {
        seen.set(m.thread_id, { thread_id: m.thread_id, thread_type: m.thread_type, name: m.thread_type === 'user' ? m.sender_name : '', last_at: m.at });
      }
    }
    try {
      const friends = (await this.api.getAllFriends?.()) ?? [];
      for (const f of Array.isArray(friends) ? friends : []) {
        const id = String(f?.userId ?? '');
        if (!id) continue;
        const name = String(f.displayName || f.zaloName || '').slice(0, 100);
        const known = seen.get(id);
        if (known) known.name ||= name;
        else seen.set(id, { thread_id: id, thread_type: 'user', name, last_at: null });
      }
    } catch (error) {
      log('warning', 'friend list failed', { error: error?.name });
    }
    const all = [...seen.values()].filter((t) => !wanted || fold(t.name).includes(wanted) || t.thread_id === wanted);
    return { threads: all.slice(0, 50) };
  }

  /** Send for a Zalo tool. Eve asks the owner first (the tool is at Toàn quyền); pacing and the
   * hourly cap still apply. */
  async sendTo(threadId, text, threadType = 'user') {
    if (!this.api) throw new SidecarError('not_logged_in', 'the Zalo account is not logged in');
    if (!/^[0-9]{1,40}$/.test(String(threadId ?? ''))) throw new SidecarError('invalid_text', 'bad thread id');
    if (typeof text !== 'string' || !text.trim() || text.length > MAX_TEXT) {
      throw new SidecarError('invalid_text', `text must be 1..${MAX_TEXT} characters`);
    }
    const api = this.api;
    const type = threadType === 'group' ? ThreadType.Group : ThreadType.User;
    await this.limiter.schedule(() => api.sendMessage({ msg: text }, String(threadId), type));
    return { status: 'sent' };
  }

  /** Note a sender for the 24-hour reply window; old and excess entries are dropped. */
  remember(threadId) {
    const now = this.now();
    this.recent.delete(threadId);
    this.recent.set(threadId, now);
    for (const [id, seen] of this.recent) {
      if (seen >= now - REPLY_WINDOW_MS && this.recent.size <= MAX_RECENT) break;
      this.recent.delete(id); // Map keeps insertion order: oldest first
    }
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
    const api = this.api;
    await this.limiter.schedule(() => api.sendMessage({ msg: text }, String(threadId), ThreadType.User));
    return { status: 'sent' };
  }

  async logout() {
    // Cancel a QR login still waiting for a scan, so a later scan cannot log in again.
    this.loginGeneration += 1;
    this.loginRunning = false;
    this.abortLogin?.();
    this.abortLogin = null;
    this.api?.listener?.stop?.();
    this.api = null;
    this.recent.clear();
    this.buffer = [];
    await this.store.clear();
    await this.report('logged_out', { reason: 'logout' });
    return { status: 'logged_out' };
  }
}
