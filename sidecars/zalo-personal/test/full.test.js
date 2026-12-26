// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// v0.0.3 Đợt 3, 3D: Zalo cá nhân đầy đủ (every message kind, reactions, group events, replay
// after a connect, sync log, search, labels, join requests, files, media, live feed).
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { appendFile, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

import { AccountManager } from '../src/accounts.js';
import { Bridge, ThreadType, cleanFilename } from '../src/bridge.js';
import { MessageHistory } from '../src/history.js';
import { SendLimiter } from '../src/limiter.js';
import { allowedHost, fetchMedia, privateAddress } from '../src/media.js';
import {
  fold,
  fromGroupEvent,
  fromMessage,
  fromReaction,
  fromUndo,
  kindOf,
  labelsFrom,
  applyLabelOps,
  reactionCode,
  reviewOutcome,
} from '../src/normalize.js';
import { buildServer } from '../src/server.js';
import { signedHeaders } from '../src/signing.js';
import { CredentialStore } from '../src/store.js';
import { SyncLog } from '../src/synclog.js';

const SECRET = 'y'.repeat(40);
const T0 = Date.parse('2026-12-06T08:00:00Z');

class FakeListener extends EventEmitter {
  start() {
    this.started = true;
  }
  stop() {
    this.stopped = true;
  }
}

function fakeApi() {
  const api = { listener: new FakeListener(), sent: [], reactions: [], typing: [] };
  api.sendMessage = async (content, threadId, type) => {
    api.sent.push({ content, threadId, type });
    return { message: { msgId: 77 } };
  };
  api.addReaction = async (icon, dest) => api.reactions.push({ icon, dest });
  api.sendTypingEvent = async (threadId, type) => api.typing.push({ threadId, type });
  api.getAllFriends = async () => [{ userId: '42', displayName: 'Chị Hà' }];
  return api;
}

const instant = () => new SendLimiter({ minIntervalMs: 0, jitterMs: 0, sleep: async () => {} });

async function tmp(prefix) {
  return mkdtemp(join(tmpdir(), prefix));
}

function text(threadId, msgId, content, extra = {}) {
  return {
    type: extra.group ? ThreadType.Group : ThreadType.User,
    threadId,
    isSelf: extra.self === true,
    data: { msgId, cliMsgId: `c${msgId}`.replace('c', '9'), uidFrom: extra.from ?? threadId, dName: extra.name ?? 'Khách', content, ts: String(extra.ts ?? T0), msgType: 'webchat', ...extra.data },
  };
}

async function bridgeWith({ now = () => T0, history = null, syncLog = null, fetch, chat = false } = {}) {
  const feed = [];
  const bridge = new Bridge({
    store: new CredentialStore(await tmp('zs-'), SECRET),
    eve: { events: [], async event(e) { this.events.push(e); return 200; } },
    limiter: instant(),
    now,
    chat,
    history,
    syncLog,
    onFeed: (kind) => feed.push(kind),
    replayTimeoutMs: 50,
    fetch,
  });
  bridge.feedSeen = feed;
  return bridge;
}

test('normalize: every message kind, quote, mentions, own messages', () => {
  const photo = fromMessage({
    type: ThreadType.Group,
    threadId: '900',
    isSelf: false,
    data: {
      msgId: '1001',
      cliMsgId: '2001',
      uidFrom: '5',
      dName: 'An',
      msgType: 'chat.photo',
      ts: String(T0),
      content: { title: 'ảnh', href: 'https://f21-zpc.zdn.vn/a.jpg', thumb: 'https://f21-zpc.zdn.vn/t.jpg', params: '{"hd":"https://f21-zpc.zdn.vn/hd.jpg"}' },
      quote: { ownerId: '7', fromD: 'Bình', msg: 'giá bao nhiêu?', globalMsgId: 999 },
      mentions: [{ uid: '42', pos: 0, len: 3 }, { uid: '../x' }],
    },
  });
  assert.equal(photo.kind, 'photo');
  assert.equal(photo.attachment.url, 'https://f21-zpc.zdn.vn/a.jpg');
  assert.deepEqual(photo.reply_to, { msg_id: '999', sender_id: '7', sender_name: 'Bình', text: 'giá bao nhiêu?' });
  assert.deepEqual(photo.mentions, ['42']);
  assert.equal(photo.at, new Date(T0).toISOString());
  const file = fromMessage({ type: 0, threadId: '42', isSelf: true, data: { msgId: '3', msgType: 'share.file', content: { title: 'bao-gia.pdf', href: 'http://evil/x', params: '{"fileSize":"1234","fileExt":"pdf"}' } } }, T0);
  assert.equal(file.kind, 'file');
  assert.equal(file.from_self, true);
  assert.equal(file.attachment.url, null, 'http links are not kept as media');
  assert.equal(file.attachment.size, 1234);
  assert.equal(file.sender_id, '42');
  assert.equal(kindOf('chat.sticker', {}), 'sticker');
  assert.equal(kindOf('chat.voice', {}), 'voice');
  assert.equal(kindOf('weird', {}), 'other');
  assert.equal(fromMessage({ type: 0, threadId: 'abc', data: {} }), null, 'a bad thread id is dropped');
});

test('normalize: reactions, recalls, group events, labels, outcomes', () => {
  const r = fromReaction({ threadId: '42', isGroup: false, isSelf: false, data: { msgId: '5', uidFrom: '42', ts: String(T0), content: { rIcon: '/-heart', rMsg: [{ gMsgID: '1001', cMsgID: '2001' }] } } });
  assert.equal(r.kind, 'reaction');
  assert.deepEqual(r.reaction, { name: 'heart', code: '/-heart', removed: false });
  assert.deepEqual(r.target, { msg_id: '1001', cli_msg_id: '2001' });
  const off = fromReaction({ threadId: '42', data: { content: { rIcon: '', rMsg: [{ gMsgID: '1' }] } } });
  assert.equal(off.reaction.removed, true);
  const u = fromUndo({ threadId: '42', isGroup: false, data: { msgId: '6', content: { globalMsgId: 1001, cliMsgId: 2001 } } });
  assert.equal(u.kind, 'undo');
  assert.equal(u.target.msg_id, '1001');
  const joins = fromGroupEvent({ type: 'join', threadId: '900', data: { sourceId: '1', groupName: 'Khách VIP', time: String(T0), updateMembers: [{ id: '50', dName: 'Mới' }, { id: 'me' }, { id: '1' }] } }, '1');
  assert.deepEqual(joins.map((j) => [j.kind, j.sender_id, j.sender_name, j.group_name]), [['group.join', '50', 'Mới', 'Khách VIP']], 'own join skipped');
  assert.equal(joins[0].actor_id, '1');
  const asks = fromGroupEvent({ type: 'join_request', threadId: '900', data: { uids: ['60', '61', 'bad'], time: String(T0) } });
  assert.deepEqual(asks.map((a) => a.sender_id), ['60', '61']);
  assert.deepEqual(fromGroupEvent({ type: 'update_board', threadId: '900', data: {} }), []);
  const labels = labelsFrom({ labelData: [{ id: 2, text: 'Khách', offset: 2, conversations: ['42', 'g900', '42', 'x'] }, { id: 1, text: 'Nhà', offset: 1, conversations: [] }, { text: '  ' }] });
  assert.deepEqual(labels.map((l) => l.name), ['Nhà', 'Khách']);
  assert.deepEqual(labels[1].threads, [{ thread_id: '42', thread_type: 'user' }, { thread_id: '900', thread_type: 'group' }]);
  assert.deepEqual([0, 170, 178, 166, 9].map(reviewOutcome), ['done', 'not_pending', 'already_member', 'no_permission', 'error_9']);
  assert.equal(reactionCode('heart'), '/-heart');
  assert.equal(reactionCode('👍'), '/-strong');
  assert.equal(reactionCode('none'), '');
  assert.equal(reactionCode('<script>'), null);
  assert.equal(fold('Đặng Thị Hà'), 'dang thi ha');
});

test('history query: filters, text search, paging back, find', async () => {
  let now = T0;
  const h = new MessageHistory(await tmp('zq-'), SECRET, { now: () => now, label: 'a' });
  const rows = [
    { seq: 1, at: new Date(T0 - 3 * 86_400_000).toISOString(), thread_id: '42', sender_id: '42', sender_name: 'Hà', text: 'Báo giá nhé', kind: 'text', msg_id: '1' },
    { seq: 2, at: new Date(T0 - 2 * 86_400_000).toISOString(), thread_id: '900', sender_id: '42', sender_name: 'Hà', text: 'ảnh', kind: 'photo', msg_id: '2' },
    { seq: 3, at: new Date(T0 - 86_400_000).toISOString(), thread_id: '900', sender_id: '5', sender_name: 'An', text: 'ok', kind: 'text', msg_id: '3' },
    { seq: 4, at: new Date(T0).toISOString(), thread_id: '900', sender_id: '60', sender_name: '', text: '[join]', kind: 'group.join', msg_id: null },
  ];
  for (const r of rows) await h.append(r);
  assert.deepEqual((await h.query({ senderId: '42' })).messages.map((m) => m.seq), [1, 2], 'one person across chats');
  assert.deepEqual((await h.query({ text: 'bao gia' })).messages.map((m) => m.seq), [1], 'accents ignored');
  assert.deepEqual((await h.query({ from: T0 - 2.5 * 86_400_000, until: T0 - 1 })).messages.map((m) => m.seq), [2, 3]);
  assert.deepEqual((await h.query({ kinds: ['group.join'] })).messages.map((m) => m.seq), [4]);
  const page = await h.query({ limit: 2 });
  assert.deepEqual(page.messages.map((m) => m.seq), [3, 4]);
  assert.equal(page.has_more, true);
  const back = await h.query({ limit: 2, before: 3 });
  assert.deepEqual(back.messages.map((m) => m.seq), [1, 2]);
  assert.equal(back.has_more, false);
  assert.equal((await h.find('900', '3')).text, 'ok');
  assert.equal(await h.find('42', '3'), null, 'a message id is looked up in its own thread');
  assert.ok((await h.recentIds(24)).includes('photo:2'));
  assert.deepEqual(await h.recentIds(24 * 5, 1), ['text:3'], 'capped to the newest');
  now += 40 * 86_400_000;
  assert.equal((await h.query({})).messages.length, 0, 'retention applies to searches');
});

test('sync log: gaps after a drop or a restart, recovered by the replay', async () => {
  let now = T0;
  const path = join(await tmp('zl-'), 'sync.json');
  const log = new SyncLog(path, { now: () => now });
  assert.equal(await log.connected(), null, 'the first connect starts coverage');
  assert.equal(log.status().complete, true);
  now += 60_000;
  await log.disconnected();
  now += 2_000;
  assert.equal(await log.connected(), null, 'a 2-second drop is not a gap');
  now += 10_000;
  await log.disconnected();
  assert.equal(log.status().complete, false, 'while down, coverage is open');
  now += 120_000;
  const gap = await log.connected();
  assert.ok(gap);
  assert.equal(log.status().complete, false);
  await log.replayed([{ oldest: gap.from - 1, exhausted: false }, { oldest: null, exhausted: true }]);
  assert.equal(log.status().complete, true, 'the replay reached back past the gap');
  assert.equal(log.status(T0 - 86_400_000).complete, false, 'before coverage began is unknown');
  // A restart: the gap starts at the last heartbeat on disk.
  now += 30_000;
  await log.beat();
  now += 600_000;
  const again = new SyncLog(path, { now: () => now });
  const restart = await again.connected();
  assert.equal(restart.to - restart.from, 600_000);
  assert.equal(again.status().gaps.length, 1);
  assert.match(await readFile(path, 'utf8'), /tracking_since/);
});

test('bridge: kinds kept, own messages and reactions not forwarded to the channel, feed woken', async () => {
  const bridge = await bridgeWith({ chat: true });
  const api = fakeApi();
  bridge.attach(api);
  await bridge.onMessage(text('42', '1001', 'chào'));
  await bridge.onMessage(text('42', '1002', 'mine', { self: true }));
  await bridge.onMessage({ ...text('42', '1003', null), data: { msgId: '1003', msgType: 'chat.sticker', content: { id: 1 }, ts: String(T0) } });
  api.listener.emit('reaction', { threadId: '42', isGroup: false, data: { msgId: '8', uidFrom: '42', content: { rIcon: '/-strong', rMsg: [{ gMsgID: '1002', cMsgID: '91002' }] } } });
  await new Promise((r) => setImmediate(r));
  await bridge.onMessage(text('42', '1004', '👍'));
  const { messages } = await bridge.messages({});
  assert.deepEqual(messages.map((m) => m.kind), ['text', 'text', 'reaction'], 'stickers and emoji scraps are not new messages');
  const all = await bridge.historyQuery({ threadId: '42' });
  assert.deepEqual(all.messages.map((m) => m.kind), ['text', 'text', 'sticker', 'reaction', 'text'], 'the history keeps them');
  assert.equal(bridge.eve.events.filter((e) => e.type === 'message').length, 3, 'own message and reaction are not chat');
  assert.deepEqual(bridge.feedSeen, ['text', 'text', 'reaction']);
  await bridge.onMessage(text('42', '1001', 'chào'));
  assert.equal((await bridge.messages({})).messages.length, 3, 'the same message id is kept once');
  // mark_read: later reads without since start after it.
  const read = bridge.markRead(messages[1].seq);
  assert.equal(read.discarded, 2);
  assert.deepEqual((await bridge.messages({})).messages.map((m) => m.kind), ['reaction']);
  assert.equal((await bridge.historyQuery({})).messages.length, 3, 'memory dropped what was read');
});

test('bridge: replay after the first connect and after a drop, deduplicated, sync recovered', async () => {
  let now = T0;
  const dir = await tmp('zr-');
  const history = new MessageHistory(join(dir, 'h'), SECRET, { now: () => now, label: 'a' });
  const syncLog = new SyncLog(join(dir, 'sync.json'), { now: () => now });
  const bridge = await bridgeWith({ now: () => now, history, syncLog });
  const api = fakeApi();
  const pages = { 0: [[text('42', '11', 'cũ 1', { ts: T0 - 86_400_000 }), text('42', '12', 'cũ 2', { ts: T0 - 3_600_000 })], []], 1: [[]] };
  api.listener.requestOldMessages = (type, cursor) => {
    const batch = pages[type].shift() ?? [];
    setImmediate(() => api.listener.emit('old_messages', batch, type));
    assert.ok(cursor === null || cursor === '12');
  };
  bridge.attach(api);
  await bridge.onConnected(api);
  let all = await bridge.messages({ since: 0 });
  assert.deepEqual(all.messages.map((m) => [m.msg_id, m.replayed, m.recovered]), [['11', true, undefined], ['12', true, undefined]]);
  assert.deepEqual(bridge.feedSeen, [], 'old history does not wake the feed');
  assert.equal(syncLog.status().complete, true);
  // A drop of 10 minutes; the replay brings one message from the drop and repeats an old one.
  now += 60_000;
  await bridge.onMessage(text('42', '13', 'live'));
  now += 60_000;
  await bridge.onDropped();
  now += 600_000;
  pages[0] = [[text('42', '12', 'cũ 2', { ts: T0 - 3_600_000 }), text('42', '14', 'trong lúc mất kết nối', { ts: now - 300_000 })], []];
  pages[1] = [[]];
  await bridge.onConnected(api);
  all = await bridge.messages({ since: 0 });
  assert.deepEqual(all.messages.map((m) => m.msg_id), ['11', '12', '13', '14']);
  assert.equal(all.messages[3].recovered, true);
  assert.deepEqual(bridge.feedSeen, ['text', 'text']);
  assert.equal(all.sync.complete, true, 'the replay covered the drop');
});

test('R3A-01: a restart within seconds of the last heartbeat is caught up too', async () => {
  let now = T0;
  const dir = await tmp('zb-');
  const start = async () => {
    const history = new MessageHistory(join(dir, 'h'), SECRET, { now: () => now, label: 'a' });
    const bridge = await bridgeWith({ now: () => now, history, syncLog: new SyncLog(join(dir, 'sync.json'), { now: () => now }) });
    const api = fakeApi();
    api.asked = 0;
    api.batches = { 0: [], 1: [] };
    api.listener.requestOldMessages = (type) => {
      api.asked += 1;
      setImmediate(() => api.listener.emit('old_messages', api.batches[type].shift() ?? [], type));
    };
    bridge.attach(api);
    return { bridge, api };
  };
  const first = await start();
  await first.bridge.onConnected(first.api);
  now += 60_000;
  await first.bridge.syncLog.beat();
  // Stopped half a second after the beat, a message is written, up again 2 seconds after the beat.
  now += 2000;
  const { bridge, api } = await start();
  api.batches[0] = [[text('42', '21', 'lúc đang khởi động lại', { ts: now - 1000 })]];
  await bridge.onConnected(api);
  const { messages, sync } = await bridge.messages({ since: 0 });
  assert.deepEqual(messages.map((m) => [m.msg_id, m.recovered]), [['21', true]]);
  assert.deepEqual(bridge.feedSeen, ['text']);
  assert.equal(sync.complete, true);
  const asked = api.asked;
  await bridge.onConnected(api);
  assert.equal(api.asked, asked, 'later connects replay only after a drop');
});

test('R4-01: what waits goes on after a reconnect of the same account, never from another one', async () => {
  const opened = [];
  const login = (own) => Object.assign(fakeApi(), { getOwnId: () => own });
  for (const [own, sent] of [['700', 1], ['900', 0]]) {
    const bridge = await bridgeWith({});
    bridge.limiter = new SendLimiter({ minIntervalMs: 1, jitterMs: 0, sleep: () => new Promise((resolve) => opened.push(resolve)) });
    bridge.limiter.last = Date.now() + 60_000;
    const [first, second] = [login('700'), login(own)];
    bridge.attach(first);
    const waiting = bridge.sendTo('42', 'Dạ còn', 'user', { purpose: 'owner' });
    while (!opened.length) await new Promise((resolve) => setTimeout(resolve, 5));
    bridge.api = null; // Zalo closed the session
    bridge.attach(second);
    opened.shift()();
    if (sent) await waiting;
    else await assert.rejects(waiting, { code: 'account_changed' });
    assert.deepEqual([first.sent.length, second.sent.length], [0, sent]);
  }
});

test('bridge: a read that is up to date comes from memory, the day files only when it must (v0.1.34)', async () => {
  let now = T0;
  const dir = await tmp('zm-');
  const open = () => new MessageHistory(dir, SECRET, { now: () => now, label: 'a' });
  const history = open();
  let files = 0;
  const query = history.query.bind(history);
  history.query = (filter) => {
    files += 1;
    return query(filter);
  };
  const ids = (read) => read.messages.map((m) => m.msg_id);
  // Written by an earlier run of the sidecar, not read by Eve yet.
  const before = await bridgeWith({ now: () => now, history: open() });
  before.attach(fakeApi());
  await before.onMessage(text('42', '1', 'trước khi khởi động lại'));
  now += 60_000;
  const bridge = await bridgeWith({ now: () => now, history });
  bridge.attach(fakeApi());
  let read = await bridge.messages({ since: 1 });
  assert.deepEqual(ids(read), ['1']);
  read = await bridge.messages({ since: read.cursor });
  assert.deepEqual([ids(read), files], [[], 2]);
  // Nothing more in the files: idle reads and new messages come from memory.
  for (const id of ['2', '3', '4']) {
    now += 1000;
    await bridge.onMessage(text('42', id, `tin số ${id}`));
    read = await bridge.messages({ since: read.cursor });
    assert.deepEqual(ids(read), [id]);
    assert.deepEqual(ids(await bridge.messages({ since: read.cursor })), []);
  }
  assert.equal(files, 2);
  // zalo_mark_read empties the memory: an older position is answered from the files, in full.
  const mark = read.cursor;
  bridge.markRead(mark);
  assert.deepEqual(ids(await bridge.messages({ since: 1 })), ['1', '2', '3', '4']);
  assert.equal(files, 3);
  assert.deepEqual(ids(await bridge.messages({ since: mark })), []);
  assert.equal(files, 3);
  // The same for what left the memory by age.
  now += 60_000;
  await bridge.onMessage(text('42', '5', 'sắp cũ', { ts: now }));
  now += 3 * 3_600_000;
  assert.deepEqual(ids(await bridge.messages({ since: mark })), ['5']);
  assert.equal(files, 4);
});

test('bridge: a message that comes while the files are read is not skipped (v0.1.34)', async () => {
  let now = T0;
  const history = new MessageHistory(await tmp('zw-'), SECRET, { now: () => now, label: 'a' });
  const bridge = await bridgeWith({ now: () => now, history });
  bridge.attach(fakeApi());
  const query = history.query.bind(history);
  history.query = async (filter) => {
    const found = await query(filter);
    now += 1000;
    history.query = query;
    await bridge.onMessage(text('42', '9', 'đến đúng lúc đang đọc'));
    return found;
  };
  const read = await bridge.messages({ since: 1 });
  assert.deepEqual(read.messages, []);
  assert.deepEqual((await bridge.messages({ since: read.cursor })).messages.map((m) => m.msg_id), ['9']);
});

test('server: chatbots read oldest first, every message once: a backlog, one during the read, a full day (v0.1.34)', async () => {
  let clock = T0 - 86_400_000;
  const dir = await tmp('zb-');
  const id = 'a'.repeat(12);
  await writeFile(join(dir, 'accounts.json'), JSON.stringify({ v: 1, accounts: [{ id }] }));
  const run = async () => {
    const accounts = new AccountManager({ dir, secret: SECRET, createZalo: () => ({}), eve: { async event() { return 200; } }, limiterFor: instant, now: () => clock });
    await accounts.load();
    const { bridge } = accounts.entry(id);
    bridge.attach(fakeApi());
    return { accounts, bridge };
  };
  const first = (await run()).bridge;
  // Yesterday and today, before a restart of the sidecar, in a group and a private chat.
  let next = 1;
  const send = async (bridge) => {
    clock += 1000;
    await bridge.onMessage(text(next % 3 ? '42' : '7', String(next), `tin số ${next}`, { ts: clock, group: next % 3 === 0 }));
    next += 1;
  };
  await send(first);
  const start = first.seq;
  for (let i = 0; i < 124; i += 1) await send(first);
  clock = T0;
  for (let i = 0; i < 126; i += 1) await send(first);

  const { accounts, bridge } = await run();
  const server = buildServer({ accounts, secret: SECRET });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const ask = async (extra) => {
    const path = '/accounts/messages';
    const body = JSON.stringify({ op: path, id, limit: 100, ...extra });
    const res = await fetch(`http://127.0.0.1:${server.address().port}${path}`, { method: 'POST', headers: signedHeaders(SECRET, body), body });
    assert.equal(res.status, 200);
    return res.json();
  };
  // The loop of eve.chatbots.zalo read_once.
  let cursor = start;
  const got = [];
  const readOnce = async () => {
    for (let page = 0; page < 20; page += 1) {
      const data = await ask({ since: cursor, oldest_first: true });
      got.push(...data.messages.map((m) => Number(m.msg_id)));
      cursor = Math.max(cursor, data.cursor);
      if (!data.has_more) return;
    }
  };
  const all = () => Array.from({ length: next - 2 }, (_, i) => i + 2);
  try {
    // 250 are waiting, and one more comes during each read of the files.
    const query = bridge.history.query.bind(bridge.history);
    let reads = 0;
    bridge.history.query = async (filter) => {
      reads += 1;
      const reading = query(filter);
      await send(bridge);
      return reading;
    };
    await readOnce();
    assert.equal(got.length, 250 + reads - 1);
    bridge.history.query = query;
    await readOnce();
    assert.deepEqual(got, all());
    // The day's file is full: what comes is in memory only, here more than one page of it, and
    // the last message the file took has left the memory already.
    await send(bridge);
    const file = join(dir, 'accounts', id, 'history', `${new Date(clock).toISOString().slice(0, 10)}.log`);
    await appendFile(file, `${'A'.repeat(16 * 1024 * 1024)}\n`);
    clock += 1.9 * 3_600_000;
    for (let i = 0; i < 150; i += 1) await send(bridge);
    clock += 0.15 * 3_600_000;
    await readOnce();
    assert.deepEqual(got, all());
    // Eve's Zalo tool, and an Eve from before v0.1.34: the newest ones, as before.
    const tool = await ask({ since: start });
    assert.deepEqual(tool.messages.map((m) => Number(m.msg_id)), all().slice(-100));
    assert.equal(tool.cursor, bridge.seq);
    assert.equal(tool.has_more, true);
  } finally {
    server.close();
  }
});

test('bridge: quote replies, styles, reactions, typing, files, all within the contact rules', async () => {
  const bridge = await bridgeWith();
  const api = fakeApi();
  bridge.attach(api);
  await bridge.onMessage(text('42', '1001', 'giá bao nhiêu?'));
  const sent = await bridge.sendTo('42', 'Dạ 100k', 'user', { replyTo: '1001', styles: [{ start: 3, len: 4, st: 'b' }, { start: 5, len: 50, st: 'b' }, { start: 0, len: 1, st: 'evil' }] });
  assert.equal(sent.msg_id, '77');
  const content = api.sent[0].content;
  assert.deepEqual(content.styles, [{ start: 3, len: 4, st: 'b' }], 'styles past the end or unknown are dropped');
  assert.equal(content.quote.msgId, '1001');
  assert.equal(content.quote.cliMsgId, '91001');
  assert.equal(content.quote.content, 'giá bao nhiêu?');
  await assert.rejects(bridge.sendTo('42', 'x', 'user', { replyTo: '5555' }), { code: 'not_found' });
  await bridge.react('42', 'user', '1001', '❤️');
  assert.deepEqual(api.reactions[0], { icon: '/-heart', dest: { data: { msgId: '1001', cliMsgId: '91001' }, threadId: '42', type: ThreadType.User } });
  await assert.rejects(bridge.react('42', 'user', '1001', 'bogus'), { code: 'invalid_text' });
  await bridge.react('777', 'user', '1', 'heart', '2'); // any chat (D2)
  await bridge.typing('42', 'user');
  assert.equal(api.typing.length, 1);
  await bridge.typing('777', 'user');
  assert.equal(api.typing.length, 2);
  // The owner's own reply goes out even when the message it would quote cannot be quoted or is not
  // kept here; a tool asking for that exact quote still hears why not (v0.1.25).
  await assert.rejects(bridge.sendTo('42', 'x', 'user', { replyTo: '5555' }), { code: 'not_found' });
  await bridge.sendTo('42', 'trả lời không trích dẫn', 'user', { replyTo: '5555', purpose: 'owner' });
  assert.equal(api.sent.at(-1).content.quote, undefined);
  assert.equal(api.sent.at(-1).content.msg, 'trả lời không trích dẫn');
  // The root cause of "invalid text" in a group: the last message was a link share, not text.
  await bridge.onMessage({ type: ThreadType.User, threadId: '42', isSelf: false, data: { msgId: '6001', cliMsgId: '96001', uidFrom: '42', dName: 'An', msgType: 'chat.recommended', ts: String(Date.now()), content: { title: 'liên kết', href: 'https://example.com/a', description: 'x' } } });
  await assert.rejects(bridge.sendTo('42', 'x', 'user', { replyTo: '6001' }), { code: 'invalid_text' });
  await bridge.sendTo('42', 'trả lời', 'user', { replyTo: '6001', purpose: 'owner' });
  assert.equal(api.sent.at(-1).content.quote, undefined);
  assert.equal(api.sent.at(-1).content.msg, 'trả lời');
  await bridge.sendFile('42', 'user', { name: '../../bao-gia.pdf', data: Buffer.from('%PDF').toString('base64'), caption: 'Báo giá' });
  const att = api.sent.at(-1).content.attachments[0];
  assert.equal(att.filename, 'bao-gia.pdf');
  assert.equal(att.metadata.totalSize, 4);
  // A picture goes with its size (v0.1.25): zca-js cannot read it from memory.
  const png = Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13]),
    Buffer.from('IHDR', 'latin1'),
    Buffer.from([0, 0, 1, 0x2c, 0, 0, 0, 0xc8, 8, 2, 0, 0, 0]),
  ]);
  await bridge.sendFile('42', 'user', { name: 'anh.png', data: png.toString('base64') });
  assert.deepEqual(api.sent.at(-1).content.attachments[0].metadata, { totalSize: png.length, width: 300, height: 200 });
  await bridge.sendFile('42', 'user', { name: 'hong.jpg', data: Buffer.from('not a picture').toString('base64') });
  assert.deepEqual(api.sent.at(-1).content.attachments[0].metadata, { totalSize: 13 });
  await assert.rejects(bridge.sendFile('42', 'user', { name: 'noext', data: 'QQ==' }), { code: 'invalid_text' });
  await assert.rejects(bridge.sendFile('42', 'user', { name: 'a.txt', data: '' }), { code: 'too_large' });
  assert.equal(cleanFilename('C:\\x\\y.docx'), 'y.docx');
  // No hourly cap on tools (D2): many actions in a row all go.
  for (let i = 0; i < 25; i += 1) await bridge.sendTo('42', `tin ${i}`);
  await bridge.react('42', 'user', '1001', 'like');
});

