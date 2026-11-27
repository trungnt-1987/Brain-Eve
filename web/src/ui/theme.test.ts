// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  applyTheme,
  isDark,
  lightAt,
  setFontSize,
  setSchedule,
  setTheme,
  storedFontSize,
  storedSchedule,
  storedTheme,
} from './theme';

afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
  delete document.documentElement.dataset.theme;
});

describe('theme', () => {
  it('defaults to the OS setting and ignores unknown stored values', () => {
    expect(storedTheme()).toBe('system');
    window.localStorage.setItem('eve.theme', 'neon');
    expect(storedTheme()).toBe('system');
  });

  it('stores the choice and sets <html data-theme>; system removes it', () => {
    setTheme('dark');
    expect(window.localStorage.getItem('eve.theme')).toBe('dark');
    expect(document.documentElement.dataset.theme).toBe('dark');
    setTheme('system');
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });

  it('still applies the theme when storage is blocked', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    setTheme('light');
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(storedTheme()).toBe('system');
    applyTheme('system');
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });
});

describe('theme by schedule and font size (M9.2)', () => {
  afterEach(() => {
    setTheme('system');
    delete document.documentElement.dataset.fontSize;
  });

  it('is light between the two times and dark otherwise, also across midnight', () => {
    const day = { light: '06:00', dark: '18:00' };
    expect(lightAt(new Date(2026, 10, 27, 5, 59), day)).toBe(false);
    expect(lightAt(new Date(2026, 10, 27, 6, 0), day)).toBe(true);
    expect(lightAt(new Date(2026, 10, 27, 17, 59), day)).toBe(true);
    expect(lightAt(new Date(2026, 10, 27, 18, 0), day)).toBe(false);
    const night = { light: '20:00', dark: '04:00' };
    expect(lightAt(new Date(2026, 10, 27, 23, 0), night)).toBe(true);
    expect(lightAt(new Date(2026, 10, 27, 3, 59), night)).toBe(true);
    expect(lightAt(new Date(2026, 10, 27, 12, 0), night)).toBe(false);
    expect(lightAt(new Date(2026, 10, 27, 12, 0), { light: '07:00', dark: '07:00' })).toBe(false);
    // Broken times fall back to 06:00-18:00.
    expect(lightAt(new Date(2026, 10, 27, 12, 0), { light: '25:00', dark: 'x' })).toBe(true);
  });

  it('keeps the schedule in storage and paints by it', () => {
    expect(storedSchedule()).toEqual({ light: '06:00', dark: '18:00' });
    setSchedule({ light: '07:30', dark: '19:15' });
    expect(window.localStorage.getItem('eve.theme.schedule')).toBe('07:30-19:15');
    expect(storedSchedule()).toEqual({ light: '07:30', dark: '19:15' });
    setSchedule({ light: 'nope', dark: '19:15' });
    expect(storedSchedule()).toEqual({ light: '07:30', dark: '19:15' });
    setTheme('schedule');
    expect(window.localStorage.getItem('eve.theme')).toBe('schedule');
    applyTheme('schedule', new Date(2026, 10, 27, 12, 0));
    expect(document.documentElement.dataset.theme).toBe('light');
    applyTheme('schedule', new Date(2026, 10, 27, 22, 0));
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(isDark('schedule', new Date(2026, 10, 27, 22, 0))).toBe(true);
  });

  it('ignores a broken stored schedule', () => {
    window.localStorage.setItem('eve.theme.schedule', '06:00-18:00-99:00');
    expect(storedSchedule()).toEqual({ light: '06:00', dark: '18:00' });
    window.localStorage.setItem('eve.theme.schedule', '<script>');
    expect(storedSchedule()).toEqual({ light: '06:00', dark: '18:00' });
  });

  it('sets the font size on <html>; medium is the bare default', () => {
    expect(storedFontSize()).toBe('medium');
    setFontSize('large');
    expect(document.documentElement.dataset.fontSize).toBe('large');
    expect(window.localStorage.getItem('eve.fontsize')).toBe('large');
    setFontSize('medium');
    expect(document.documentElement.dataset.fontSize).toBeUndefined();
    window.localStorage.setItem('eve.fontsize', 'huge');
    expect(storedFontSize()).toBe('medium');
  });
});
