// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Export as .md" from the chat row menu: the whole chat as one Markdown file, made in the
// browser from the stored messages (nothing new on the server).
import { type ChatMessage, type Conversation, listMessages } from '../api';
import { slugify } from './groups';

const PAGE = 500;
/** Enough for any real chat; stops a runaway loop if the server kept answering. */
const MAX_PAGES = 40;

export interface ExportLabels {
  untitled: string;
  you: string;
  exported: (when: string) => string;
}

/** Every message of a chat, oldest first, read a page at a time. */
export async function allMessages(conversationId: string): Promise<ChatMessage[]> {
  const pages: ChatMessage[][] = [];
  let before: number | undefined;
  for (let i = 0; i < MAX_PAGES; i += 1) {
    const rows = await listMessages(conversationId, { limit: PAGE, beforeId: before });
    pages.unshift(rows);
    if (rows.length < PAGE || !rows[0]) break;
    before = rows[0].id;
  }
  return pages.flat();
}

function oneLine(text: string): string {
  return text.replace(/\s+/g, ' ').trim();
}

/** The chat as Markdown: a title, when it was exported, then each message under its author. */
export function chatMarkdown(
  chat: Pick<Conversation, 'title' | 'engine' | 'model'>,
  messages: readonly ChatMessage[],
  labels: ExportLabels,
  locale: string,
  now: Date,
): string {
  const stamp = (iso: string | Date) =>
    new Date(iso).toLocaleString(locale, { dateStyle: 'short', timeStyle: 'short' });
  const lines = [
    `# ${oneLine(chat.title) || labels.untitled}`,
    '',
    `> ${labels.exported(stamp(now))} · ${[chat.engine, chat.model].filter(Boolean).join(' / ')}`,
  ];
  for (const m of messages) {
    const text = m.content.trim();
    if (!text) continue;
    lines.push('', `## ${m.role === 'user' ? labels.you : 'Eve'} · ${stamp(m.created_at)}`, '', text);
  }
  return `${lines.join('\n')}\n`;
}

/** A file name from the title and the day in plain ASCII (some systems drop a name with
 * accents and save the file as "download"): eve-one-ke-hoach-backup-2026-11-26.md */
export function exportFileName(title: string, now: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0');
  const slug = slugify(title, 60);
  return `eve-one-${slug ? `${slug}-` : ''}${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}.md`;
}

/** Hand the browser a file to save. */
export function saveFile(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/markdown;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

/** Export one chat; false when it has nothing to export. */
export async function exportChat(
  chat: Conversation,
  labels: ExportLabels,
  locale: string,
): Promise<boolean> {
  const messages = (await allMessages(chat.id)).filter((m) => m.content.trim());
  if (messages.length === 0) return false;
  const now = new Date();
  saveFile(exportFileName(chat.title || labels.untitled, now), chatMarkdown(chat, messages, labels, locale, now));
  return true;
}
