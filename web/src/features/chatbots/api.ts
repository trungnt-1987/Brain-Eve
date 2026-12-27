// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client of the Chatbot page (v0.0.3 Đợt 3, 3A). Owner only. A Telegram token goes to the server
// once (add account) and is never read back.
import { request, requestBytes } from "../../api";

export type Level = "suggest" | "read_docs" | "auto" | "full";
export type Audience = "all" | "nhom" | "chon";
export type ReplyWhen = "mention" | "always" | "auto";
export type Channel = "telegram" | "zalo_personal" | "messenger" | "threads";

export interface Hours {
  from?: string;
  to?: string;
  days?: number[];
}

export interface Bot {
  id: string;
  slug: string;
  folder: string;
  name: string;
  icon: string;
  agent_slug: string;
  enabled: boolean;
  audience: Audience;
  reply_when: ReplyWhen;
  level: Level;
  level_name: string;
  groups: string[];
  people: string[];
  blocked: string[];
  skip_labels: string[];
  hours: Hours;
  yield_minutes: number | null;
  quiet_wait_s: number;
  group_typing: boolean;
  avatar_hint: boolean;
  customer_profile: boolean;
  accept_friends: boolean;
  use_guide: boolean;
  send_links: boolean;
  judge_aliases: string[];
  judge_trainers: string[];
  account_ids: string[];
  pending: number;
  stuck: number;
  created_at: string | null;
  updated_at: string | null;
}

export interface Account {
  id: string;
  channel: Channel;
  channel_name: string;
  label: string;
  external_id: string;
  bot_id: string | null;
  last_error: string;
  /** Not an error: for Messenger, why customer pictures are missing. */
  note?: string;
  last_ok_at: string | null;
  created_at: string;
}

export interface ChatbotList {
  bots: Bot[];
  accounts: Account[];
}

export interface BotInput {
  name?: string;
  agent_slug?: string;
  audience?: Audience;
  reply_when?: ReplyWhen;
  level?: Level;
  risk_ack?: boolean;
  skip_labels?: string[];
  hours?: Hours;
  yield_minutes?: number;
  clear_yield?: boolean;
  quiet_wait_s?: number;
  group_typing?: boolean;
  avatar_hint?: boolean;
  customer_profile?: boolean;
  accept_friends?: boolean;
  use_guide?: boolean;
  send_links?: boolean;
  judge_aliases?: string[];
  account_ids?: string[];
}

export interface Chat {
  account_id: string;
  chat_id: string;
  chat_type: "private" | "group" | "comment";
  title: string;
  pending: boolean;
  pending_count: number;
  ignored: boolean;
  allowed: boolean;
  blocked: boolean;
  last_customer_at: string | null;
  last_bot_at: string | null;
}

export interface BotEvent {
  id: number;
  kind: string;
  account_id: string;
  chat_id: string;
  reason: string;
  text: string;
  resolved: boolean;
  at: string;
}

export interface TryResult {
  status: string;
  reason: string;
  answer: string;
  parts: string[];
  docs: string[];
}

export interface ZaloChoice {
  id: string;
  name: string;
  state: string;
  owner_chat: boolean;
}

const base = "/api/chatbots";
const accounts = "/api/chatbots-accounts";

export const listChatbots = () => request<ChatbotList>("GET", base);
export const createBot = (body: BotInput) => request<Bot>("POST", base, body);
export const updateBot = (id: string, body: BotInput) =>
  request<Bot>("PATCH", `${base}/${id}`, body);
export const setBotEnabled = (id: string, on: boolean) =>
  request<Bot>("POST", `${base}/${id}/enabled`, { on });
export const deleteBot = (id: string) =>
  request<null>("DELETE", `${base}/${id}`);
/** A link of "Tài liệu gửi cho khách" (v0.1.35): the bot may send it to customers. */
export interface BotLink {
  id: number;
  name: string;
  when_text: string;
  url: string;
  enabled: boolean;
}

/** A Google Doc Eve made, offered when adding a link. */
export interface MadeDoc {
  title: string;
  url: string;
}

export const listLinks = (id: string) =>
  request<{ links: BotLink[]; docs: MadeDoc[] }>("GET", `${base}/${id}/links`);
export const addLink = (id: string, body: { name: string; when_text: string; url: string }) =>
  request<BotLink>("POST", `${base}/${id}/links`, body);
