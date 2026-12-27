// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One way to copy for the whole app (DEV4-07). Plain-HTTP pages (a LAN address) have no
// clipboard API, so there is a second way; when both fail the person is told instead of a button
// that does nothing.
import { useCallback, useEffect, useRef, useState } from 'react';

import i18n from '../i18n';

const NOTE_MS = 5000;

/** Put text on the clipboard; returns false when the browser refuses (no HTTPS, no focus). */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // No clipboard API: a hidden textarea and the old command.
    const focused = document.activeElement;
    try {
      const area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand('copy');
      area.remove();
      return ok;
    } catch {
      return false;
    } finally {
      if (focused instanceof HTMLElement) focused.focus({ preventScroll: true });
    }
  }
}

/** Copy, and say so on the screen when it did not work. */
export async function copyOrSay(text: string): Promise<boolean> {
  const ok = await copyText(text);
  document.querySelector('.copy-failed')?.remove();
  if (!ok) {
    const note = document.createElement('p');
    note.className = 'copy-failed';
    note.setAttribute('role', 'alert');
    note.textContent = i18n.t('common.copyFailed');
    document.body.appendChild(note);
    window.setTimeout(() => note.remove(), NOTE_MS);
  }
  return ok;
}

/** ``[copied, copy]`` for a "Chép" button; the mark goes after ``ms`` (0: it stays). */
export function useCopy(ms = 2000): [copied: boolean, copy: (text: string) => void, reset: () => void] {
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const copy = useCallback(
    (text: string) => {
      window.clearTimeout(timer.current);
      void copyOrSay(text).then((ok) => {
        setCopied(ok);
        if (ok && ms) timer.current = window.setTimeout(() => setCopied(false), ms);
      });
    },
    [ms],
  );
  return [copied, copy, useCallback(() => setCopied(false), [])];
}
