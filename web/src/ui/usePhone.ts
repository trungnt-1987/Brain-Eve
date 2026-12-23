// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One question, one answer: is this the phone layout (v0.1.29)? The same line (720 px) as the
// phone blocks of the style sheets, the bottom bar and the phone top bar. Tablets and computers are
// wider and keep their own layout.
import { useSyncExternalStore } from 'react';

export const PHONE_QUERY = '(max-width: 720px)';

export const isPhone = (): boolean => typeof window.matchMedia === 'function' && window.matchMedia(PHONE_QUERY).matches;

/* One listener for the whole app: when a phone is turned, every part changes its layout in the same
   render, so that a form can hand its text over (useKept). */
const listeners = new Set<() => void>();
let list: MediaQueryList | null = null;
let turned = false;
/** A screen drawn anew reads its data first: until then its forms are not back. */
const SETTLE_MS = 8000;
const settled = new Set<() => void>();
let settling: number | undefined;
const tell = () => {
  turned = true;
  window.setTimeout(() => (turned = false));
  window.clearTimeout(settling);
  settling = window.setTimeout(() => {
    settling = undefined;
    settled.forEach((run) => run());
  }, SETTLE_MS);
  listeners.forEach((listener) => listener());
};
/** Whether the layout is changing in this very render: what goes away and what comes is the same screen. */
export const isTurning = (): boolean => turned;
/** Whether it changed a moment ago: the screen may still be coming back. */
export const justTurned = (): boolean => settling !== undefined;
/** Run ``run`` each time a screen had the time to come back after a change of layout. */
export const afterTurn = (run: () => void): void => void settled.add(run);

function subscribe(listener: () => void): () => void {
  if (listeners.size === 0 && typeof window.matchMedia === 'function') {
    list = window.matchMedia(PHONE_QUERY);
    list.addEventListener?.('change', tell);
  }
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
    if (listeners.size > 0) return;
    list?.removeEventListener?.('change', tell);
    list = null;
  };
}

export function usePhone(): boolean {
  return useSyncExternalStore(subscribe, isPhone);
}
