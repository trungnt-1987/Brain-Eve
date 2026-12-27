// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/brains (EVE-092): the "Chọn bộ não" picker and the Brains screen; delete to
// the trash, export, import and open a server folder (PR 2b-2).
import { ApiError, request, requestBytes } from '../api';

export interface BrainInfo {
  id: string;
  label: string;
  position: number;
  is_default: boolean;
  /** Background work (schedules, self-learning, channel polling) is stopped. */
  paused: boolean;
  /** The notes live in a server folder opened in place; deleting the Brain keeps it. */
  external_folder?: boolean;
  created_at: string;
}

export interface BrainList {
  brains: BrainInfo[];
  max_brains: number;
}

export function listBrains(): Promise<BrainList> {
  return request<BrainList>('GET', '/api/brains', undefined, { background: true });
}

export function createBrain(label: string): Promise<BrainInfo> {
  return request<BrainInfo>('POST', '/api/brains', { label });
}

export function renameBrain(id: string, label: string): Promise<BrainInfo> {
  return request<BrainInfo>('PATCH', `/api/brains/${id}`, { label });
}

export function pauseBrain(id: string, paused: boolean): Promise<BrainInfo> {
  return request<BrainInfo>('PATCH', `/api/brains/${id}`, { paused });
}

export function reorderBrains(ids: string[]): Promise<BrainList> {
  return request<BrainList>('PUT', '/api/brains/order', { ids });
}

export function makeDefault(id: string): Promise<BrainInfo> {
  return request<BrainInfo>('POST', `/api/brains/${id}/default`);
}

// -- delete and the trash (round 8 X1-X5) ---------------------------------------------------

export interface TrashedBrain {
  id: string;
  label: string;
  external_folder: boolean;
  trashed_at: string;
  /** When the server deletes it for good. */
  purge_at: string;
}

export interface TrashList {
  brains: TrashedBrain[];
  days: number;
}

/** What a delete stops, shown before the owner confirms. */
export interface BrainTies {
  reminders: number;
  webhooks: number;
  channels: string[];
  mcp_servers: number;
  plugins: number;
  projects: number;
  conversations: number;
  learning: boolean;
}

export const brainTies = (id: string) => request<BrainTies>('GET', `/api/brains/${id}/ties`);
export const trashBrain = (id: string, code: string) =>
  request<TrashedBrain>('POST', `/api/brains/${id}/trash`, { code });
export const listTrash = () => request<TrashList>('GET', '/api/brains/trash');
export const restoreBrain = (id: string) => request<BrainInfo>('POST', `/api/brains/trash/${id}/restore`);
/** Delete for good. No code (M12, owner 03/12): moving it to the trash took one. */
export const purgeBrain = (id: string) => request<undefined>('POST', `/api/brains/trash/${id}/purge`, {});

/** How often the screen asks about a running export or import, and the first wait before a
 * lost piece is sent again (tests make both short). */
export const polling = { ms: 1500, retryMs: 1000 };

// -- export (round 8 Z1, Z2) ---------------------------------------------------------------

export type ExportKind = 'knowledge' | 'full';

export interface ExportJob {
  id: string;
  kind: ExportKind;
  state: 'working' | 'ready' | 'failed';
  name: string;
  size: number;
  error: string | null;
  /** Files of the notes that are not in the export, and the first 50 names. */
  left_out?: number;
  left_names?: string[];
}

export const startExport = (id: string, kind: ExportKind, code = '', password = '') =>
  request<ExportJob>('POST', `/api/brains/${id}/export`, { kind, code, password });
export const exportStatus = (job: string) =>
  request<ExportJob>('GET', `/api/brains/exports/${job}`, undefined, { background: true });
export const exportFileUrl = (job: string) => `/api/brains/exports/${job}/file`;

// -- import (round 7 B5, round 8 Z3, Z4) ---------------------------------------------------

/** Something the import switched off, with the screen of the new Brain that turns it on. */
export interface DisabledItem {
  key: string;
  label: string;
  count: number;
  screen: string;
  /** ``/b/<new id>/<screen>``. */
  path: string;
}