test('bridge: groups, labels, join requests and reviews', async () => {
  const bridge = await bridgeWith();
  const api = fakeApi();
  api.getAllGroups = async () => ({ gridVerMap: { 900: '1', bad: '1' } });
  api.getGroupInfo = async (ids) => ({ gridInfoMap: Object.fromEntries(ids.map((id) => [id, { name: 'Khách VIP Đà Nẵng', totalMember: 12 }])) });
  let labelCalls = 0;
  api.getLabels = async () => {
    labelCalls += 1;
    return { labelData: [{ id: 1, text: 'Khách', conversations: ['g900', '42'] }] };
  };
  api.getPendingGroupMembers = async () => ({ time: 1, users: [{ uid: '60', dpn: 'Người mới' }, { uid: 'x' }] });
  api.reviewPendingMemberRequest = async ({ members, isApprove }) => {
    assert.equal(isApprove, true);
    return Object.fromEntries(members.map((m, i) => [m, [0, 170][i] ?? 166]));
  };
  bridge.attach(api);
  const groups = await bridge.threads('da nang', 'group');
  assert.deepEqual(groups.threads, [{ thread_id: '900', thread_type: 'group', name: 'Khách VIP Đà Nẵng', last_at: null, members: 12 }]);
  assert.equal((await bridge.labels({ threadId: '900' })).labels[0].name, 'Khách');
  await bridge.labels({});
  assert.equal(labelCalls, 1, 'labels cached for a minute');
  await bridge.labels({ refresh: true });
  assert.equal(labelCalls, 2);
  assert.deepEqual((await bridge.joinRequests('900')).requests, [{ user_id: '60', name: 'Người mới' }]);
  const reviewed = await bridge.reviewJoin('900', ['60', '61', '60', 'bad'], 'approve');
  assert.deepEqual(reviewed.results, [{ user_id: '60', outcome: 'done' }, { user_id: '61', outcome: 'not_pending' }]);
  await assert.rejects(bridge.reviewJoin('900', ['60'], 'ban'), { code: 'invalid_text' });
  api.getPendingGroupMembers = async () => {
    throw new Error('no admin');
  };
  await assert.rejects(bridge.joinRequests('900'), { code: 'not_allowed' });
  // A join request event: kept with the newcomer as sender (no name without admin rights).
  api.listener.emit('group_event', { type: 'join_request', threadId: '900', data: { uids: ['70'], time: String(T0) } });
  await new Promise((r) => setTimeout(r, 10));
  const last = (await bridge.messages({ since: 0 })).messages.at(-1);
  assert.equal(last.kind, 'group.join_request');
  assert.equal(last.sender_id, '70');
});

