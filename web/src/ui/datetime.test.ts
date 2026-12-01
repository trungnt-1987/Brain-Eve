// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import {
  type DateTimeOptions,
  formatDate,
  formatDateTime,
  formatDayMonth,
  formatLongDate,
  formatTime,
  hourOf,
  knownZones,
  offsetLabel,
  sameDay,
  usableZone,
} from './datetime';

// 27/11/2026 08:05 UTC = 15:05 in Ho Chi Minh City, 09:05 in Berlin.
const AT = '2026-11-27T08:05:00Z';
const VN: DateTimeOptions = { dateFormat: 'dmy', hour12: false, timeZone: 'Asia/Ho_Chi_Minh', locale: 'vi-VN' };

describe('date and time format (M9.2)', () => {
  it('writes the date in the chosen order', () => {
    expect(formatDate(AT, VN)).toBe('27/11/2026');
    expect(formatDate(AT, { ...VN, dateFormat: 'ymd' })).toBe('2026-11-27');
    expect(formatDate(AT, { ...VN, dateFormat: 'mdy' })).toBe('11/27/2026');
    expect(formatDate(AT, { ...VN, dateFormat: 'dmy_dot' })).toBe('27.11.2026');
    expect(formatDayMonth(AT, VN)).toBe('27/11');
    expect(formatDayMonth(AT, { ...VN, dateFormat: 'ymd' })).toBe('11-27');
  });

  it('uses the chosen time zone and clock', () => {
    expect(formatTime(AT, VN)).toBe('15:05');
    expect(formatTime(AT, { ...VN, timeZone: 'Europe/Berlin' })).toBe('09:05');
    expect(formatTime(AT, { ...VN, hour12: true, locale: 'en-GB' })).toMatch(/^3:05\s?pm$/i);
    expect(formatDateTime(AT, VN)).toBe('27/11/2026 15:05');
    // The day can differ between zones.
    expect(formatDate('2026-11-27T20:00:00Z', VN)).toBe('28/11/2026');
    expect(formatDate('2026-11-27T20:00:00Z', { ...VN, timeZone: 'UTC' })).toBe('27/11/2026');
  });

  it('names the weekday in the UI language', () => {
    expect(formatLongDate(AT, { ...VN, locale: 'en-GB' })).toBe('Friday, 27/11/2026');
    expect(formatLongDate(AT, VN).toLowerCase()).toContain('sáu');
  });

  it('compares days in the chosen zone', () => {
    expect(sameDay('2026-11-27T16:00:00Z', '2026-11-27T18:00:00Z', VN)).toBe(false);
    expect(sameDay('2026-11-27T16:00:00Z', '2026-11-27T18:00:00Z', { ...VN, timeZone: 'UTC' })).toBe(true);
  });

  it('returns empty text for a broken date', () => {
    expect(formatDate('not a date', VN)).toBe('');
    expect(formatDateTime('', VN)).toBe('');
  });

  it('drops a zone the browser does not know', () => {
    expect(usableZone('Asia/Ho_Chi_Minh')).toBe('Asia/Ho_Chi_Minh');
    expect(usableZone('Mars/Olympus')).toBeUndefined();
    expect(usableZone(undefined)).toBeUndefined();
  });

  it('lists zones with current spellings and offsets', () => {
    const zones = knownZones();
    expect(zones).toContain('UTC');
    expect(zones).not.toContain('Asia/Saigon');
    expect(offsetLabel('Asia/Ho_Chi_Minh', new Date(AT))).toBe('UTC+07:00');
    expect(offsetLabel('UTC', new Date(AT))).toBe('UTC+00:00');
  });

  it('reads the hour of day in the chosen zone (overview greeting)', () => {
    expect(hourOf(AT, VN)).toBe(15);
    expect(hourOf(AT, { ...VN, timeZone: 'Europe/Berlin' })).toBe(9);
    expect(hourOf('2026-11-27T17:30:00Z', VN)).toBe(0);
  });
});
