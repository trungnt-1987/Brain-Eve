// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Sending a recorded file (v0.1.30): in pieces, so that a lost connection costs one piece and each
// request stays far under the limits of the proxies in front of Eve. Like a recording it goes on while
// another page of Eve is open. After the tab was closed, choosing the same file again sends the rest.
import { useSyncExternalStore } from 'react';

import { ApiError } from '../../api';
import { finishMeeting, type Meeting, putPart } from './api';

const PIECE_BYTES = 4 * 1024 * 1024;
const WAIT_MS = [1000, 3000, 8000, 15_000];

export interface Upload {
  sent: number;
  size: number;
  offline: boolean;
  /** The disk of the server is full; it goes on by itself once there is room. */
  full: boolean;
  /** An error code of the server; the upload stopped. */
  error: string | null;
}

let uploads: ReadonlyMap<string, Upload> = new Map();
const listeners = new Set<() => void>();

function show(id: string, change: Upload | null): void {
  const next = new Map(uploads);
  if (change) next.set(id, change);
  else next.delete(id);
  uploads = next;
  const busy = [...next.values()].some((u) => u.error === null);
  window.removeEventListener('beforeunload', warn);
  if (busy) window.addEventListener('beforeunload', warn);
  listeners.forEach((listener) => listener());
}

function warn(event: BeforeUnloadEvent): void {
  event.preventDefault();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The upload of this meeting in this tab, or null. */
export const useUpload = (id: string): Upload | null => useSyncExternalStore(subscribe, () => uploads.get(id) ?? null);

const rest = (ms: number) =>
  new Promise<void>((resolve) => {
    const done = () => {
      window.clearTimeout(timer);
      window.removeEventListener('online', done);
      resolve();
    };
    const timer = window.setTimeout(done, ms);
    window.addEventListener('online', done);
  });

/** Eve's own refusal; a page of a proxy or a tunnel on the way has no code of Eve's and is waited out. */
const isFinal = (error: unknown): error is ApiError =>
  error instanceof ApiError && error.code !== 'http_error' && error.status >= 400 && error.status < 500 && ![401, 408, 423, 429].includes(error.status);

/** Whether ``file`` can be the one this upload began with; ``sendFile`` has the server compare. */
export const isSameFile = (meeting: Meeting, file: File): boolean => file.size === meeting.file_bytes;

/** How much of the file the server has. */
export const receivedBytes = ({ received, file_bytes: size }: Pick<Meeting, 'received' | 'file_bytes'>): number =>
  received.reduce((sum, seq) => sum + Math.max(0, Math.min(PIECE_BYTES, size - seq * PIECE_BYTES)), 0);

/** Send ``file`` for ``meeting``; resolves with the meeting once the server has all of it. */
export async function sendFile(meeting: Meeting, file: File): Promise<Meeting | null> {
  const { id } = meeting;
  const running = uploads.get(id);
  if (running && running.error === null) return null;
  const count = Math.ceil(file.size / PIECE_BYTES);
  const have = new Set(meeting.received);
  /** A piece that arrived earlier goes once more: with other bytes the server refuses it, so that another
   * file of the same size is never joined to the first one. */
  let check = meeting.received[0];
  const size = file.size;
  let sent = receivedBytes(meeting);
  const say = (change: Partial<Upload> = {}) => show(id, { sent, size, offline: false, full: false, error: null, ...change });
  say();
  for (let seq = 0, tries = 0; seq <= count; ) {
    try {
      if (check !== undefined) {
        await putPart(id, 1, check, file.slice(check * PIECE_BYTES, (check + 1) * PIECE_BYTES));
        check = undefined;
      }
      if (seq === count) {
        const done = await finishMeeting(id, [{ take: 1, parts: count }]);
        show(id, null);
        return done;
      }
      if (!have.has(seq)) {
        const piece = file.slice(seq * PIECE_BYTES, (seq + 1) * PIECE_BYTES);
        await putPart(id, 1, seq, piece);
        sent += piece.size;
      }
      seq += 1;
      tries = 0;
      say();
    } catch (error) {
      if (isFinal(error) || error instanceof DOMException) {
        // DOMException other than a timeout: the file was changed or removed while it was read.
        const timeout = error instanceof DOMException && (error.name === 'TimeoutError' || error.name === 'AbortError');
        if (!timeout) {
          const other = check !== undefined && error instanceof ApiError && error.status === 409 && error.details.status === undefined;
          const field = other ? 'other' : error instanceof ApiError ? error.details.field : 'read';
          say({ error: typeof field === 'string' ? field : 'generic' });
          return null;
        }
      }
      const full = error instanceof ApiError && error.status === 507;
      say({ full, offline: !full });
      await rest(WAIT_MS[Math.min(tries, WAIT_MS.length - 1)] ?? 1000);
      tries += 1;
    }
  }
  return null;
}
