// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { describe, expect, it } from 'vitest';

import '../features/channels/i18n';
import '../features/tasks/i18n';
import i18n from './index';
import en from './en.json';
import vi from './vi.json';

function keys(obj: object, prefix = ''): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    typeof v === 'object' && v !== null ? keys(v as object, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

describe('translations', () => {
  it('vi and en have the same keys', () => {
    expect(keys(en).sort()).toEqual(keys(vi).sort());
  });

  it('feature bundles (tasks, channels) also have the same keys in vi and en', () => {
    const store = (lng: string) => i18n.getResourceBundle(lng, 'translation') as object;
    expect(keys(store('en')).sort()).toEqual(keys(store('vi')).sort());
  });

  it('sets <html lang> from the current language (WCAG 3.1.1)', () => {
    expect(document.documentElement.lang).toBe(i18n.language);
  });

  it('never mention any brand other than Eve', () => {
    expect(JSON.stringify([vi, en]).toLowerCase()).not.toMatch(/javis|jarvis/);
  });
});
