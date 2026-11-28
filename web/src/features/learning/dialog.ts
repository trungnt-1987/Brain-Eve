// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Keyboard rules of the Tự học dialogs (H5 approve, C1 "Học ngay" list): focus starts on the
// element given, Esc closes, Tab stays inside, and the focus goes back where it was.
import { useEffect, type RefObject } from 'react';

const FOCUSABLE = 'button:not(:disabled), input:not(:disabled), a[href]';

export function useDialogKeys(
  box: RefObject<HTMLElement | null>,
  start: RefObject<HTMLElement | null>,
  onClose: () => void,
): void {
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    start.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      } else if (event.key === 'Tab' && box.current) {
        const items = Array.from(box.current.querySelectorAll<HTMLElement>(FOCUSABLE));
        const first = items[0];
        const last = items[items.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      opener?.focus?.();
    };
  }, [box, start, onClose]);
}
