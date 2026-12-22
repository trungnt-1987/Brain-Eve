// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Tệp tin (v0.0.3 C6): every file of the open Brain, as ma_nguon-mau's file manager.
import { brainPath, request, requestBytes } from '../../api';

export interface FileEntry {
  name: string;
  path: string;
  kind: 'dir' | 'file';
  size: number | null;
  modified_at: string | null;
  match?: 'name' | 'content' | null;
  line?: number | null;
  snippet?: string | null;
}

export interface Listing {
  path: string;
  entries: FileEntry[];
  upload_max_bytes: number;
}

export interface TextFile {
  path: string;
  text: string;
  content_hash: string;
  size: number;
  modified_at: string;
}

/** A change; ``commit`` is null when the file is not kept in the Brain's history. */
export interface Change {
  path: string;
  commit: string | null;
}

export interface FolderSize {
  files: number;
  bytes: number;
  too_large: boolean;
  ask_first: boolean;
}

const q = (path: string) => encodeURIComponent(path);

export const listFolder = (path: string) => request<Listing>('GET', `/api/files/list?path=${q(path)}`);
export const searchFiles = (query: string, scope: 'name' | 'content') =>
  request<FileEntry[]>('GET', `/api/files/search?q=${q(query)}&scope=${scope}`);
export const readText = (path: string) => request<TextFile>('GET', `/api/files/text?path=${q(path)}`);
export const saveText = (path: string, text: string, baseHash: string | null) =>
  request<Change>('PUT', '/api/files/text', { path, text, base_hash: baseHash });
export const createEntry = (folder: string, name: string, kind: 'dir' | 'file') =>
  request<Change>('POST', '/api/files/create', { folder, name, kind });
export const renameEntry = (path: string, name: string) => request<Change>('POST', '/api/files/rename', { path, name });
export const deleteEntry = (path: string) => request<Change>('POST', '/api/files/delete', { path });
export const folderSize = (path: string) => request<FolderSize>('GET', `/api/files/zip/size?path=${q(path)}`);
/** How many files under ``path`` a delete removes for good (they are not in the history). */
export const deleteCheck = (path: string) => request<{ unrecoverable: number }>('GET', `/api/files/delete/check?path=${q(path)}`);
export const undoChange = (sha: string) => request<{ commit: string }>('POST', '/api/brain/revert', { sha });
export const uploadFile = (folder: string, file: File) =>
  requestBytes<Change>('POST', `/api/files/upload?folder=${q(folder)}&name=${q(file.name)}`, file);

/** Address of a file for <img>, a new tab (``download`` false) or a download. */
export const rawUrl = (path: string, download = false) =>
  brainPath(`/api/files/raw?path=${q(path)}${download ? '&download=true' : ''}`);
export const zipUrl = (path: string) => brainPath(`/api/files/zip?path=${q(path)}`);

export const TEXT_EXTS = new Set(
  '.md .txt .json .yaml .yml .csv .js .ts .py .html .css .toml .ini .log .sh .bat .xml .svg .env .tsv .sql .mjs .cjs .jsx .tsx'.split(' '),
);
export const IMAGE_EXTS = new Set('.png .jpg .jpeg .gif .webp .bmp .ico .avif .svg'.split(' '));

export function extOf(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot > 0 ? name.slice(dot).toLowerCase() : '';
}

/** How a file opens: a Second Brain note, the text editor, a picture, a PDF tab or a download. */
export type OpenKind = 'note' | 'text' | 'image' | 'pdf' | 'other';

export function openKind(name: string): OpenKind {
  const ext = extOf(name);
  if (ext === '.md') return 'note';
  if (IMAGE_EXTS.has(ext)) return 'image';
  if (ext === '.pdf') return 'pdf';
  if (TEXT_EXTS.has(ext)) return 'text';
  return 'other';
}

/** "1,2 MB" */
export function formatSize(bytes: number | null | undefined, locale: string): string {
  if (bytes === null || bytes === undefined) return '';
  const units = ['B', 'KB', 'MB', 'GB'];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const digits = unit === 0 || value >= 100 ? 0 : 1;
  return `${value.toLocaleString(locale, { maximumFractionDigits: digits })} ${units[unit]}`;
}

/** Words and characters of a text (a Markdown note counts what shows, not its marks). The link
 * patterns are bounded so a crafted text cannot make them run for minutes. */
export function countText(text: string, markdown: boolean): { words: number; chars: number; noSpace: number } {
  let shown = text;
  if (markdown) {
    shown = shown
      .replace(/^---\n[\s\S]*?\n---\n?/, '')
      .replace(/!?\[\[([^\]|\n]{0,300})(?:\|([^\]\n]{0,300}))?\]\]/g, (_m, a: string, b?: string) => b || a)
      .replace(/!?\[([^\]\n]{0,300})\]\([^)\n]{0,2000}\)/g, '$1')
      .replace(/[#*_`>~]/g, '');
  }
  const words = shown.trim() ? shown.trim().split(/\s+/u).length : 0;
  return { words, chars: shown.length, noSpace: shown.replace(/\s/g, '').length };
}