test('media: only https Zalo hosts, no private addresses, size cap; bridge returns base64', async () => {
  assert.equal(allowedHost('f21-zpc.zdn.vn'), true);
  assert.equal(allowedHost('evilzdn.vn'), false);
  assert.equal(allowedHost('zdn.vn.evil.com'), false);
  assert.equal(allowedHost('127.0.0.1'), false);
  for (const ip of ['127.0.0.1', '10.1.2.3', '172.20.0.5', '192.168.1.1', '169.254.169.254', '::1', 'fd00::1', '::ffff:10.0.0.1', '0.0.0.0']) {
    assert.equal(privateAddress(ip), true, ip);
  }
  assert.equal(privateAddress('8.8.8.8'), false);
  await assert.rejects(fetchMedia('http://f21-zpc.zdn.vn/a.jpg'), { code: 'bad_media' });
  await assert.rejects(fetchMedia('https://user:pw@zdn.vn/a'), { code: 'bad_media' });
  await assert.rejects(fetchMedia('https://zdn.vn:8443/a'), { code: 'bad_media' });
  // A fake https.request: a redirect to another host is refused; a body over the cap too.
  const fakeGet = (responses) => (url, _opts, onResponse) => {
    const req = new EventEmitter();
    req.end = () => {
      const r = responses.shift();
      const res = new EventEmitter();
      res.statusCode = r.status;
      res.headers = r.headers ?? {};
      res.resume = () => {};
      res.destroy = () => {};
      onResponse(res);
      setImmediate(() => {
        if (r.body) res.emit('data', Buffer.from(r.body));
        res.emit('end');
      });
    };
    req.destroy = () => {};
    return req;
  };
  await assert.rejects(fetchMedia('https://zdn.vn/a', { get: fakeGet([{ status: 302, headers: { location: 'https://169.254.169.254/' } }]) }), { code: 'bad_media' });
  await assert.rejects(fetchMedia('https://zdn.vn/a', { maxBytes: 3, get: fakeGet([{ status: 200, body: 'abcdef' }]) }), { code: 'too_large' });
  const ok = await fetchMedia('https://zdn.vn/a', { get: fakeGet([{ status: 302, headers: { location: '/b' } }, { status: 200, headers: { 'content-type': 'image/jpeg' }, body: 'img' }]) });
  assert.equal(ok.data.toString(), 'img');
  // 202: Zalo is still preparing the photo. Asked again, but not for ever.
  const late = [{ status: 202 }, { status: 202 }, { status: 200, body: 'late' }];
  const got = await fetchMedia('https://zdn.vn/a', { waits: [1, 1, 1], get: fakeGet(late) });
  assert.equal(got.data.toString(), 'late');
  const never = [{ status: 202 }, { status: 202 }, { status: 202 }];
  await assert.rejects(fetchMedia('https://zdn.vn/a', { waits: [1, 1], get: fakeGet(never) }), { code: 'media_unavailable' });
  assert.equal(never.length, 0);
  // The bridge looks the message up and fetches its address.
  const urls = [];
  const bridge = await bridgeWith({ fetch: async (url) => (urls.push(url), { data: Buffer.from('img'), content_type: 'image/jpeg', size: 3 }) });
  bridge.attach(fakeApi());
  await bridge.onMessage({ type: 0, threadId: '42', data: { msgId: '5', msgType: 'chat.photo', content: { href: 'https://f21-zpc.zdn.vn/a.jpg' } } });
  await bridge.onMessage(text('42', '6', 'chữ'));
  const media = await bridge.media('42', '5');
  assert.equal(media.data, Buffer.from('img').toString('base64'));
  assert.deepEqual(urls, ['https://f21-zpc.zdn.vn/a.jpg']);
  await assert.rejects(bridge.media('42', '6'), { code: 'not_found' }, 'a text message has no media');
});

