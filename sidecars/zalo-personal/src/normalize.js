// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Turns zca-js events into the one entry shape the buffer, the history and Eve's Zalo tools use
// (v0.0.3 Đợt 3, 3D: Zalo cá nhân đầy đủ, like ma_nguon-mau's javis-zalo 1.12.0). Every kind of
// chat event becomes an entry, so a reader sees what happened in order:
// - messages of every kind (text, photo, file, voice, video, sticker, link, location...), own
//   messages included (from_self: typed on the phone or sent by Eve), with the quoted message
//   and the people mentioned;
// - reactions (kind "reaction", pointing at the message), recalled messages (kind "undo");
// - group events: who joined, left, was removed, asked to join (kind "group.<event>").
// Pure functions without zca-js imports, so the mapping is tested on its own.

export const ThreadType = { User: 0, Group: 1 };

const TEXT_MAX = 4000;
const NAME_MAX = 100;
const URL_MAX = 2000;
const MEMBERS_MAX = 50;
const ID = /^[0-9]{1,40}$/;

/** Zalo's msgType -> a plain kind a model or a person reads. */
const KINDS = [
  [/^webchat$/, 'text'],
  [/^chat\.photo/, 'photo'],
  [/^chat\.video/, 'video'],
  [/^chat\.voice/, 'voice'],
  [/^share\.file/, 'file'],
  [/^chat\.sticker/, 'sticker'],
  [/^chat\.gif/, 'gif'],
  [/^chat\.(recommended|link)/, 'link'],
  [/^chat\.location/, 'location'],
  [/^chat\.doodle/, 'photo'],
  [/^chat\.todo/, 'todo'],
  [/^chat\.ecard/, 'card'],
];

/** Kinds whose attachment the media route may download. */
export const MEDIA_KINDS = new Set(['photo', 'video', 'voice', 'file', 'gif']);

/** The reactions Zalo shows in its picker: a plain name, Zalo's code and the emoji it looks like. */
export const REACTIONS = {
  heart: { code: '/-heart', emoji: '❤️' },
  like: { code: '/-strong', emoji: '👍' },
  haha: { code: ':>', emoji: '😆' },
  wow: { code: ':o', emoji: '😮' },
  cry: { code: ':-((', emoji: '😭' },
  angry: { code: ':-h', emoji: '😡' },
  kiss: { code: ':-*', emoji: '😘' },
  tears_of_joy: { code: ":')", emoji: '😂' },
  rose: { code: '/-rose', emoji: '🌹' },
  broken_heart: { code: '/-break', emoji: '💔' },
  dislike: { code: '/-weak', emoji: '👎' },
  love: { code: ';xx', emoji: '😍' },
  confused: { code: ';-/', emoji: '😕' },
  wink: { code: ';-)', emoji: '😉' },
  ok: { code: '/-ok', emoji: '👌' },
  peace: { code: '/-v', emoji: '✌️' },
  thanks: { code: '/-thanks', emoji: '🙏' },
  pray: { code: '_()_', emoji: '🙏' },
  handclap: { code: ':handclap', emoji: '👏' },
  sad: { code: '--b', emoji: '😞' },
  big_laugh: { code: ':))', emoji: '😄' },
};

const BY_CODE = new Map(Object.entries(REACTIONS).map(([name, r]) => [r.code, name]));
const BY_EMOJI = new Map(Object.entries(REACTIONS).map(([name, r]) => [r.emoji, name]));

/** A reaction the owner or a model named ("heart", "❤️", "none") -> Zalo's code, or null. */
export function reactionCode(value) {
  const text = String(value ?? '').trim();
  if (text === 'none' || text === '') return '';
  const lower = text.toLowerCase();
  if (Object.hasOwn(REACTIONS, lower)) return REACTIONS[lower].code;
  if (BY_EMOJI.has(text)) return REACTIONS[BY_EMOJI.get(text)].code;
  if (BY_CODE.has(text)) return text;
  return null;
}

function str(value, max) {
  if (value === null || value === undefined) return '';
  return String(value).slice(0, max);
}

function id(value) {
  const text = str(value, 40);
  return ID.test(text) ? text : '';
}