export const updateLink = (
  id: string,
  linkId: number,
  body: { name?: string; when_text?: string; enabled?: boolean },
) => request<BotLink>("PATCH", `${base}/${id}/links/${linkId}`, body);
export const removeLink = (id: string, linkId: number) =>
  request<null>("DELETE", `${base}/${id}/links/${linkId}`);

export const tryBot = (
  id: string,
  text: string,
  chatType: "private" | "group" = "private",
) =>
  request<TryResult>("POST", `${base}/${id}/try`, {
    text,
    chat_type: chatType,
    mentioned: true,
  });
export const listChats = (id: string, pendingOnly = false) =>
  request<Chat[]>(
    "GET",
    `${base}/${id}/chats${pendingOnly ? "?pending=true" : ""}`,
  );
export const allowChats = (id: string, chatIds: string[], on = true) =>
  request<Bot>("POST", `${base}/${id}/allow`, { chat_ids: chatIds, on });
export const ignoreChats = (id: string, chatIds: string[]) =>
  request<{ ignored: number }>("POST", `${base}/${id}/ignore`, {
    chat_ids: chatIds,
  });
export const stuckEvents = (id: string) =>
  request<BotEvent[]>("GET", `${base}/${id}/events?kind=stuck&open_only=true`);
export const resolveEvent = (id: string, eventId: number) =>
  request<null>("POST", `${base}/${id}/events/${eventId}/resolve`);

export const zaloChoices = () =>
  request<ZaloChoice[]>("GET", `${accounts}/zalo`);
export const addTelegram = (token: string, label: string) =>
  request<Account>("POST", accounts, { channel: "telegram", token, label });
export const addMessenger = (
  pageToken: string,
  appSecret: string,
  label: string,
) =>
  request<Account>("POST", accounts, {
    channel: "messenger",
    page_token: pageToken,
    app_secret: appSecret,
    label,
  });
/** What the owner pastes into the Meta app (the address exists only with a public address). */
export interface MessengerWebhook {
  url: string | null;
  verify_token: string;
  events: string[];
}
export const messengerWebhook = () =>
  request<MessengerWebhook>("GET", `${accounts}/messenger/webhook`);
export const addZalo = (zaloAccount: string, label: string) =>
  request<Account>("POST", accounts, {
    channel: "zalo_personal",
    zalo_account: zaloAccount,
    label,
  });
export const checkAccount = (id: string) =>
  request<Account>("POST", `${accounts}/${id}/check`);
export const removeAccount = (id: string) =>
  request<null>("DELETE", `${accounts}/${id}`);

/** Levels that need the owner's tick on the risks each time they are newly chosen. */
export const RAISED: readonly Level[] = ["auto", "full"];

// ------------------------------------------------------------------ Bộ phán xử (3C)
export interface JudgeDecision {
  id: number;
  account_id: string;
  chat_id: string;
  at: string;
  text: string;
  sender: string;
  sender_id: string;
  sender_role: string;
  level: string;
  candidate: boolean;
  verdict: "reply" | "silent";
  score: number | null;
  threshold: number | null;
  reason: string;
  code: string;
  label: "correct" | "missed" | "intruded" | null;
  reaction: string;
}

export interface JudgeCase {
  id: number;
  text: string;
  verdict: "reply" | "silent";
  reason: string;
  source: string;
  weight: number;
}

export interface JudgeLesson {
  id: number;
  text: string;
  source: string;
  at: string;
}

export interface JudgeChange {
  id: number;
  at: string;
  actor: string;
  review_id: string;
  op: string;
  target: string;
  status: string;
  reason: string;
}

export interface JudgePanel {
  active: boolean;
  stats: {
    decisions: number;
    silent: number;
    labeled: number;
    cases: number;
    lessons: number;
  };
  decisions: JudgeDecision[];
  trainers: { id: string; name: string }[];
  aliases: string[];
  lessons: JudgeLesson[];
  cases: JudgeCase[];
  tuning: Record<string, string>;
  profile: { text: string; by_owner: boolean };
  changes: JudgeChange[];
  last_review: string | null;
}

export const judgePanel = (id: string, onlySilent = false) =>
  request<JudgePanel>(
    "GET",
    `${base}/${id}/judge?limit=100${onlySilent ? "&only_silent=true" : ""}`,
  );
export const judgeLabel = (
  id: string,
  decisionId: number,
  thumb: "up" | "down",
) =>
  request<JudgeDecision>("POST", `${base}/${id}/judge/label`, {
    decision_id: decisionId,
    thumb,
  });
