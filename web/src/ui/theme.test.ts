// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { afterEach, describe, expect, it, vi } from 'vitest';

import { applyTheme, setTheme, storedTheme } from './theme';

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
