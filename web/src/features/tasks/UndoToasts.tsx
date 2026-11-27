// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Hoàn tác" toasts (round 10, K1): a short note with an Undo button for 8 seconds after a
// delete, a move to another column or a tick. A delete is only sent when the 8 seconds are
// over (or the page closes the toast by leaving the screen); a move is sent at once and Undo
// moves the card back.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

export const UNDO_MS = 8000;

export interface UndoEntry {
  id: number;
  text: string;
  /** Put things back as they were. */
  undo?: () => unknown;
  /** The change is final: send the delete. */
  commit?: () => unknown;
}

export interface Undo {
  push: (entry: Omit<UndoEntry, 'id'>) => void;
  entries: UndoEntry[];
  undo: (id: number) => void;
  dismiss: (id: number) => void;
  error: string | null;
}

export function useUndo(): Undo {
  const [entries, setEntries] = useState<UndoEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const timers = useRef(new Map<number, number>());
  const live = useRef(new Map<number, UndoEntry>());
  const next = useRef(1);

  const drop = useCallback((id: number) => {
    const timer = timers.current.get(id);
    if (timer !== undefined) window.clearTimeout(timer);
    timers.current.delete(id);
    live.current.delete(id);
    setEntries((list) => list.filter((e) => e.id !== id));
  }, []);

  const finish = useCallback(
    (id: number) => {
      const entry = live.current.get(id);
      drop(id);
      if (entry?.commit) {
        Promise.resolve(entry.commit()).catch((err: Error) => setError(err.message));
      }
    },
    [drop],
  );

  const push = useCallback(
    (entry: Omit<UndoEntry, 'id'>) => {
      const id = next.current;
      next.current += 1;
      const full = { ...entry, id };
      live.current.set(id, full);
      setEntries((list) => [...list.slice(-2), full]);
      timers.current.set(
        id,
        window.setTimeout(() => finish(id), UNDO_MS),
      );
    },
    [finish],
  );

  const undo = useCallback(
    (id: number) => {
      const entry = live.current.get(id);
      drop(id);
      if (entry?.undo) {
        Promise.resolve(entry.undo()).catch((err: Error) => setError(err.message));
      }
    },
    [drop],
  );

  // Leaving the screen ends every pending toast: what was deleted is deleted.
  useEffect(() => {
    const pending = live.current;
    const allTimers = timers.current;
    return () => {
      for (const timer of allTimers.values()) window.clearTimeout(timer);
      for (const entry of pending.values()) void Promise.resolve(entry.commit?.()).catch(() => undefined);
      pending.clear();
    };
  }, []);

  return { push, entries, undo, dismiss: finish, error };
}

export function UndoToasts({ undo }: { undo: Undo }) {
  const { t } = useTranslation();
  if (undo.entries.length === 0 && !undo.error) return null;
  return (
    <div className="tk-toasts" role="status" aria-live="polite">
      {undo.error && <p className="tk-toast tk-toast-error">{t('tasks.undo.failed', { message: undo.error })}</p>}
      {undo.entries.map((entry) => (
        <div key={entry.id} className="tk-toast">
          <span>{entry.text}</span>
          {entry.undo && (
            <button type="button" className="tk-toast-btn" onClick={() => undo.undo(entry.id)}>
              {t('tasks.undo.action')}
            </button>
          )}
        </div>
      ))}
    </div>
  );
}
