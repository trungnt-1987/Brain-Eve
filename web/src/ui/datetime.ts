// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One place that turns times into text, following the display choices (M9.2 B1): date order,
// 12/24-hour clock and time zone. Every screen calls these instead of toLocaleString, so a
// change in Settings shows the same way everywhere.
import type { DateFormat } from '../api';
import i18n from '../i18n';
import { displayState } from './display';

type When = Date | string | number;

export const DATE_FORMATS: readonly DateFormat[] = ['dmy', 'ymd', 'mdy', 'dmy_dot'];

export interface DateTimeOptions {
  dateFormat: DateFormat;
  hour12: boolean;
  /** IANA name; undefined = this device's own zone. */
  timeZone: string | undefined;
  locale: string;
}

/** The choices in force now: the saved ones, else the server's zone, dd/mm/yyyy and 24 hours. */
export function currentOptions(): DateTimeOptions {
  const { prefs, serverTimezone } = displayState();
  return {
    dateFormat: prefs.date_format ?? 'dmy',
    hour12: prefs.hour12 ?? false,
    timeZone: usableZone(prefs.timezone ?? serverTimezone ?? undefined),
    locale: i18n.language === 'en' ? 'en-GB' : 'vi-VN',
  };
}

/** Making a formatter costs fifty times what using it does, and lists format hundreds of times: one for
 * each language, zone and shape is kept. */
const formatters = new Map<string, Intl.DateTimeFormat>();

export function formatter(locale: string, options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  // No zone means the zone of the device, which a trip can change while Eve is open.
  if (!options.timeZone) return new Intl.DateTimeFormat(locale, options);
  const key = `${locale} ${JSON.stringify(options)}`;
  let found = formatters.get(key);
  if (!found) formatters.set(key, (found = new Intl.DateTimeFormat(locale, options)));
  return found;
}

/** Zones asked for so far: known here or not. */
const askedZones = new Map<string, boolean>();

/** The zone if this browser knows it; a zone only the server knows falls back to the device. */
export function usableZone(zone: string | undefined): string | undefined {
  if (!zone) return undefined;
  let known = askedZones.get(zone);
  if (known === undefined) {
    try {
      new Intl.DateTimeFormat('en-US', { timeZone: zone });
      known = true;
    } catch {
      known = false;
    }
    askedZones.set(zone, known);
  }
  return known ? zone : undefined;
}

function toDate(when: When): Date {
  return when instanceof Date ? when : new Date(when);
}

function parts(date: Date, timeZone: string | undefined): { y: string; m: string; d: string } {
  const out = { y: '', m: '', d: '' };
  const fmt = formatter('en-US', { timeZone, year: 'numeric', month: '2-digit', day: '2-digit' });
  for (const part of fmt.formatToParts(date)) {
    if (part.type === 'year') out.y = part.value;
    else if (part.type === 'month') out.m = part.value;
    else if (part.type === 'day') out.d = part.value;
  }
  return out;
}

function joinDate(format: DateFormat, p: { y: string; m: string; d: string }, withYear: boolean): string {
  switch (format) {
    case 'ymd':
      return withYear ? `${p.y}-${p.m}-${p.d}` : `${p.m}-${p.d}`;
    case 'mdy':
      return withYear ? `${p.m}/${p.d}/${p.y}` : `${p.m}/${p.d}`;
    case 'dmy_dot':
      return withYear ? `${p.d}.${p.m}.${p.y}` : `${p.d}.${p.m}`;
    default:
      return withYear ? `${p.d}/${p.m}/${p.y}` : `${p.d}/${p.m}`;
  }
}

/** "27/11/2026" (or the chosen order). */
export function formatDate(when: When, options: DateTimeOptions = currentOptions()): string {
  const date = toDate(when);
  if (Number.isNaN(date.getTime())) return '';
  return joinDate(options.dateFormat, parts(date, options.timeZone), true);
}

/** "27/11": day and month only, for short lists. */
export function formatDayMonth(when: When, options: DateTimeOptions = currentOptions()): string {
  const date = toDate(when);
  if (Number.isNaN(date.getTime())) return '';
  return joinDate(options.dateFormat, parts(date, options.timeZone), false);
}

/** "15:30", or "3:30 PM" / "3:30 CH" on the 12-hour clock. */
export function formatTime(when: When, options: DateTimeOptions = currentOptions()): string {
  const date = toDate(when);
  if (Number.isNaN(date.getTime())) return '';
  return formatter(options.locale, {
    timeZone: options.timeZone,
    hour: options.hour12 ? 'numeric' : '2-digit',
    minute: '2-digit',
    ...(options.hour12 ? { hour12: true } : { hourCycle: 'h23' as const }),
  }).format(date);
}

