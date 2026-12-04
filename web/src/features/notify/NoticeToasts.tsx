// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Toasts while the web is open (round 11, T6): reminders, failed jobs and warnings pop up at the
// bottom right for 8 seconds; a click opens what the notice is about. Other notices only raise
// the number on the bell. A pointer or keyboard focus on a toast holds it (WCAG 2.2.1).
import { X } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { InboxItem } from '../tasks/api';
import './i18n';
import { CategoryIcon, categoryLabel, toastTitle, wantsToast } from './kinds';
import './notify.css';

export const TOAST_MS = 8000;
/** At most this many at once; the oldest goes first. */
export const MAX_TOASTS = 3;

export interface NoticeToastsState {
  toasts: InboxItem[];
  /** Show the notice if its kind pops up (T6). */
  offer: (item: InboxItem) => void;
  dismiss: (id: number) => void;
  hold: (id: number, held: boolean) => void;
}

export function useNoticeToasts(): NoticeToastsState {
  const [toasts, setToasts] = useState<InboxItem[]>([]);
  const timers = useRef(new Map<number, number>());

  const dismiss = useCallback((id: number) => {
    const timer = timers.current.get(id);
    if (timer !== undefined) window.clearTimeout(timer);
    timers.current.delete(id);
    setToasts((list) => list.filter((item) => item.id !== id));
  }, []);

  const start = useCallback(
    (id: number) => {
      const old = timers.current.get(id);
      if (old !== undefined) window.clearTimeout(old);
      timers.current.set(
        id,
        window.setTimeout(() => dismiss(id), TOAST_MS),
      );
    },
    [dismiss],
  );

  const offer = useCallback(
    (item: InboxItem) => {
      if (!wantsToast(item)) return;
      setToasts((list) => {
        if (list.some((x) => x.id === item.id)) return list;
        const next = [...list, item];
        for (const gone of next.slice(0, Math.max(0, next.length - MAX_TOASTS))) {
          const timer = timers.current.get(gone.id);
          if (timer !== undefined) window.clearTimeout(timer);
          timers.current.delete(gone.id);
        }
        return next.slice(-MAX_TOASTS);
      });
      start(item.id);
    },
    [start],
  );

  const hold = useCallback(
    (id: number, held: boolean) => {
      if (held) {
        const timer = timers.current.get(id);
        if (timer !== undefined) window.clearTimeout(timer);
        timers.current.delete(id);
      } else {
        start(id);
      }
    },
    [start],
  );

  useEffect(() => {
    const all = timers.current;
    return () => {
      for (const timer of all.values()) window.clearTimeout(timer);
      all.clear();
    };
  }, []);

  return { toasts, offer, dismiss, hold };
}

interface Props {
  state: NoticeToastsState;
  onOpen: (item: InboxItem) => void;
}

export function NoticeToasts({ state, onOpen }: Props) {
  const { t } = useTranslation();
  return (
    <section className="nt-toasts" aria-label={t('notify.toast.region')} aria-live="polite">
      {state.toasts.map((item) => (
        <div
          key={item.id}
          className={`nt-toast nt-toast-${item.category}`}
          onPointerEnter={() => state.hold(item.id, true)}
          onPointerLeave={() => state.hold(item.id, false)}
          onFocus={() => state.hold(item.id, true)}
          onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null)) state.hold(item.id, false);
          }}
        >
          <button
            type="button"
            className="nt-toast-main"
            onClick={() => {
              state.dismiss(item.id);
              onOpen(item);
            }}
          >
            <CategoryIcon category={item.category} />
            <span>
              <small>{categoryLabel(item.category, t)}</small>
              <b>{toastTitle(item, t)}</b>
            </span>
          </button>
          <button
            type="button"
            className="icon-btn nt-toast-close"
            aria-label={t('notify.toast.close')}
            onClick={() => state.dismiss(item.id)}
          >
            <X aria-hidden="true" />
          </button>
        </div>
      ))}
    </section>
  );
}
