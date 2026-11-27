// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/brain (Second Brain vault).
import { request } from './api';

export interface NoteSummary {
  path: string;
  title: string;
  folder: string;
  tags: string[];
  /** When the file last changed (only in the list). */
  modified_at?: string | null;
}

export interface Note extends NoteSummary {
  frontmatter: Record<string, unknown>;
  body: string;
  links: string[];
  backlinks: string[];
  content_hash: string;
}

export interface SearchHit {
  path: string;
  title: string;
  score: number;
  snippet: string;
}

export interface GraphNode {
  id: string;
  title: string;
  folder: string;
  tags: string[];
  missing: boolean;
}

export interface GraphData {
  nodes: GraphNode[];
  edges: { source: string; target: string }[];
}

const enc = (path: string) => path.split('/').map(encodeURIComponent).join('/');

export const listNotes = () => request<NoteSummary[]>('GET', '/api/brain/notes');
export const readNote = (path: string) => request<Note>('GET', `/api/brain/notes/${enc(path)}`);
export const searchNotes = (q: string) =>
  request<SearchHit[]>('GET', `/api/brain/search?q=${encodeURIComponent(q)}`);
export const getGraph = () => request<GraphData>('GET', '/api/brain/graph');
export const deleteNote = (path: string) =>
  request<undefined>('DELETE', `/api/brain/notes/${enc(path)}`);
export interface SaveOptions {
  /** A save from the note editor: the server folds an editing session into one commit. */
  session?: boolean;
  /** "Restore this version": the commit the text came from (named in the history). */
  restoredFrom?: string;
  /** "New note": the server refuses (409) instead of replacing a note that exists. */
  create?: boolean;
}

export interface Saved {
  note: Note;
  commit: string | null;
  /** Folded into the editing session's commit. */
  merged?: boolean;
}

export const saveNote = (
  path: string,
  body: string,
  frontmatter: Record<string, unknown>,
  baseHash: string | null,
  options: SaveOptions = {},
) =>
  request<Saved>('PUT', `/api/brain/notes/${enc(path)}`, {
    body,
    frontmatter,
    base_hash: baseHash,
    session: options.session ?? false,
    restored_from: options.restoredFrom ?? null,
    create: options.create ?? false,
  });

export interface HistoryEntry {
  sha: string;
  date: string;
  author: string;
  message: string;
}

export const noteHistory = (path: string, limit = 50) =>
  request<HistoryEntry[]>('GET', `/api/brain/history?path=${encodeURIComponent(path)}&limit=${limit}`);
export const noteVersion = (path: string, sha: string) =>
  request<Note>('GET', `/api/brain/history/version?path=${encodeURIComponent(path)}&sha=${encodeURIComponent(sha)}`);