test('server: new signed routes, big bodies only for send_file; feed pushes coalesce and back off', async () => {
  const dir = await tmp('zv-');
  await new CredentialStore(dir, SECRET).save({ imei: 'i', cookie: [], userAgent: 'ua' });
  const api = fakeApi();
  const statuses = [200];
  const events = [];
  const eve = { async event(e) { events.push(e); return e.type === 'feed' ? statuses.shift() ?? 401 : 200; } };
  let now = T0;
  const accounts = new AccountManager({ dir, secret: SECRET, createZalo: () => ({ login: async () => api }), eve, limiterFor: () => instant(), now: () => now, feedWindowMs: 100 });
  await accounts.load();
  await accounts.start();
  const [acc] = accounts.list().accounts;
  const bridge = accounts.entry(acc.id).bridge;
  await bridge.onMessage(text('42', '1', 'a'));
  await bridge.onMessage(text('42', '2', 'b', { self: true, from: '1' }));
  await new Promise((r) => setTimeout(r, 250));
  const feeds = events.filter((e) => e.type === 'feed');
  assert.equal(feeds.length, 1, 'a burst is one wake-up');
  assert.deepEqual(feeds[0].accounts, [{ account: acc.id, kinds: ['text'], cursor: bridge.seq, connected: true }]);
  assert.equal(JSON.stringify(feeds[0]).includes('"b"'), false, 'no content in a wake-up');
  await bridge.onMessage(text('42', '3', 'c'));
  await new Promise((r) => setTimeout(r, 250));
  await bridge.onMessage(text('42', '4', 'd'));
  await new Promise((r) => setTimeout(r, 250));
  assert.equal(events.filter((e) => e.type === 'feed').length, 2, 'after a refusal pushes pause');
  assert.ok(accounts.feedOffUntil > now);

  const server = buildServer({ accounts, secret: SECRET });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  const call = async (path, payload) => {
    const body = Buffer.from(JSON.stringify({ ...payload, op: path }));
    const res = await fetch(`http://127.0.0.1:${port}${path}`, { method: 'POST', headers: signedHeaders(SECRET, body), body });
    return [res.status, await res.json()];
  };
  const [s1, hist] = await call('/accounts/history', { id: acc.id, sender_id: '42', limit: 10 });
  assert.equal(s1, 200);
  assert.deepEqual(hist.messages.map((m) => m.msg_id), ['1', '3', '4']);
  assert.equal(hist.sync.connected, false, 'no connect event in this fake');
  assert.equal((await call('/accounts/messages', { id: acc.id, since: 0, oldest_first: true }))[0], 200);
  assert.equal(accounts.feedOffUntil, 0, 'a chatbot reads here: the pushes start again (RQA4-04)');
  assert.equal((await call('/accounts/react', { id: acc.id, thread_id: '42', msg_id: '1', reaction: 'nope' }))[0], 400);
  assert.equal((await call('/accounts/typing', { id: acc.id, thread_id: '777' }))[0], 200, 'any chat (D2)');
  assert.equal((await call('/accounts/mark_read', { id: acc.id, cursor: hist.messages[0].seq }))[1].discarded, 1);
  const big = 'A'.repeat(100 * 1024);
  assert.equal((await call('/accounts/send', { id: acc.id, thread_id: '42', text: big }))[0], 413, 'only send_file takes a big body');
  const [s2, file] = await call('/accounts/send_file', { id: acc.id, thread_id: '42', name: 'a.txt', data: Buffer.from(big).toString('base64') });
  assert.equal(s2, 200);
  assert.equal(file.status, 'sent');
  server.close();
});

