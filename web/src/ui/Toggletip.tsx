// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A small "(i)" or "?" button that shows its text in a bubble on a press (v0.1.16 QA): a title
// tooltip never shows on a phone. Escape, a press elsewhere or the button again closes it.
import { type ReactNode, useEffect, useId, useRef, useState } from 'react';

import './toggletip.css';

export function Toggletip({ label, text, children }: { label: string; text: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const box = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('pointerdown', away);
    document.addEventListener('keydown', key);
    return () => {
      document.removeEventListener('pointerdown', away);
      document.removeEventListener('keydown', key);
    };
  }, [open]);

  return (
    <span className="toggletip" ref={box}>
      <button
        type="button"
        className="toggletip-btn"
        aria-label={label}
        aria-expanded={open}
        aria-controls={id}
        title={text}
        onClick={() => setOpen((v) => !v)}
      >
        {children}
      </button>
      <span id={id} role="status" className={open ? 'toggletip-bubble' : 'visually-hidden'}>
        {open ? text : ''}
      </span>
    </span>
  );
}
