// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Calendar days for the Nhiệm vụ page (M9 PR6). A day is a "YYYY-MM-DD" key in the time zone
// of Settings > Hiển thị. A due date without a time is stored as midnight UTC of its calendar
// day, so its key is read in UTC; a due time is read in the chosen zone. The server uses the
// same rules (eve/jobs/kanban.py), so "today" and "overdue" mean the same on both sides.
import { currentOptions, formatTime } from '../../ui/datetime';
import type { Card } from './api';

export type DayKey = string;

/** "HH:MM" as a clock in the format of Settings > Hiển thị (24 or 12 hours). */
export function clockText(hhmm: string): string {
  const [h = 0, m = 0] = hhmm.split(':').map(Number);
  return formatTime(new Date(Date.UTC(2026, 0, 1, h, m)), { ...currentOptions(), timeZone: 'UTC' });
}

/** The device's zone when none is chosen. */
export function zoneOrDevice(timeZone: string | undefined): string {
  return timeZone ?? Intl.DateTimeFormat().resolvedOptions().timeZone ?? 'UTC';
}

interface WallClock {
  y: number;
  m: number;
  d: number;
  h: number;
  mi: number;
}

function wall(date: Date, timeZone: string): WallClock {
  const out: WallClock = { y: 0, m: 0, d: 0, h: 0, mi: 0 };
  const fmt = new Intl.DateTimeFormat('en-US', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  });
  for (const part of fmt.formatToParts(date)) {
    const value = Number(part.value);
    if (part.type === 'year') out.y = value;
    else if (part.type === 'month') out.m = value;
    else if (part.type === 'day') out.d = value;
    else if (part.type === 'hour') out.h = value % 24;
    else if (part.type === 'minute') out.mi = value;
  }
  return out;
}

const pad = (n: number) => String(n).padStart(2, '0');

function keyOf(y: number, m: number, d: number): DayKey {
  return `${String(y).padStart(4, '0')}-${pad(m)}-${pad(d)}`;
}

function split(key: DayKey): [number, number, number] {
  const [y = 1970, m = 1, d = 1] = key.split('-').map(Number);
  return [y, m, d];
}

/** The calendar day of an instant in ``timeZone``. */
export function dayKey(when: Date | string, timeZone: string): DayKey {
  const w = wall(typeof when === 'string' ? new Date(when) : when, timeZone);
  return keyOf(w.y, w.m, w.d);
}

/** "HH:MM" of an instant in ``timeZone``. */
export function clockOf(when: Date | string, timeZone: string): string {
  const w = wall(typeof when === 'string' ? new Date(when) : when, timeZone);
  return `${pad(w.h)}:${pad(w.mi)}`;
}

/** Days later (or earlier, with a negative ``n``). */
export function addDays(key: DayKey, n: number): DayKey {
  const [y, m, d] = split(key);
  const date = new Date(Date.UTC(y, m - 1, d + n));
  return keyOf(date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate());
}

/** 0 = Sunday ... 6 = Saturday. */
export function weekday(key: DayKey): number {
  const [y, m, d] = split(key);
  return new Date(Date.UTC(y, m - 1, d)).getUTCDay();
}

/** "Thứ Hai tới": the Monday of next week (a Monday gives the one a week later). */
export function nextMonday(key: DayKey): DayKey {
  const wd = weekday(key);
  return addDays(key, wd === 0 ? 1 : 8 - wd);
}

/** The ISO string the server stores for a date without a time. */
export function allDayIso(key: DayKey): string {
  return `${key}T00:00:00Z`;
}

/** The instant of a wall-clock time ("HH:MM") on ``key`` in ``timeZone``. */
export function localToIso(key: DayKey, clock: string, timeZone: string): string {
  const [y, m, d] = split(key);
  const [h = 0, mi = 0] = clock.split(':').map(Number);
  const guess = Date.UTC(y, m - 1, d, h, mi);
  const offsetAt = (t: number) => {
    const w = wall(new Date(t), timeZone);
    return Date.UTC(w.y, w.m - 1, w.d, w.h, w.mi) - t;
  };
  let t = guess - offsetAt(guess);
  t = guess - offsetAt(t); // a second pass settles a change of offset (summer time)
  return new Date(t).toISOString();
}

/** The day a card is due, or null. */
export function cardDay(card: Pick<Card, 'due_at' | 'due_all_day'>, timeZone: string): DayKey | null {
  if (!card.due_at) return null;
  return card.due_all_day ? card.due_at.slice(0, 10) : dayKey(card.due_at, timeZone);
}

export function isOverdue(card: Card, now: Date, timeZone: string): boolean {
  if (!card.due_at || card.column === 'done') return false;
  if (card.due_all_day) return (cardDay(card, timeZone) ?? '') < dayKey(now, timeZone);
  return new Date(card.due_at) < now;
}

/** The chips above the board (round 10, B1). */
export const FILTERS = ['all', 'today', 'upcoming', 'overdue', 'nodate', 'done'] as const;
export type Filter = (typeof FILTERS)[number];

/** "Sắp tới": due in the seven days after today. */
export const UPCOMING_DAYS = 7;

export function matchesFilter(card: Card, filter: Filter, now: Date, timeZone: string): boolean {
  if (filter === 'all') return true;
  if (filter === 'done') return card.column === 'done';
  if (card.column === 'done') return false;
  const day = cardDay(card, timeZone);
  const today = dayKey(now, timeZone);
  switch (filter) {
    case 'today':
      return day === today;
    case 'upcoming':
      return day !== null && day > today && day <= addDays(today, UPCOMING_DAYS);
    case 'overdue':
      return isOverdue(card, now, timeZone);
    case 'nodate':
      return day === null;
    default:
      return true;
  }
}

/** Monday-first weeks covering a month, for the month calendars (C5, E5). */
export function monthGrid(year: number, month: number): DayKey[][] {
  const first = keyOf(year, month, 1);
  const start = addDays(first, -((weekday(first) + 6) % 7));
  const weeks: DayKey[][] = [];
  let day = start;
  do {
    const week: DayKey[] = [];
    for (let i = 0; i < 7; i += 1) {
      week.push(day);
      day = addDays(day, 1);
    }
    weeks.push(week);
  } while (split(day)[1] === month);
  return weeks;
}

export function monthOf(key: DayKey): { year: number; month: number } {
  const [year, month] = split(key);
  return { year, month };
}

export function shiftMonth(year: number, month: number, delta: number): { year: number; month: number } {
  const index = year * 12 + (month - 1) + delta;
  return { year: Math.floor(index / 12), month: (index % 12) + 1 };
}

/** The 30-minute steps of the time list (C5). */
export const TIME_STEPS: readonly string[] = Array.from({ length: 48 }, (_, i) => `${pad(Math.floor(i / 2))}:${i % 2 ? '30' : '00'}`);