test('review 3D: lookup answers lists for Node 20+, refuses any private address; unsigned big bodies are not read', async () => {
  const { safeLookup } = await import('../src/media.js');
  const fake = (addresses) => (_host, opts, cb) => {
    assert.equal(opts.all, true);
    cb(null, addresses);
  };
  const ask = (addresses, all) =>
    new Promise((resolve) => safeLookup('f1.zdn.vn', { all }, (...args) => resolve(args), fake(addresses)));
  const pub = [{ address: '203.0.113.9', family: 4 }];
  assert.deepEqual(await ask(pub, true), [null, pub]);
  assert.deepEqual(await ask(pub, false), [null, '203.0.113.9', 4]);
  const [error] = await ask([...pub, { address: '10.0.0.5', family: 4 }], true);
  assert.equal(error.code, 'EPRIVATE');
  assert.equal(allowedHost('zalo.me'), false, 'only the content hosts');
  // A big body without plausible signature headers is refused before it is read.
  const dir = await tmp('zb-');
  const accounts = new AccountManager({ dir, secret: SECRET, createZalo: () => ({}), eve: { async event() { return 200; } }, limiterFor: () => instant() });
  await accounts.load();
  const server = buildServer({ accounts, secret: SECRET });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const { port } = server.address();
  const res = await fetch(`http://127.0.0.1:${port}/accounts/send_file`, { method: 'POST', body: 'x'.repeat(1024) });
  assert.equal(res.status, 401);
  await res.text();
  server.close();
});