export const judgeTrainer = (id: string, senderId: string, on: boolean) =>
  request<Bot>("POST", `${base}/${id}/judge/trainers`, {
    sender_id: senderId,
    on,
  });
export const judgeDeleteCase = (id: string, caseId: number) =>
  request<null>("DELETE", `${base}/${id}/judge/cases/${caseId}`);
export const judgeForget = (id: string) =>
  request<Record<string, number>>("POST", `${base}/${id}/judge/forget`, {});
export const judgeRevert = (id: string, changeId: number) =>
  request<{ undone: number }>("POST", `${base}/${id}/judge/revert`, {
    change_id: changeId,
  });
export const judgeSaveProfile = (id: string, text: string) =>
  request<{ id: number }>("PUT", `${base}/${id}/judge/profile`, { text });

// ------------------------------------------------------------------------------------ Hộp thư (3B)
export type Who = "you" | "ai" | "owner" | "log";
export type Mode = "ai" | "draft" | "human";

export interface Tag {
  id: number;
  name: string;
  color: string;
  count?: number;
}

export interface Conversation {
  id: number;
  account_id: string;
  account_label: string;
  channel: Channel | "";
  channel_name: string;
  bot_id: string;
  bot_name: string;
  chat_id: string;
  chat_type: "private" | "group" | "comment";
  title: string;
  preview: string;
  last_at: string | null;
  last_direction: string;
  unread: number;
  pinned: boolean;
  hidden: boolean;
  blocked: boolean;
  mode: Mode;
  waiting: boolean;
  who: Who;
  who_code: string;
  has_draft: boolean;
  phone: string;
  tags: Tag[];
  /** The picture of the chat (a group photo or the contact's); empty: initials are shown. */
  avatar?: string;
}

export interface Draft {
  text: string;
  instruction: string;
  for_msg: string;
  at: string;
}

/** Where the customer's name stands with Zalo (v0.1.16): ``zalo`` it is the friend's alias
 * there; ``local`` kept in Eve only (see ``name_sync_reason``: ``channel`` not personal Zalo,
 * ``not_friend``, ``zalo_refused``); ``pending`` not on Zalo yet (tried again every few
 * minutes); ``failed`` the tries ran out. */
export type NameSync = "zalo" | "local" | "pending" | "failed";

export interface NameState {
  /** The name to show: the owner's, else the channel's. */
  name: string;
  /** The name the owner set ("" none). */
  name_owner: string;
  /** The name the channel reports; clearing the owner's name brings it back. */
  name_platform: string;
  name_sync: NameSync;
  name_sync_reason: string;
  name_saved_at: string | null;
}

export interface Profile extends Partial<NameState> {
  xung_ho?: string;
  notes?: string;
  phone?: string;
  email?: string;
  rules?: string[];
}

export interface ConversationDetail extends Conversation {
  note: string;
  draft: Draft | null;
  profile: Profile;
  pins: {
    id: number;
    text: string;
    at: string;
    direction: "in" | "out" | "owner";
    sender_name: string;
  }[];
  ai_allowed: boolean;
  pending: boolean;
}

export interface InboxMessage {
  id: number;
  direction: "in" | "out" | "owner";
  sender_id: string;
  sender_name: string;
  /** The member's own picture in a group chat ("" when Eve has none yet). */
  sender_avatar?: string;
  text: string;
  kind: string;
  /** A picture or a file Eve can show again (Zalo cá nhân); ``src`` is an address in Eve. */
  media?: InboxMedia | null;
  /** The other files of a message that carries several (an album on Messenger). */
  more?: InboxMedia[];
  /** Why it did not go out; "sending" while it waits its turn at the channel. */
  error: string;
  /** Whether "Gửi lại" is of use (false: the customer has a newer answer already). */
  can_resend?: boolean;
  skip_reason: string;
  skip_label: string;
  pinned: boolean;
  at: string;
}

export interface InboxMedia {
  kind: "image" | "file" | "video" | "audio";
  /** "" when there is nothing to open (``state`` says why). */
  src: string;
  /** Files customers sent are kept 24 hours; missing on older pictures read from Zalo. */
  state?: "ready" | "pending" | "failed" | "expired";
  /** The file's name ("" for a picture or when Zalo gave none). */
  name: string;
  /** The words that came with the picture ("" when there were none). */
  caption: string;
}

export interface InboxPage {
  items: Conversation[];
  total: number;
  who_counts: Record<Who, number>;
  you_total: number;
  you_by_account: Record<string, number>;
}

