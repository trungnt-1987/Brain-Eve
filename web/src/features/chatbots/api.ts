// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client of the Chatbot page (v0.0.3 Đợt 3, 3A). Owner only. A Telegram token goes to the server
// once (add account) and is never read back.
import { request } from "../../api";

export type Level = "suggest" | "read_docs" | "auto" | "full";
export type Audience = "all" | "nhom" | "chon";
export type ReplyWhen = "mention" | "always" | "auto";
export type Channel = "telegram" | "zalo_personal";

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
  account_ids?: string[];
}

export interface Chat {
  account_id: string;
  chat_id: string;
  chat_type: "private" | "group";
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
export const addZalo = (zaloAccount: string, label: string) =>
  request<Account>("POST", accounts, {
    channel: "zalo_personal",
    zalo_account: zaloAccount,
    label,
  });
export const renameAccount = (id: string, label: string) =>
  request<Account>("PATCH", `${accounts}/${id}`, { label });
export const checkAccount = (id: string) =>
  request<Account>("POST", `${accounts}/${id}/check`);
export const removeAccount = (id: string) =>
  request<null>("DELETE", `${accounts}/${id}`);

/** Levels that need the owner's tick on the risks each time they are newly chosen. */
export const RAISED: readonly Level[] = ["auto", "full"];
