// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Holding a finger on something opens its actions (v0.1.29, phone layout). ``press(run)`` gives the
// handlers of one element, so a list needs the hook once. A finger that moves is scrolling; the click
// that follows a long press is swallowed. A right click and the menu key do the same as holding.
import { type MouseEvent, type PointerEvent, useEffect, useRef } from 'react';

const HOLD_MS = 450;
const MOVE_PX = 10;

export function useLongPress() {
  const timer = useRef<number | undefined>(undefined);
  const from = useRef({ x: 0, y: 0 });
  const fired = useRef(false);
  const stop = () => {
    window.clearTimeout(timer.current);
    timer.current = undefined;
  };
  useEffect(() => stop, []);

  return (run: () => void) => ({
    onPointerDown: (event: PointerEvent) => {
      fired.current = false;
      stop();
      if (event.pointerType === 'mouse') return;
      from.current = { x: event.clientX, y: event.clientY };
      timer.current = window.setTimeout(() => {
        fired.current = true;
        run();
      }, HOLD_MS);
    },
    onPointerMove: (event: PointerEvent) => {
      if (timer.current === undefined) return;
      if (Math.hypot(event.clientX - from.current.x, event.clientY - from.current.y) > MOVE_PX) stop();
    },
    onPointerUp: stop,
    onPointerCancel: stop,
    onContextMenu: (event: MouseEvent) => {
      // A picture and a link keep the browser's own menu (save, open in a new tab).
      if ((event.target as Element).closest('a, img')) return;
      event.preventDefault();
      if (fired.current) return;
      stop();
      fired.current = true;
      run();
    },
    onClickCapture: (event: MouseEvent) => {
      if (!fired.current) return;
      fired.current = false;
      event.preventDefault();
      event.stopPropagation();
    },
  });
}