test('bridge: a chatbot only answers chats that wrote in 24 hours; Eve tools reach any chat (D2)', async () => {
  const bridge = await bridgeWith();
  const api = fakeApi();
  bridge.attach(api);
  await bridge.onMessage(text('42', '2001', 'còn hàng không?'));
  const sent = await bridge.sendTo('42', 'Dạ còn ạ', 'user', { purpose: 'bot' });
  assert.equal(sent.status, 'sent');
  await bridge.typing('42', 'user', 'bot');
  await bridge.react('42', 'user', '2001', 'heart', null, 'bot');
  // A friend who did not write is not a chat the bot may open; Eve's own tools may (D2).
  bridge.friendList = async () => [{ id: '888' }];
  await assert.rejects(bridge.sendTo('888', 'Chào', 'user', { purpose: 'bot' }), { code: 'not_allowed' });
  await assert.rejects(bridge.typing('888', 'user', 'bot'), { code: 'not_allowed' });
  assert.equal((await bridge.sendTo('888', 'Chào', 'user')).status, 'sent');
});

test('bridge: a chatbot answers who wrote before the sidecar started again (v0.1.34)', async () => {
  let now = T0;
  const dir = await tmp('zr-');
  const run = async () => {
    const bridge = await bridgeWith({ now: () => now, history: new MessageHistory(dir, SECRET, { now: () => now, label: 'a' }) });
    bridge.attach(fakeApi());
    return bridge;
  };
  const before = await run();
  await before.onMessage(text('42', '1', 'còn hàng không?'));
  await before.onMessage(text('888', '2', 'chủ nhắn trước', { self: true }));
  now += 3_600_000;
  const bridge = await run();
  assert.equal((await bridge.sendTo('42', 'Dạ còn ạ', 'user', { purpose: 'bot' })).status, 'sent');
  await assert.rejects(bridge.sendTo('42', 'Dạ', 'group', { purpose: 'bot' }), { code: 'not_allowed' });
  await assert.rejects(bridge.sendTo('888', 'Dạ', 'user', { purpose: 'bot' }), { code: 'not_allowed' });
  now += 24 * 3_600_000;
  await assert.rejects(bridge.sendTo('42', 'Dạ', 'user', { purpose: 'bot' }), { code: 'not_allowed' });
});

