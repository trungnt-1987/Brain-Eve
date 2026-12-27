// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The page comes back in front of the person: another tab was open, the phone was locked, or
// another window had the focus.

/** A tab that is shown again also gets the focus: both within this time are one return. */
const ONCE_MS = 1000;

export const isShown = (): boolean => document.visibilityState === 'visible';

/** Call ``run`` each time the page is shown or focused again; returns how to stop. */
export function onSeenAgain(run: () => void): () => void {
  let last = -Infinity;
  const seen = () => {
    if (!isShown() || performance.now() - last < ONCE_MS) return;
    last = performance.now();
    run();
  };
  document.addEventListener('visibilitychange', seen);
  window.addEventListener('focus', seen);
  return () => {
    document.removeEventListener('visibilitychange', seen);
    window.removeEventListener('focus', seen);
  };
}
