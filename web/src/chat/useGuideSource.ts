// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "Theo hướng dẫn: …" line under an answer (v0.4.0): shown unless the owner switched it off
// in this browser (the side panel, "Hướng dẫn đã dùng"). The answer itself is unchanged.
import { useCallback, useSyncExternalStore } from 'react';

const KEY = 'eve.chat.guideSource';
const CHANGED = 'eve-guide-source-changed';

function read(): boolean {
  try {
    return localStorage.getItem(KEY) !== 'off';
  } catch {
    return true;
  }
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener(CHANGED, onChange);
  window.addEventListener('storage', onChange);
  return () => {
    window.removeEventListener(CHANGED, onChange);
    window.removeEventListener('storage', onChange);
  };
}

export function useGuideSource(): [boolean, (on: boolean) => void] {
  const on = useSyncExternalStore(subscribe, read, () => true);
  const set = useCallback((next: boolean) => {
    try {
      localStorage.setItem(KEY, next ? 'on' : 'off');
    } catch {
      // A browser that keeps nothing: the switch lasts until the page closes.
    }
    window.dispatchEvent(new Event(CHANGED));
  }, []);
  return [on, set];
}