test('3B: a group reply tags the person, the owner replies to any chat the account knows', async () => {
  const bridge = await bridgeWith();
  const api = fakeApi();
  bridge.attach(api);
  await bridge.onMessage(text('900', '3001', 'shop ơi', { group: true, from: '55', name: 'Lan' }));
  await bridge.sendTo('900', 'Dạ có ạ', 'group', { purpose: 'bot', mention: { uid: '55', name: 'Lan' } });
  const last = api.sent.at(-1).content;
  assert.equal(last.msg, '@Lan Dạ có ạ');
  assert.deepEqual(last.mentions, [{ pos: 0, uid: '55', len: 4 }]);
  // A bad tag is dropped, the message still goes.
  await bridge.sendTo('900', 'Chào', 'group', { purpose: 'bot', mention: { uid: 'x', name: 'Lan' } });
  assert.equal(api.sent.at(-1).content.msg, 'Chào');
  // A private message never carries a tag.
  await bridge.onMessage(text('42', '3002', 'alo'));
  await bridge.sendTo('42', 'Dạ', 'user', { purpose: 'bot', mention: { uid: '55', name: 'Lan' } });
  assert.equal(api.sent.at(-1).content.msg, 'Dạ');
  // The owner: a chat seen long ago is fine; a stranger is not (keep/remove 3B, B3).
  bridge.now = () => T0 + 3 * 86_400_000;
  await assert.rejects(bridge.sendTo('42', 'bot', 'user', { purpose: 'bot' }), { code: 'not_allowed' });
  await bridge.sendTo('42', 'Chị ơi', 'user', { purpose: 'owner' });
  bridge.friendList = async () => [];
  await assert.rejects(bridge.sendTo('777', 'Chào', 'user', { purpose: 'owner' }), { code: 'not_allowed' });
});

test('3B: block, leave a group, friend requests and accepting one', async () => {
  const bridge = await bridgeWith();
  const api = fakeApi();
  const calls = [];
  api.blockUser = async (id) => calls.push(['block', id]);
  api.unblockUser = async (id) => calls.push(['unblock', id]);
  api.leaveGroup = async (id) => calls.push(['leave', id]);
  api.acceptFriendRequest = async (id) => calls.push(['accept', id]);
  api.getFriendRecommendations = async () => ({
    recommItems: [
      { dataInfo: { userId: '61', displayName: 'Mẹ An', recommType: 2, recommTime: T0, recommInfo: { message: 'Em là mẹ An lớp 2K10' } } },
      { dataInfo: { userId: '62', displayName: 'Gợi ý', recommType: 1, recommInfo: { message: '' } } },
      { dataInfo: { userId: 'bad', recommType: 2 } },
    ],
  });
  bridge.attach(api);
  assert.deepEqual(await bridge.block('42', true), { status: 'done' });
  await bridge.block('42', false);
  await bridge.leaveGroup('900');
  const { requests } = await bridge.friendRequests();
  assert.deepEqual(requests.map((r) => [r.user_id, r.name, r.message]), [['61', 'Mẹ An', 'Em là mẹ An lớp 2K10']]);
  await bridge.acceptFriend('61');
  assert.deepEqual(calls, [['block', '42'], ['unblock', '42'], ['leave', '900'], ['accept', '61']]);
  // Accepted: the chatbot may now answer this person (they reached out).
  await bridge.sendTo('61', 'Dạ chào chị', 'user', { purpose: 'bot' });
  await assert.rejects(bridge.block('abc', true), { code: 'invalid_text' });
});

test('normalize: applyLabelOps changes only what it names (v0.1.13)', () => {
  const raw = [
    { id: 1, text: 'Khách', textKey: 'k', conversations: ['42', 'g900'], color: '#fff', offset: 1, emoji: '', createTime: 5 },
    { id: 2, text: 'Nhà', textKey: '', conversations: [], color: '#000', offset: 2, emoji: '🏠', createTime: 6 },
  ];
  const out = applyLabelOps(
    raw,
    [
      { op: 'create', name: ' VIP ', color: '#abc', emoji: '⭐' },
      { op: 'create', name: 'khách' },
      { op: 'assign', id: 2, thread_id: '77', thread_type: 'user', on: true },
      { op: 'assign', id: 1, thread_id: '900', thread_type: 'group', on: false },
      { op: 'update', id: 2, name: 'Gia đình', color: '#111' },
      { op: 'assign', id: 99, thread_id: '1', thread_type: 'user', on: true },
      { op: 'assign', id: 2, thread_id: 'x', thread_type: 'user', on: true },
    ],
    1000,
  );
  assert.equal(out.changed, true);
  assert.deepEqual(out.labelData.map((l) => [l.id, l.text]), [[1, 'Khách'], [2, 'Gia đình'], [3, 'VIP']]);
  assert.deepEqual(out.labelData[0].conversations, ['42']);
  assert.deepEqual(out.labelData[1].conversations, ['77']);
  assert.equal(out.labelData[1].emoji, '🏠');
  assert.equal(out.labelData[0].textKey, 'k');
  assert.equal(out.labelData[2].createTime, 1000);
  assert.equal(raw[0].conversations.length, 2, 'the input is not changed');
  assert.equal(applyLabelOps(raw, [{ op: 'assign', id: 1, thread_id: '42', thread_type: 'user', on: true }]).changed, false);
  assert.deepEqual(applyLabelOps(raw, [{ op: 'delete', id: 1 }]).labelData.map((l) => l.id), [2]);
  const byName = applyLabelOps(raw, [{ op: 'assign', label: 'NHÀ', thread_id: '5', thread_type: 'group', on: true }, { op: 'delete', label: 'khách' }]);
  assert.deepEqual(byName.labelData.map((l) => [l.id, l.conversations]), [[2, ['g5']]]);
});

