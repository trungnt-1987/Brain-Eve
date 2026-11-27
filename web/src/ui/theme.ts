// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Colour mode and font size: per-browser preferences (decision round 2, M9.2), kept in
// localStorage. "system" follows the OS setting through CSS; "schedule" is light between two
// times of day and dark otherwise (M9.2 A3, the idea of ma_nguon-mau's auto mode, rewritten).
import { useCallback, useSyncExternalStore } from 'react';

export const THEMES = ['light', 'dark', 'system', 'schedule'] as const;
export type Theme = (typeof THEMES)[number];

export const FONT_SIZES = ['small', 'medium', 'large'] as const;
export type FontSize = (typeof FONT_SIZES)[number];

/** Light from ``light`` until ``dark`` (both "HH:MM"); may wrap past midnight. */
export interface Schedule {
  light: string;
  dark: string;
}

export const DEFAULT_SCHEDULE: Schedule = { light: '06:00', dark: '18:00' };

const STORAGE_KEY = 'eve.theme';
const SCHEDULE_KEY = 'eve.theme.schedule';
const FONT_KEY = 'eve.fontsize';
const listeners = new Set<() => void>();
let current: Theme | null = null;
let currentSchedule: Schedule | null = null;
let currentFont: FontSize | null = null;
let clock: ReturnType<typeof setInterval> | null = null;

function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null; // storage blocked (private mode)
  }
}

function write(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // ignore: the choice just will not survive a reload
  }
}

/** Minutes since midnight for "HH:MM", or -1 when the text is not a time. */
export function toMinutes(value: string): number {
  const match = /^(\d{1,2}):(\d{2})$/.exec(value.trim());
  if (!match) return -1;
  const hours = Number(match[1]);
  const minutes = Number(match[2]);
  if (hours > 23 || minutes > 59) return -1;
  return hours * 60 + minutes;
}

/** Whether ``date`` falls in the light part of ``schedule``. Equal times mean dark all day. */
export function lightAt(date: Date, schedule: Schedule): boolean {
  let from = toMinutes(schedule.light);
  let to = toMinutes(schedule.dark);
  if (from < 0 || to < 0) {
    from = toMinutes(DEFAULT_SCHEDULE.light);
    to = toMinutes(DEFAULT_SCHEDULE.dark);
  }
  if (from === to) return false;
  const now = date.getHours() * 60 + date.getMinutes();
  return from < to ? now >= from && now < to : now >= from || now < to;
}

export function storedTheme(): Theme {
  const value = read(STORAGE_KEY);
  if (value && (THEMES as readonly string[]).includes(value)) return value as Theme;
  return 'system';
}

export function storedSchedule(): Schedule {
  const [light = '', dark = '', ...rest] = (read(SCHEDULE_KEY) ?? '').split('-');
  if (rest.length === 0 && toMinutes(light) >= 0 && toMinutes(dark) >= 0) return { light, dark };
  return { ...DEFAULT_SCHEDULE };
}

export function storedFontSize(): FontSize {
  const value = read(FONT_KEY);
  if (value && (FONT_SIZES as readonly string[]).includes(value)) return value as FontSize;
  return 'medium';
}

function scheduleSnapshot(): Schedule {
  if (currentSchedule === null) currentSchedule = storedSchedule();
  return currentSchedule;
}

/** The mode the page shows now; "system" resolves through the OS setting. */
export function isDark(theme: Theme, now: Date = new Date()): boolean {
  if (theme === 'dark') return true;
  if (theme === 'light') return false;
  if (theme === 'schedule') return !lightAt(now, scheduleSnapshot());
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches;
}

/** Sets <html data-theme>; "system" removes it so the prefers-color-scheme rules apply. */
export function applyTheme(theme: Theme, now: Date = new Date()): void {
  const root = document.documentElement;
  if (theme === 'system') delete root.dataset.theme;
  else if (theme === 'schedule') root.dataset.theme = isDark('schedule', now) ? 'dark' : 'light';
  else root.dataset.theme = theme;
  // "schedule" needs a look at the clock now and then; the other modes do not.
  if (theme === 'schedule' && clock === null) {
    clock = setInterval(() => {
      if (snapshot() !== 'schedule') return;
      const before = root.dataset.theme;
      applyTheme('schedule');
      if (root.dataset.theme !== before) listeners.forEach((notify) => notify());
    }, 30_000);
  } else if (theme !== 'schedule' && clock !== null) {
    clearInterval(clock);
    clock = null;
  }
}

export function applyFontSize(size: FontSize): void {
  const root = document.documentElement;
  if (size === 'medium') delete root.dataset.fontSize;
  else root.dataset.fontSize = size;
}

export function setTheme(theme: Theme): void {
  current = theme;
  write(STORAGE_KEY, theme);
  applyTheme(theme);
  listeners.forEach((notify) => notify());
}

export function setSchedule(schedule: Schedule): void {
  if (toMinutes(schedule.light) < 0 || toMinutes(schedule.dark) < 0) return;
  currentSchedule = { light: schedule.light, dark: schedule.dark };
  write(SCHEDULE_KEY, `${schedule.light}-${schedule.dark}`);
  if (snapshot() === 'schedule') applyTheme('schedule');
  listeners.forEach((notify) => notify());
}

export function setFontSize(size: FontSize): void {
  currentFont = size;
  write(FONT_KEY, size);
  applyFontSize(size);
  listeners.forEach((notify) => notify());
}

function snapshot(): Theme {
  if (current === null) current = storedTheme();
  return current;
}

function fontSnapshot(): FontSize {
  if (currentFont === null) currentFont = storedFontSize();
  return currentFont;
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

export function useSchedule(): [Schedule, (schedule: Schedule) => void] {
  const schedule = useSyncExternalStore(subscribe, scheduleSnapshot, () => DEFAULT_SCHEDULE);
  return [schedule, setSchedule];
}

export function useFontSize(): [FontSize, (size: FontSize) => void] {
  const size = useSyncExternalStore(subscribe, fontSnapshot, () => 'medium' as FontSize);
  return [size, setFontSize];
}

/** Whether the page is dark now; follows the "schedule" clock too. */
export function useIsDark(): boolean {
  const [theme] = useTheme();
  const dark = useSyncExternalStore(subscribe, () => isDark(snapshot()), () => false);
  return theme === 'light' ? false : theme === 'dark' ? true : dark;
}