export interface InboxFilter {
  who?: Who | "";
  accounts?: string[];
  q?: string;
  status?: "" | "unread" | "hidden" | "pinned" | "waiting";
  tags?: number[];
  sort?: "" | "waiting";
  offset?: number;
  /** Rows of one request (the server gives 50 by default, 200 at most). */
  limit?: number;
}

export interface ChannelRow {
  id: string;
  channel: Channel;
  channel_name: string;
  label: string;
  bot_id: string;
  bot_name: string;
  bot_enabled: boolean;
  no_bot: boolean;
  chats: number;
  needs_you: number;
  last_error: string;
}

export interface Period {
  customer: number;
  ai: number;
  owner: number;
  chats: number;
  wait_avg_s: number | null;
  by_bot: Record<string, { ai: number; owner: number }>;
  by_channel: Record<string, { customer: number; ai: number; owner: number }>;
  truncated: boolean;
}

export interface Insights {
  days: number;
  now: Period;
  before: Period;
  needs_you: number;
  bot_names: Record<string, string>;
}

export interface AgentNote {
  id: number;
  role: "owner" | "agent";
  text: string;
  at: string;
}

export interface AgentAnswer {
  answer: string;
  message: string;
  lesson: string;
}

const inbox = "/api/chatbot-inbox";

// `background`: the 5-second refresh of the Hội thoại tab, which must not keep Eve from locking.
const bg = (background: boolean) => ({ background });

export function listConversations(f: InboxFilter = {}, background = false) {
  const q = new URLSearchParams();
  if (f.who) q.set("who", f.who);
  if (f.accounts?.length) q.set("accounts", f.accounts.join(","));
  if (f.q) q.set("q", f.q);
  if (f.status) q.set("status", f.status);
  if (f.tags?.length) q.set("tags", f.tags.join(","));
  if (f.sort) q.set("sort", f.sort);
  if (f.offset) q.set("offset", String(f.offset));
  if (f.limit) q.set("limit", String(f.limit));
  const qs = q.toString();
  return request<InboxPage>(
    "GET",
    qs ? `${inbox}?${qs}` : inbox,
    undefined,
    bg(background),
  );
}
export const getConversation = (id: number, background = false) =>
  request<ConversationDetail>(
    "GET",
    `${inbox}/${id}`,
    undefined,
    bg(background),
  );
export const listMessages = (id: number, before = 0, background = false) =>
  request<InboxMessage[]>(
    "GET",
    `${inbox}/${id}/messages${before ? `?before=${before}` : ""}`,
    undefined,
    bg(background),
  );
export const markRead = (id: number, read = true, background = false) =>
  request<null>("POST", `${inbox}/${id}/read`, { read }, bg(background));
export const setFlags = (
  id: number,
  flags: { hidden?: boolean; pinned?: boolean },
) => request<null>("POST", `${inbox}/${id}/flags`, flags);
export const setMode = (id: number, mode: Mode) =>
  request<ConversationDetail>("POST", `${inbox}/${id}/mode`, { mode });
export const setAi = (id: number, on: boolean) =>
  request<ConversationDetail>("POST", `${inbox}/${id}/ai`, { on });
export const ownerReply = (id: number, text: string) =>
  request<{ taken_over: boolean }>("POST", `${inbox}/${id}/reply`, { text });
/** Send one picture or file as the raw body (the server never parses multipart forms). */
export const sendAttachment = (id: number, file: File, caption = "") =>
  requestBytes<{ taken_over: boolean }>(
    "POST",
    `${inbox}/${id}/attachment?name=${encodeURIComponent(file.name)}${
      caption ? `&caption=${encodeURIComponent(caption)}` : ""
    }`,
    file,
  );
export const aiReply = (id: number, send: boolean, instruction = "") =>
  request<{ silent: boolean; text: string; draft: boolean }>(
    "POST",
    `${inbox}/${id}/ai-reply`,
    { send, instruction },
  );
export const draftAction = (
  id: number,
  action: "send" | "discard",
  text = "",
  learn = false,
) =>
  request<{ learned: boolean }>("POST", `${inbox}/${id}/draft`, {
    action,
    text,
    learn,
  });
export const saveNote = (id: number, note: string) =>
  request<null>("POST", `${inbox}/${id}/note`, { note });