export interface ImportJob {
  id: string;
  state: 'uploading' | 'working' | 'done' | 'failed';
  size: number;
  received: number;
  /** Largest piece the server takes. */
  chunk: number;
  kind: 'knowledge' | 'full' | 'notes' | null;
  brain_id: string | null;
  label: string | null;
  disabled: DisabledItem[];
  /** Files left out (hidden files, programs, unknown types). */
  skipped: number;
  error: string | null;
  /** Passwords that may still be tried on a sealed file before it must be sent again. */
  tries_left: number;
}

export const startUpload = (size: number, name: string) =>
  request<ImportJob>('POST', '/api/brains/imports', { size, name: name.slice(0, 255) });
export const importStatus = (job: string) =>
  request<ImportJob>('GET', `/api/brains/imports/${job}`, undefined, { background: true });
export const finishImport = (job: string, label: string, password: string) =>
  request<ImportJob>('POST', `/api/brains/imports/${job}/finish`, { label: label.trim() || null, password });

/** A sealed "Toàn bộ" file starts with these bytes (server brains/sealed.py). */
const SEALED_MAGIC = 'EVEBRAIN';

export async function isSealedFile(file: Blob): Promise<boolean> {
  const head = await file.slice(0, SEALED_MAGIC.length).arrayBuffer();
  return new TextDecoder().decode(head) === SEALED_MAGIC;
}

/**
 * Send ``file`` in pieces from where the server stands. A lost piece is sent again (three tries,
 * a growing wait); when the server says it holds a different amount (409 ``upload_offset``),
 * sending goes on from there. Calling again with the same job resumes the upload.
 */
export async function sendFile(
  job: ImportJob,
  file: Blob,
  onProgress: (received: number) => void,
  signal?: AbortSignal,
  wait: (ms: number) => Promise<void> = (ms) => new Promise((r) => setTimeout(r, ms)),
): Promise<ImportJob> {
  let current = job;
  let offset = job.received;
  let failures = 0;
  while (offset < file.size) {
    const piece = file.slice(offset, Math.min(offset + current.chunk, file.size));
    try {
      current = await requestBytes<ImportJob>('PUT', `/api/brains/imports/${job.id}?offset=${offset}`, piece, signal);
      offset = current.received;
      failures = 0;
      onProgress(offset);
    } catch (err) {
      if (signal?.aborted) throw err;
      if (err instanceof ApiError && err.code === 'upload_offset' && typeof err.details.received === 'number') {
        offset = err.details.received;
        continue;
      }
      // Answers that will not change on a retry; only a lost connection or a busy server is
      // retried. "transfer_busy": the server still reads the piece whose connection dropped.
      const busy = err instanceof ApiError && (err.status === 429 || err.code === 'transfer_busy');
      if (err instanceof ApiError && err.status < 500 && !busy) throw err;
      failures += 1;
      if (failures > 3) throw err;
      await wait(polling.retryMs * 2 ** (failures - 1));
    }
  }
  return current;
}

// -- open a server folder (round 8 M1-M3) --------------------------------------------------

export interface FolderEntry {
  name: string;
  notes: number;
  /** More notes than were counted. */
  more: boolean;
}

export interface FolderListing {
  /** False when the server has no EVE_BRAIN_OPEN_ROOTS. */
  enabled: boolean;
  roots: string[];
  root: number;
  path: string;
  folders: FolderEntry[];
  /** Markdown notes in this folder and below it. */
  notes: number;
  /** More notes than were counted. */
  more?: boolean;
}

export const browseFolders = (root: number, path: string) =>
  request<FolderListing>('GET', `/api/brains/folders?root=${root}&path=${encodeURIComponent(path)}`);
export const openFolder = (root: number, path: string, label: string) =>
  request<BrainInfo>('POST', '/api/brains/folders/open', { root, path, label });

const BRAIN_PATH = /^\/b\/([a-z0-9]{8})(?=\/|$)/;

/** The Brain id at the start of a page path (``/b/<id>/chat``), or null. */
export function brainInPath(pathname: string): string | null {
  return BRAIN_PATH.exec(pathname)?.[1] ?? null;
}

/** ``pathname`` without its ``/b/<id>`` part ("/" when nothing is left). */
export function withoutBrain(pathname: string): string {
  const rest = pathname.replace(BRAIN_PATH, '');
  return rest === '' ? '/' : rest;
}

/** Open another Brain. A full page load, so nothing of the old Brain stays in memory. */
export function openBrain(id: string, screenPath: string): void {
  window.location.assign(`/b/${id}${screenPath}`);
}
