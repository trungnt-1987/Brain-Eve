// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Auto-lock (M9 PR2). The server locks a session it has not heard from for `minutes`; this
// hook makes the page agree with it. Typing, clicking, scrolling or moving the pointer in
// any tab counts as use. When the owner is using the page without calling the API, one
// small "activity" request a minute keeps the server's clock in step. After `minutes`
// without use the page locks itself at once instead of waiting for a 423. `minutes` 0 means the
// owner switched auto-lock off (M12).
import { useEffect, useRef } from 'react';

import { lastActivity, reportActivity } from '../api';
import { listenSession, postSession } from './sessionChannel';

const CHECK_MS = 5_000;
const BEAT_MS = 60_000;
const SHARE_MS = 5_000;
const INPUT_EVENTS = ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart', 'scroll'] as const;

export function useIdleLock(minutes: number, onIdle: () => void): void {
  const onIdleRef = useRef(onIdle);
  useEffect(() => {
    onIdleRef.current = onIdle;
  });

  useEffect(() => {
    // Auto-lock switched off (M12): nothing to watch; the server does not lock either.
    if (minutes <= 0) return;
    const limit = minutes * 60_000;
    const start = Date.now();
    let lastUse = start; // any tab
    let lastLocalUse = start; // this tab
    let lastBeat = start;
    let lastShared = 0;
    let fired = false;

    const mark = () => {
      const now = Date.now();
      lastUse = now;
      lastLocalUse = now;
      if (now - lastShared >= SHARE_MS) {
        lastShared = now;
        postSession({ type: 'active', at: now });
      }
    };
    const stopListening = listenSession((message) => {
      if (message.type === 'active') lastUse = Math.max(lastUse, Math.min(message.at, Date.now()));
    });

    const tick = () => {
      if (fired) return;
      const now = Date.now();
      if (now - lastUse >= limit) {
        fired = true;
        onIdleRef.current();
        return;
      }
      const heard = Math.max(lastActivity(), lastBeat);
      if (lastLocalUse > heard && now - heard >= BEAT_MS) {
        lastBeat = now;
        reportActivity().catch(() => undefined);
      }
    };
    const onVisible = () => {
      if (document.visibilityState === 'visible') tick();
    };

    for (const name of INPUT_EVENTS) window.addEventListener(name, mark, { capture: true, passive: true });
    document.addEventListener('visibilitychange', onVisible);
    const timer = window.setInterval(tick, CHECK_MS);
    return () => {
      for (const name of INPUT_EVENTS) window.removeEventListener(name, mark, { capture: true });
      document.removeEventListener('visibilitychange', onVisible);
      window.clearInterval(timer);
      stopListening();
    };
  }, [minutes]);
}