function stamp(value, fallback) {
  const ms = Number(value);
  return new Date(Number.isFinite(ms) && ms > 0 ? ms : fallback).toISOString();
}

function httpsUrl(value) {
  const text = str(value, URL_MAX);
  return /^https:\/\//i.test(text) ? text : null;
}

export function kindOf(msgType, content) {
  if (typeof content === 'string') return 'text';
  const type = String(msgType ?? '');
  for (const [pattern, kind] of KINDS) if (pattern.test(type)) return kind;
  return 'other';
}

function parseParams(raw) {
  if (raw && typeof raw === 'object') return raw;
  if (typeof raw !== 'string' || raw.length > 20_000) return {};
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

/** A readable line for a message that is not plain text. */
function describe(kind, content) {
  if (!content || typeof content !== 'object') return `[${kind}]`;
  const params = parseParams(content.params);
  for (const value of [params.message, content.description, content.title, content.text, content.msg]) {
    if (typeof value === 'string' && value.trim()) return value;
  }
  if (typeof content.href === 'string' && content.href) return `[${kind}] ${content.href}`;
  return `[${kind}]`;
}

function attachmentOf(kind, content) {
  if (!content || typeof content !== 'object') return null;
  const params = parseParams(content.params);
  const url = httpsUrl(content.href) ?? httpsUrl(content.oriUrl) ?? httpsUrl(params.hd) ?? null;
  const size = Number(params.fileSize ?? content.fileSize);
  const out = {
    url,
    thumb: httpsUrl(content.thumb),
    title: str(content.title, 300) || null,
    name: kind === 'file' ? str(content.title, 200) || null : null,
    ext: str(params.fileExt, 10) || null,
    size: Number.isFinite(size) && size > 0 ? size : null,
  };
  return out.url || out.thumb || out.title ? out : null;
}

function quoteOf(quote) {
  if (!quote || typeof quote !== 'object') return null;
  const msgId = quote.globalMsgId ?? quote.msgId;
  return {
    msg_id: msgId === null || msgId === undefined ? null : str(msgId, 40),
    sender_id: id(quote.ownerId) || null,
    sender_name: str(quote.fromD, NAME_MAX) || null,
    text: typeof quote.msg === 'string' ? quote.msg.slice(0, 500) : null,
  };
}

function mentionsOf(mentions) {
  if (!Array.isArray(mentions) || !mentions.length) return null;
  const out = mentions.map((m) => id(m?.uid)).filter(Boolean);
  return out.length ? out.slice(0, MEMBERS_MAX) : null;
}

/** One zca-js message (live or replayed) -> an entry, without its seq. */
export function fromMessage(message, now = Date.now()) {
  const data = message?.data ?? {};
  const content = data.content;
  const kind = kindOf(data.msgType, content);
  const threadId = id(message?.threadId);
  if (!threadId) return null;
  const group = message.type === ThreadType.Group;
  const entry = {
    at: stamp(data.ts, now),
    thread_id: threadId,
    thread_type: group ? 'group' : 'user',
    sender_id: id(data.uidFrom) || (group ? '' : threadId),
    sender_name: str(data.dName, NAME_MAX),
    text: (typeof content === 'string' ? content : describe(kind, content)).slice(0, TEXT_MAX),
    kind,
    msg_id: str(data.msgId, 40) || null,
    cli_msg_id: data.cliMsgId === null || data.cliMsgId === undefined ? null : str(data.cliMsgId, 40),
    from_self: message.isSelf === true,
  };
  const attachment = kind === 'text' ? null : attachmentOf(kind, content);
  if (attachment) entry.attachment = attachment;
  const quote = quoteOf(data.quote);
  if (quote) entry.reply_to = quote;
  const mentions = group ? mentionsOf(data.mentions) : null;
  if (mentions) entry.mentions = mentions;
  return entry;
}

/** A reaction someone put on (or took off) a message -> an entry. */
export function fromReaction(reaction, now = Date.now()) {
  const data = reaction?.data ?? {};
  const threadId = id(reaction?.threadId);
  const target = Array.isArray(data.content?.rMsg) ? data.content.rMsg[0] : null;
  if (!threadId || !target) return null;
  const code = String(data.content?.rIcon ?? '');
  const name = BY_CODE.get(code) ?? null;
  return {
    at: stamp(data.ts, now),
    thread_id: threadId,
    thread_type: reaction.isGroup ? 'group' : 'user',
    sender_id: id(data.uidFrom) || '',
    sender_name: str(data.dName, NAME_MAX),
    text: code ? `[reaction] ${name ? REACTIONS[name].emoji : code}` : '[reaction removed]',
    kind: 'reaction',
    msg_id: str(data.msgId, 40) || null,
    from_self: reaction.isSelf === true,
    reaction: { name, code: code.slice(0, 20), removed: !code },
    target: { msg_id: str(target.gMsgID, 40) || null, cli_msg_id: str(target.cMsgID, 40) || null },
  };
}

/** A message its sender recalled -> an entry pointing at it. */
export function fromUndo(undo, now = Date.now()) {
  const data = undo?.data ?? {};
  const threadId = id(undo?.threadId);
  if (!threadId) return null;
  return {
    at: stamp(data.ts, now),
    thread_id: threadId,
    thread_type: undo.isGroup ? 'group' : 'user',
    sender_id: id(data.uidFrom) || '',
    sender_name: str(data.dName, NAME_MAX),
    text: '[message recalled]',
    kind: 'undo',
    msg_id: str(data.msgId, 40) || null,
    from_self: undo.isSelf === true,
    target: {
      msg_id: data.content?.globalMsgId ? str(data.content.globalMsgId, 40) : null,
      cli_msg_id: data.content?.cliMsgId ? str(data.content.cliMsgId, 40) : null,
    },
  };
}

const GROUP_EVENTS = new Set(['join', 'leave', 'remove_member', 'block_member', 'join_request', 'add_admin', 'remove_admin', 'update']);

/** A group event -> entries: one per member who joined, left or was removed; one per join
 * request (the newcomer is the sender, so a reply that tags the sender tags them). The account's
 * own join is not a newcomer and is skipped. Other group events are not kept. */
export function fromGroupEvent(event, ownId = '', now = Date.now()) {
  const type = String(event?.type ?? '');
  if (!GROUP_EVENTS.has(type)) return [];
  const data = event?.data ?? {};
  const groupId = id(event?.threadId) || id(data.groupId);
  if (!groupId) return [];
  const at = stamp(data.time, now);
  const base = { at, thread_id: groupId, thread_type: 'group', kind: `group.${type}`, from_self: event.isSelf === true };
  const groupName = str(data.groupName, NAME_MAX) || null;
  if (type === 'join_request') {
    const uids = Array.isArray(data.uids) ? data.uids.map(id).filter(Boolean).slice(0, MEMBERS_MAX) : [];
    return uids.map((uid) => ({ ...base, sender_id: uid, sender_name: '', text: '[asked to join the group]', group_name: groupName }));
  }
  if (type === 'update') {
    return [{ ...base, sender_id: id(data.sourceId), sender_name: '', text: '[group info changed]', group_name: groupName }];
  }
  const actor = id(data.sourceId) || null;
  const members = Array.isArray(data.updateMembers) ? data.updateMembers.slice(0, MEMBERS_MAX) : [];
  const out = [];
  for (const member of members) {
    const uid = id(member?.id ?? member?.uid ?? member);
    if (!uid || (type === 'join' && ownId && uid === String(ownId))) continue;
    out.push({
      ...base,
      sender_id: uid,
      sender_name: str(member?.dName, NAME_MAX),
      text: `[${type.replace('_', ' ')}]`,
      group_name: groupName,
      actor_id: actor && actor !== uid ? actor : null,
    });
  }
  return out;
}

/** Labels from zca-js getLabels -> [{ id, name, emoji, color, threads: [{ thread_id, thread_type }] }]. */
export function labelsFrom(raw) {
  const list = Array.isArray(raw?.labelData) ? raw.labelData : [];
  return list
    .filter((l) => l && typeof l === 'object' && str(l.text, NAME_MAX).trim())
    .sort((a, b) => Number(a.offset ?? 0) - Number(b.offset ?? 0))
    .slice(0, 100)
    .map((l) => {
      const seen = new Set();
      const threads = [];
      for (const conv of Array.isArray(l.conversations) ? l.conversations.slice(0, 5000) : []) {
        const text = String(conv ?? '');
        const group = /^g[0-9]{1,40}$/.test(text);
        const threadId = group ? text.slice(1) : id(text);
        if (threadId && !seen.has(threadId)) {
          seen.add(threadId);
          threads.push({ thread_id: threadId, thread_type: group ? 'group' : 'user' });
        }
      }
      return {
        id: Number.isFinite(Number(l.id)) ? Number(l.id) : null,
        name: str(l.text, NAME_MAX).trim(),
        emoji: str(l.emoji, 10),
        color: str(l.color, 20),
        threads,
      };
    });
}

/** Outcome of one join-request review per member (zca-js status codes). */
export function reviewOutcome(code) {
  switch (Number(code)) {
    case 0:
      return 'done';
    case 170:
      return 'not_pending';
    case 178:
      return 'already_member';
    case 166:
      return 'no_permission';
    default:
      return `error_${Number.isFinite(Number(code)) ? Number(code) : 'unknown'}`;
  }
}

/** Fold Vietnamese text for a name search: no accents, đ -> d, lower case. */
export function fold(value) {
  return String(value ?? '')
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/đ/gi, 'd')
    .toLowerCase();
}

