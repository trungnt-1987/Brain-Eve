// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// File names of new notes (round 9, N5): the title keeps its Vietnamese accents (it is stored in
// the note's front matter), the file name is plain ASCII so it works in every tool, every file
// system and every URL. A note made from a [[link]] that has no note yet is the exception: its
// file name is the link text itself, because links find notes by file name (Obsidian rules).
import { fold } from './search';

/** Characters a vault path segment may not hold (the server's rule, eve/brain/store.py). */
// eslint-disable-next-line no-control-regex
const FORBIDDEN = /[\u0000-\u001f<>:"\\|?*]/;
const forbiddenAll = new RegExp(FORBIDDEN.source, 'g');

/** "Ngưỡng cảnh báo hạ tầng" -> "nguong-canh-bao-ha-tang". */
export function slugOf(title: string): string {
  const slug = fold(title)
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 80)
    .replace(/-+$/, '');
  return slug || 'ghi-chu';
}

/** A folder typed by the owner, cleaned: "notes/ Mạng /" -> "notes/Mạng"; null if not allowed. */
export function cleanFolder(raw: string): string | null {
  const parts = raw
    .replace(/\\/g, '/')
    .split('/')
    .map((p) => p.trim())
    .filter(Boolean);
  if (parts.length === 0) return 'notes';
  if (parts.some((p) => p === '..' || p.startsWith('.') || p.length > 120 || FORBIDDEN.test(p))) return null;
  return parts.join('/');
}

/** A free path for a new note in ``folder``: "name.md", else "name-2.md", "name-3.md"... */
export function freePath(folder: string, stem: string, taken: ReadonlySet<string>): string {
  const lower = new Set([...taken].map((p) => p.toLowerCase()));
  const base = `${folder}/${stem}`;
  if (!lower.has(`${base}.md`.toLowerCase())) return `${base}.md`;
  for (let n = 2; ; n++) {
    const candidate = `${base}-${n}.md`;
    if (!lower.has(candidate.toLowerCase())) return candidate;
  }
}

/** File stem for a note made from a missing [[link]]: the link text, minus forbidden characters. */
export function linkStem(target: string): string {
  const name = (target.split('/').pop() ?? target).replace(/\.md$/i, '');
  return name.replace(forbiddenAll, '').replace(/^\.+/, '').trim().slice(0, 120) || slugOf(target);
}

/** Folders that hold notes, for the folder suggestions: every parent of every note. */
export function foldersOf(paths: readonly string[]): string[] {
  const out = new Set<string>(['notes']);
  for (const path of paths) {
    const parts = path.split('/');
    for (let i = 1; i < parts.length; i++) out.add(parts.slice(0, i).join('/'));
  }
  return [...out].sort((a, b) => a.localeCompare(b, 'vi'));
}
