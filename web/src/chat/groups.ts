// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The chat list in groups (mockup v4): pinned first, then unread (as in ma_nguon-mau), then by
// the day of the last message.
import type { ChatMessage, Conversation } from '../api';

export type GroupId = 'pinned' | 'unread' | 'today' | 'yesterday' | 'week' | 'month' | 'older';

export interface ChatGroup {
  id: GroupId;
  items: Conversation[];
}

const DAY = 86_400_000;

function startOfDay(date: Date): number {
  const d = new Date(date);
  d.setHours(0, 0, 0, 0);
  return d.getTime();
}

/** ``byTime`` leaves out the pinned and unread groups (the archived view). */
export function groupOf(chat: Conversation, now: Date, byTime = false): GroupId {
  if (!byTime && chat.pinned) return 'pinned';
  if (!byTime && chat.unread) return 'unread';
  const today = startOfDay(now);
  const at = new Date(chat.updated_at).getTime();
  if (at >= today) return 'today';
  if (at >= today - DAY) return 'yesterday';
  if (at >= today - 7 * DAY) return 'week';
  if (at >= today - 30 * DAY) return 'month';
  return 'older';
}

const ORDER: GroupId[] = ['pinned', 'unread', 'today', 'yesterday', 'week', 'month', 'older'];

/** Groups in a fixed order, newest first inside each; empty groups are left out. */
export function groupChats(chats: readonly Conversation[], now: Date, byTime = false): ChatGroup[] {
  const byGroup = new Map<GroupId, Conversation[]>();
  for (const chat of chats) {
    const id = groupOf(chat, now, byTime);
    byGroup.set(id, [...(byGroup.get(id) ?? []), chat]);
  }
  return ORDER.filter((id) => byGroup.has(id)).map((id) => ({
    id,
    items: [...(byGroup.get(id) ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at)),
  }));
}

export interface ToolUse {
  name: string;
  count: number;
  failed: number;
}

/** Tools used in a chat (from what each answer kept), most used first. */
export function toolsUsed(messages: readonly ChatMessage[]): ToolUse[] {
  const map = new Map<string, ToolUse>();
  for (const m of messages) {
    for (const tool of m.meta?.tools ?? []) {
      const row = map.get(tool.name) ?? { name: tool.name, count: 0, failed: 0 };
      row.count += 1;
      if (tool.status !== 'ok') row.failed += 1;
      map.set(tool.name, row);
    }
  }
  return [...map.values()].sort((a, b) => b.count - a.count || a.name.localeCompare(b.name));
}

/** The notes the newest answer used (the "Eve is using" panel). */
export function latestContext(messages: readonly ChatMessage[]) {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const m = messages[i];
    if (m?.role === 'assistant') return m.meta?.context ?? [];
  }
  return [];
}

/** The guide files the newest answer was based on (the "Hướng dẫn đã dùng" panel). */
export function latestHelp(messages: readonly ChatMessage[]) {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const m = messages[i];
    if (m?.role === 'assistant') return m.meta?.help ?? [];
  }
  return [];
}

/** A note path for an answer saved from the chat: tro-chuyen/2026-11-26-140805-tieu-de.md */
/** Plain ASCII words joined by "-": "Kế hoạch Đà Nẵng" -> "ke-hoach-da-nang". */
export function slugify(text: string, max = 48): string {
  return text
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, max)
    .replace(/-+$/, '');
}

export function notePathFor(title: string, when: Date): string {
  const slug = slugify(title);
  const pad = (n: number) => String(n).padStart(2, '0');
  const stamp = `${when.getFullYear()}-${pad(when.getMonth() + 1)}-${pad(when.getDate())}-${pad(when.getHours())}${pad(when.getMinutes())}${pad(when.getSeconds())}`;
  return `tro-chuyen/${stamp}${slug ? `-${slug}` : ''}.md`;
}
