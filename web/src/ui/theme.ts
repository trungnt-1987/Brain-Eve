// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Light / dark / system colour mode. The choice is a per-browser preference (decision
// round 2), so it lives in localStorage; "system" follows the OS setting through CSS.
import { useCallback, useSyncExternalStore } from 'react';

export const THEMES = ['light', 'dark', 'system'] as const;
export type Theme = (typeof THEMES)[number];

const STORAGE_KEY = 'eve.theme';
const listeners = new Set<() => void>();
let current: Theme | null = null;

export function storedTheme(): Theme {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    if (value && (THEMES as readonly string[]).includes(value)) return value as Theme;
  } catch {
    // storage blocked (private mode): follow the OS
  }
  return 'system';
}

/** Sets <html data-theme>; "system" removes it so the prefers-color-scheme rules apply. */
export function applyTheme(theme: Theme): void {
  const root = document.documentElement;
  if (theme === 'system') delete root.dataset.theme;
  else root.dataset.theme = theme;
}

export function setTheme(theme: Theme): void {
  current = theme;
  try {
    window.localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // ignore: the choice just will not survive a reload
  }
  applyTheme(theme);
  listeners.forEach((notify) => notify());
}

function snapshot(): Theme {
  if (current === null) current = storedTheme();
  return current;
}

function subscribe(notify: () => void): () => void {
  listeners.add(notify);
  return () => listeners.delete(notify);
}

export function useTheme(): [Theme, (theme: Theme) => void] {
  const theme = useSyncExternalStore(subscribe, snapshot, () => 'system' as Theme);
  const change = useCallback((next: Theme) => setTheme(next), []);
  return [theme, change];
}
