// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { type RefObject, useEffect, useRef } from 'react';

/**
 * Closes a small menu or popover the standard way (v0.1.22, owner 19/12: the "..." menu only closed
 * by clicking "..." again): a press anywhere outside ``box`` closes it, and so does Esc. ``box``
 * should hold both the button that opens the popover and the popover, so that pressing the button
 * keeps toggling it. ``onClose(true)`` comes from Esc: put the focus back on the opening button.
 */
export function useDismiss(open: boolean, box: RefObject<HTMLElement | null>, onClose: (fromKey: boolean) => void) {
  // The latest onClose without re-adding the listeners on every render.
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });

  useEffect(() => {
    if (!open) return;
    const outside = (event: Event) => {
      const el = box.current;
      if (el && event.target instanceof Node && el.contains(event.target)) return;
      close.current(false);
    };
    const key = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return;
      event.preventDefault();
      close.current(true);
    };
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('keydown', key);
    return () => {
      document.removeEventListener('pointerdown', outside, true);
      document.removeEventListener('keydown', key);
    };
  }, [open, box]);
}