test('bridge: editLabels reads fresh, sends the whole list with the version, one at a time', async () => {
  const bridge = await bridgeWith();
  const api = fakeApi();
  let stored = { version: 7, labelData: [{ id: 1, text: 'Khách', textKey: '', conversations: [], color: '#fff', offset: 1, emoji: '', createTime: 1 }] };
  const sent = [];
  api.getLabels = async () => structuredClone(stored);
  api.updateLabels = async (payload) => {
    sent.push(payload);
    stored = { version: payload.version + 1, labelData: payload.labelData };
    return { labelData: payload.labelData, version: stored.version, lastUpdateTime: 1 };
  };
  bridge.attach(api);
  const [a, b] = await Promise.all([
    bridge.editLabels([{ op: 'create', name: 'VIP', color: '#abc' }]),
    bridge.editLabels([{ op: 'assign', id: 1, thread_id: '42', thread_type: 'user', on: true }]),
  ]);
  assert.equal(a.changed, true);
  assert.deepEqual(b.labels.map((l) => l.name), ['Khách', 'VIP']);
  assert.equal(sent.length, 2);
  assert.equal(sent[0].version, 7);
  assert.equal(sent[1].version, 8, 'the second change was read after the first');
  const none = await bridge.editLabels([{ op: 'create', name: 'vip' }]);
  assert.equal(none.changed, false);
  assert.equal(sent.length, 2, 'nothing sent when nothing changes');
});

test('RQA4-03: a named send says queued, sent or failed, and is never sent twice', async () => {
  const api = fakeApi();
  const opened = []; // one resolve per send the limiter lets through
  const limiter = new SendLimiter({ minIntervalMs: 1, jitterMs: 0, sleep: () => new Promise((resolve) => opened.push(resolve)) });
  limiter.last = Date.now() + 60_000; // as after a send a moment ago: the next one waits its turn
  const accounts = new AccountManager({ dir: await tmp('zq-'), secret: SECRET, createZalo: () => ({}), eve: { async event() { return 200; } }, limiterFor: () => limiter });
  await accounts.load();
  const meta = { id: 'abcdefabcdef', nickname: '', zalo_name: '', own_id: '1', chat: true };
  const bridge = accounts.bridgeFor(meta);
  bridge.api = api;
  accounts.accounts.set(meta.id, { meta, bridge });
  const server = buildServer({ accounts, secret: SECRET });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  let n = 0;
  const call = async (path, payload) => {
    const body = Buffer.from(JSON.stringify({ id: meta.id, ...payload, op: path, nonce: String((n += 1)) }));
    const res = await fetch(`http://127.0.0.1:${server.address().port}${path}`, { method: 'POST', headers: signedHeaders(SECRET, body), body });
    return [res.status, await res.json()];
  };
  const turn = async () => {
    while (!opened.length) await new Promise((resolve) => setTimeout(resolve, 5));
    opened.shift()();
  };
  try {
    const ref = 'a'.repeat(32);
    const message = { thread_id: '42', text: 'chào', thread_type: 'user', ref, wait_ms: 20 };
    assert.deepEqual(await call('/accounts/send', message), [200, { status: 'queued' }]);
    assert.deepEqual(await call('/accounts/send', message), [200, { status: 'queued' }], 'the same name again: not a second send');
    assert.deepEqual(await call('/accounts/sent', { ref, wait_ms: 1 }), [200, { status: 'queued' }]);
    const asked = call('/accounts/sent', { ref, wait_ms: 5000 });
    await turn();
    assert.deepEqual(await asked, [200, { status: 'sent', msg_id: '77' }], 'answered the moment it is out');
    assert.deepEqual(await call('/accounts/send', message), [200, { status: 'sent', msg_id: '77' }]);
    assert.equal(api.sent.length, 1);
    assert.deepEqual(await call('/accounts/sent', { ref: 'b'.repeat(32), wait_ms: 1 }), [200, { status: 'unknown' }]);
    // A send Zalo refused: said once, and the same name may then be tried again.
    const works = api.sendMessage;
    api.sendMessage = async () => { throw new Error('refused'); };
    limiter.last = Date.now() + 60_000;
    const other = { ...message, ref: 'c'.repeat(32) };
    assert.deepEqual(await call('/accounts/send', other), [200, { status: 'queued' }]);
    await turn();
    assert.deepEqual(await call('/accounts/sent', { ref: other.ref, wait_ms: 1000 }), [200, { status: 'failed', error: 'internal' }]);
    // Zalo's own no is told apart from an error that says nothing about what it did (R3S-01).
    api.sendMessage = async () => { throw Object.assign(new Error('no'), { name: 'ZcaApiError', code: 114 }); };
    limiter.last = Date.now() + 60_000;
    const refused = { ...message, ref: 'd'.repeat(32) };
    await call('/accounts/send', refused);
    await turn();
    assert.deepEqual(await call('/accounts/sent', { ref: refused.ref, wait_ms: 1000 }), [200, { status: 'failed', error: 'refused' }]);
    api.sendMessage = works;
    limiter.last = 0;
    assert.deepEqual((await call('/accounts/send', other))[1], { status: 'sent', msg_id: '77' });
    // An Eve before v0.1.34 gives no name: the answer comes when the message is out.
    limiter.last = Date.now() + 60_000;
    const old = call('/accounts/send', { thread_id: '42', text: 'cũ', thread_type: 'user' });
    await turn();
    assert.deepEqual(await old, [200, { status: 'sent', msg_id: '77' }]);
    // What still waits when the account is removed does not go out (R3S-04).
    limiter.last = Date.now() + 60_000;
    const out = api.sent.length;
    const waiting = bridge.sendNamed('e'.repeat(32), 5000, () => bridge.sendTo('42', 'còn chờ', 'user'));
    while (!opened.length) await new Promise((resolve) => setTimeout(resolve, 5));
    assert.equal((await call('/accounts/remove', {}))[0], 200);
    await turn();
    await assert.rejects(waiting, { code: 'account_changed' });
    assert.equal(api.sent.length, out);
  } finally {
    server.close();
  }
});
