// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Width and open/closed state of the chat list and the context panel. Kept in this browser
// only (round 2: column sizes are a per-device choice), so a phone and a PC can differ.
import { type KeyboardEvent, type PointerEvent, useCallback, useState } from 'react';

export interface Columns {
  list: number;
  side: number;
  listOpen: boolean;
  sideOpen: boolean;
}

export const LIMITS = { list: [200, 420], side: [220, 420] } as const;
const KEY = 'eve.chat.columns';
const DEFAULTS: Columns = { list: 280, side: 300, listOpen: true, sideOpen: true };

const clamp = (value: number, [min, max]: readonly [number, number]) =>
  Math.round(Math.min(max, Math.max(min, value)));

export function readColumns(): Columns {
  try {
    const raw = JSON.parse(window.localStorage.getItem(KEY) ?? 'null') as Partial<Columns> | null;
    if (!raw || typeof raw !== 'object') return DEFAULTS;
    return {
      list: clamp(Number(raw.list) || DEFAULTS.list, LIMITS.list),
      side: clamp(Number(raw.side) || DEFAULTS.side, LIMITS.side),
      listOpen: raw.listOpen !== false,
      sideOpen: raw.sideOpen !== false,
    };
  } catch {
    return DEFAULTS;
  }
}

function store(columns: Columns) {
  try {
    window.localStorage.setItem(KEY, JSON.stringify(columns));
  } catch {
    // ignore: the sizes just will not survive a reload
  }
}

export function useColumns() {
  const [columns, setColumns] = useState<Columns>(readColumns);

  const change = useCallback((patch: Partial<Columns>) => {
    setColumns((old) => {
      const next = {
        ...old,
        ...patch,
        list: clamp(patch.list ?? old.list, LIMITS.list),
        side: clamp(patch.side ?? old.side, LIMITS.side),
      };
      store(next);
      return next;
    });
  }, []);

  /** Props for a drag handle: pointer drag, or arrow keys (16 px a step) when focused. */
  const handle = useCallback(
    (which: 'list' | 'side') => ({
      onPointerDown(event: PointerEvent<HTMLElement>) {
        event.preventDefault();
        const startX = event.clientX;
        const start = which === 'list' ? columns.list : columns.side;
        const target = event.currentTarget;
        target.setPointerCapture?.(event.pointerId);
        const move = (e: globalThis.PointerEvent) => {
          const delta = e.clientX - startX;
          change({ [which]: which === 'list' ? start + delta : start - delta });
        };
        const up = () => {
          window.removeEventListener('pointermove', move);
          window.removeEventListener('pointerup', up);
        };
        window.addEventListener('pointermove', move);
        window.addEventListener('pointerup', up);
      },
      onKeyDown(event: KeyboardEvent<HTMLElement>) {
        const step = event.key === 'ArrowRight' ? 16 : event.key === 'ArrowLeft' ? -16 : 0;
        if (!step) return;
        event.preventDefault();
        change(which === 'list' ? { list: columns.list + step } : { side: columns.side - step });
      },
    }),
    [change, columns.list, columns.side],
  );

  return { columns, change, handle };
}
