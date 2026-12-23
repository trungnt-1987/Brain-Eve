// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Keyboard rules of the Tự học dialogs (H5 approve, C1 "Học thêm" list): focus starts on the
// element given, Esc closes, Tab stays inside, and the focus goes back where it was.
// The element that opened the dialog is read once, when it opens, and a new ``onClose``
// (a parent re-render) does not restart the rules (security review F12). On a phone the browser's Back
// closes the dialog as well (v0.1.29).
import { useEffect, useRef, type RefObject } from 'react';

import { useLayer } from '../../ui/Sheet';

const FOCUSABLE = 'button:not(:disabled), input:not(:disabled), a[href]';

export function useDialogKeys(
  box: RefObject<HTMLElement | null>,
  start: RefObject<HTMLElement | null>,
  onClose: () => void,
  question = false,
): void {
  const onTop = useLayer(onClose, question);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  }, [onClose]);

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    start.current?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (!onTop()) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        close.current();
      } else if (event.key === 'Tab' && box.current) {
        const items = Array.from(box.current.querySelectorAll<HTMLElement>(FOCUSABLE));
        if (items.length === 0) {
          // Everything is disabled while saving: keep the focus on the dialog itself.
          event.preventDefault();
          box.current.focus();
          return;
        }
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
  }, [box, start, onTop]);
}