/** "27/11/2026 15:30". */
export function formatDateTime(when: When, options: DateTimeOptions = currentOptions()): string {
  const date = toDate(when);
  if (Number.isNaN(date.getTime())) return '';
  return `${formatDate(date, options)} ${formatTime(date, options)}`;
}

/** "thứ Sáu, 27/11/2026": the weekday in the UI language, then the date. */
export function formatLongDate(when: When, options: DateTimeOptions = currentOptions()): string {
  const date = toDate(when);
  if (Number.isNaN(date.getTime())) return '';
  const weekday = formatter(options.locale, { timeZone: options.timeZone, weekday: 'long' }).format(date);
  return `${weekday}, ${formatDate(date, options)}`;
}

/** The hour of day (0-23) in the chosen zone, e.g. for "Chào buổi sáng". */
export function hourOf(when: When, options: DateTimeOptions = currentOptions()): number {
  const date = toDate(when);
  const hour = formatter('en-US', { timeZone: options.timeZone, hour: '2-digit', hourCycle: 'h23' })
    .formatToParts(date)
    .find((p) => p.type === 'hour')?.value;
  const value = Number(hour);
  return Number.isFinite(value) ? value % 24 : date.getHours();
}

/** Whether two instants fall on the same calendar day in the chosen zone. */
export function sameDay(a: When, b: When, options: DateTimeOptions = currentOptions()): boolean {
  const pa = parts(toDate(a), options.timeZone);
  const pb = parts(toDate(b), options.timeZone);
  return pa.y === pb.y && pa.m === pb.m && pa.d === pb.d;
}

/** What a ``datetime-local`` field shows for an instant: "2026-11-27T15:30" in the chosen zone. */
export function toField(when: When, options: DateTimeOptions = currentOptions()): string {
  const date = toDate(when);
  if (Number.isNaN(date.getTime())) return '';
  const p = parts(date, options.timeZone);
  return `${p.y}-${p.m}-${p.d}T${formatTime(date, { ...options, locale: 'en-GB', hour12: false })}`;
}

/** The instant that such a field names, as ISO text; null when it is empty or no time. */
export function fromField(text: string, options: DateTimeOptions = currentOptions()): string | null {
  const wanted = /^\d{4}-/.test(text) ? Date.parse(`${text}:00Z`) : NaN;
  if (Number.isNaN(wanted)) return null;
  // The clock of the zone at a guess says how far off the guess is; twice, for the days the clock changes.
  let at = wanted;
  for (let k = 0; k < 2; k += 1) at += wanted - Date.parse(`${toField(at, options)}:00Z`);
  return new Date(at).toISOString();
}

/** "UTC+07:00" for a zone at ``when``. */
export function offsetLabel(zone: string, when: Date = new Date()): string {
  try {
    const name = new Intl.DateTimeFormat('en-US', { timeZone: zone, timeZoneName: 'longOffset' })
      .formatToParts(when)
      .find((p) => p.type === 'timeZoneName')?.value;
    if (!name || name === 'GMT') return 'UTC+00:00';
    return name.replace('GMT', 'UTC');
  } catch {
    return '';
  }
}

/** Every zone this browser knows, current IANA spellings first-class. */
export function knownZones(): string[] {
  const intl = Intl as unknown as { supportedValuesOf?: (key: string) => string[] };
  let zones: string[];
  try {
    zones = intl.supportedValuesOf?.('timeZone') ?? [];
  } catch {
    zones = [];
  }
  if (zones.length === 0) zones = [...COMMON_ZONES];
  // Browsers list some old spellings; Eve stores the current IANA names.
  const mapped = zones.map((z) => RENAMED[z] ?? z);
  if (!mapped.includes('UTC')) mapped.push('UTC');
  return [...new Set(mapped)].sort();
}

/** Shown at the top of the list. */
export const COMMON_ZONES = [
  'Asia/Ho_Chi_Minh',
  'Asia/Bangkok',
  'Asia/Singapore',
  'Asia/Tokyo',
  'Europe/London',
  'Europe/Berlin',
  'America/New_York',
  'America/Los_Angeles',
  'UTC',
] as const;

const RENAMED: Record<string, string> = {
  'Asia/Saigon': 'Asia/Ho_Chi_Minh',
  'Asia/Calcutta': 'Asia/Kolkata',
  'Asia/Katmandu': 'Asia/Kathmandu',
  'Asia/Rangoon': 'Asia/Yangon',
  'Europe/Kiev': 'Europe/Kyiv',
};