const LABEL_OPS_MAX = 200;
const LABELS_MAX = 100;

/**
 * Applies label changes to Zalo's raw label list and returns the new list (v0.1.13, two-way sync).
 * Zalo takes the whole list back in one call, so every label and conversation the ops do not name
 * stays exactly as it was read. Ops: create {name, color, emoji}, update {id, name?, color?, emoji?},
 * delete {id}, assign {id, thread_id, thread_type, on}; an op may give the label's name as `label` instead of `id`. A create whose name exists already is a no-op.
 */
export function applyLabelOps(raw, ops, now = Date.now()) {
  const list = (Array.isArray(raw) ? raw : []).map((l) => ({
    ...l,
    conversations: Array.isArray(l?.conversations) ? [...l.conversations] : [],
  }));
  let changed = false;
  for (const op of (Array.isArray(ops) ? ops : []).slice(0, LABEL_OPS_MAX)) {
    if (!op || typeof op !== 'object') continue;
    if (op.op === 'create') {
      const name = str(op.name, NAME_MAX).trim();
      if (!name || list.length >= LABELS_MAX) continue;
      if (list.some((l) => String(l.text ?? '').trim().toLowerCase() === name.toLowerCase())) continue;
      const topId = list.reduce((m, l) => Math.max(m, Number(l.id) || 0), 0);
      const topOffset = list.reduce((m, l) => Math.max(m, Number(l.offset) || 0), 0);
      list.push({
        id: topId + 1,
        text: name,
        textKey: '',
        conversations: [],
        color: str(op.color, 20),
        offset: topOffset + 1,
        emoji: str(op.emoji, 10),
        createTime: now,
      });
      changed = true;
      continue;
    }
    const byName = op.id === undefined || op.id === null ? str(op.label, NAME_MAX).trim().toLowerCase() : '';
    const at = list.findIndex((l) =>
      byName ? String(l.text ?? '').trim().toLowerCase() === byName : Number(l.id) === Number(op.id),
    );
    if (at < 0) continue;
    const label = list[at];
    if (op.op === 'delete') {
      list.splice(at, 1);
      changed = true;
    } else if (op.op === 'update') {
      const name = op.name === undefined ? null : str(op.name, NAME_MAX).trim();
      if (name) label.text = name;
      if (op.color !== undefined) label.color = str(op.color, 20);
      if (op.emoji !== undefined) label.emoji = str(op.emoji, 10);
      changed = true;
    } else if (op.op === 'assign') {
      const thread = id(op.thread_id);
      if (!thread) continue;
      const key = op.thread_type === 'group' ? `g${thread}` : thread;
      const has = label.conversations.includes(key);
      if (op.on && !has) label.conversations.push(key);
      else if (!op.on && has) label.conversations = label.conversations.filter((c) => c !== key);
      else continue;
      changed = true;
    }
  }
  return { labelData: list, changed };
}