export const saveContact = (
  id: number,
  contact: {
    /** The owner's name for the customer (at most 60 characters); "" clears it. */
    name?: string;
    phone?: string;
    email?: string;
    xung_ho?: string;
    notes?: string;
  },
) => request<Profile>("POST", `${inbox}/${id}/contact`, contact);
/** Save (or, with "", clear) the customer's name; on personal Zalo it becomes the alias. */
export const saveContactName = (id: number, name: string) =>
  request<Profile>("POST", `${inbox}/${id}/contact`, { name });
/** The conversation's name and its sync state (no call to Zalo). */
export const contactName = (id: number) =>
  request<NameState>("GET", `${inbox}/${id}/name`);
/** Call when a conversation is opened: reads the person's Zalo alias (the server asks at most
 * once a minute per conversation), then returns the name like ``contactName``. */
export const refreshContactName = (id: number) =>
  request<NameState>("POST", `${inbox}/${id}/name/refresh`);
export const saveRules = (id: number, rules: string[]) =>
  request<string[]>("POST", `${inbox}/${id}/rules`, { rules });
export const setChatTag = (id: number, tagId: number, on: boolean) =>
  request<null>("POST", `${inbox}/${id}/tags`, { tag_id: tagId, on });
export const pinMessage = (id: number, messageId: number, on: boolean) =>
  request<null>("POST", `${inbox}/${id}/pins`, { message_id: messageId, on });
/** "Gửi lại" on an answer of the bot that did not go out: 409 with a reason when it fails again,
 *  404 when it went out in the meantime. */
export const resendMessage = (id: number, messageId: number) =>
  request<null>("POST", `${inbox}/${id}/messages/${messageId}/resend`);
export const blockChat = (id: number, on: boolean) =>
  request<{ remote: boolean }>("POST", `${inbox}/${id}/block`, { on });
export const leaveGroup = (id: number) =>
  request<null>("POST", `${inbox}/${id}/leave`);
export const deleteConversation = (id: number) =>
  request<null>("DELETE", `${inbox}/${id}`);
export const eraseCustomer = (id: number) =>
  request<Record<string, number>>("POST", `${inbox}/${id}/erase`);
export const exportConversation = (id: number) =>
  request<Record<string, unknown>>("POST", `${inbox}/${id}/export`);
/** Zalo labels brought in as tags and tags sent out as labels ("Đồng bộ với Zalo"). */
export interface ZaloSyncResult {
  created: number;
  assigned: number;
  removed: number;
  recoloured: number;
  pushed: number;
  failed: string[];
}
export const syncZaloLabels = () =>
  request<ZaloSyncResult>("POST", `${inbox}/tags/sync-zalo`);
/** Label names to tick for "Nhãn Zalo bot không tham gia": Zalo's own plus the tags. */
export const zaloLabelNames = () =>
  request<string[]>("GET", `${accounts}/zalo-labels`);
export const listTags = () => request<Tag[]>("GET", `${inbox}/tags`);
export const createTag = (name: string, color: string) =>
  request<Tag>("POST", `${inbox}/tags`, { name, color });
export const updateTag = (
  id: number,
  patch: { name?: string; color?: string },
) => request<null>("PATCH", `${inbox}/tags/${id}`, patch);
export const deleteTag = (id: number) =>
  request<null>("DELETE", `${inbox}/tags/${id}`);
export const listChannels = () =>
  request<ChannelRow[]>("GET", `${inbox}/channels`);
export const setNoBot = (accountId: string, on: boolean) =>
  request<null>("POST", `${inbox}/channels/${accountId}/no-bot`, { on });
export const getInsights = (days: number, accountId = "") =>
  request<Insights>(
    "GET",
    `${inbox}/insights?days=${days}${accountId ? `&account_id=${accountId}` : ""}`,
  );
export const agentNotes = (id: number) =>
  request<AgentNote[]>("GET", `${inbox}/${id}/agent`);
export const askAgent = (id: number, text: string) =>
  request<AgentAnswer>("POST", `${inbox}/${id}/agent`, { text });
export const clearAgent = (id: number) =>
  request<null>("DELETE", `${inbox}/${id}/agent`);
export const saveLesson = (
  id: number,
  text: string,
  scope: "customers" | "customer",
) =>
  request<Record<string, unknown>>("POST", `${inbox}/${id}/agent/lesson`, {
    text,
    scope,
  });

export const TAG_COLORS = [
  "gray",
  "red",
  "orange",
  "yellow",
  "green",
  "teal",
  "blue",
  "violet",
  "pink",
] as const;
