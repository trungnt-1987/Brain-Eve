// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Hoàn tác" toasts (round 10, K1): a short note with an Undo button for 8 seconds after a
// delete, a move to another column or a tick. A delete is only sent when the 8 seconds are
// over, or sooner when the owner leaves the screen, hides the page or closes the tab (M9 PR8b
// security review: a delete the owner saw must not be lost); a move is sent at once and Undo
// moves the card back.
import { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { usePhone } from '../../ui/usePhone';

export const UNDO_MS = 8000;
const MAX_TOASTS = 3;

/** A title inside a note: a long one is cut, so the note stays a line or two (QA3-005). */
export function inNote(title: string, max = 60): string {
  const chars = [...title];
  return chars.length > max ? `${chars.slice(0, max).join('').trimEnd()}…` : title;
}

export interface UndoEntry {
  id: number;
  text: string;
  /** Put things back as they were. */
  undo?: () => unknown;
  /** The change is final: send the delete. ``leaving``: the page is being hidden or closed,
   * so a request should use ``keepalive`` to outlive it. */
  commit?: (how: { leaving: boolean }) => unknown;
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
        Promise.resolve(entry.commit({ leaving: false })).catch((err: Error) => setError(err.message));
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
      setEntries((list) => {
        // At most MAX_TOASTS notes show, but only a note whose change is already sent (a move,
        // a tick) may leave early. A delete that still waits is only sent when its Undo is
        // over, so its note stays until then: nothing is purged while its Undo is out of
        // reach (QA3-002).
        let extra = list.length + 1 - MAX_TOASTS;
        const kept = list.filter((e) => {
          if (extra <= 0 || e.commit) return true;
          extra -= 1;
          return false;
        });
        return [...kept, full];
      });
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

  // Leaving the screen, hiding the page or closing the tab ends every pending toast: what was
  // deleted is deleted. A phone may close a hidden tab without another event.
  useEffect(() => {
    const pending = live.current;
    const allTimers = timers.current;
    const flush = (leaving: boolean) => {
      for (const timer of allTimers.values()) window.clearTimeout(timer);
      allTimers.clear();
      const entries = [...pending.values()];
      pending.clear();
      for (const entry of entries) void Promise.resolve(entry.commit?.({ leaving })).catch(() => undefined);
      return entries.length > 0;
    };
    const onHide = () => {
      if (document.visibilityState !== 'hidden') return;
      if (flush(true)) setEntries([]);
    };
    const onPageHide = () => {
      if (flush(true)) setEntries([]);
    };
    document.addEventListener('visibilitychange', onHide);
    window.addEventListener('pagehide', onPageHide);
    return () => {
      document.removeEventListener('visibilitychange', onHide);
      window.removeEventListener('pagehide', onPageHide);
      flush(false);
    };
  }, []);

  return { push, entries, undo, dismiss: finish, error };
}

export function UndoToasts({ undo }: { undo: Undo }) {
  const { t } = useTranslation();
  const phone = usePhone();
  if (undo.entries.length === 0 && !undo.error) return null;
  const toasts = (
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
  // On a phone they show over the bottom sheets, wherever the list that owns them sits.
  return phone ? createPortal(toasts, document.body) : toasts;
}
