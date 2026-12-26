// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import '../features/channels/i18n';
import '../features/learning/i18n';
import '../features/tasks/i18n';
import { JOB_ERROR_CODES } from '../features/tasks/errors';
import i18n, { LANGUAGES, rememberLanguage, storedLanguage } from './index';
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

  it('every key written out in a t(…) call is in the dictionaries', async () => {
    await Promise.all(Object.values(import.meta.glob(['../**/*{i18n,I18n,i18n-tasks}.ts'])).map((load) => load()));
    const sources = import.meta.glob<string>(['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}'], { query: '?raw', import: 'default', eager: true });
    const missing = Object.entries(sources).flatMap(([file, text]) =>
      [...text.matchAll(/\bt\(\s*(['"`])([\w-]+(?:\.[\w-]+)+)\1/g)]
        .map((found) => found[2] as string)
        .filter((key) => !LANGUAGES.every((lng) => (i18n.getFixedT(lng)(key, { count: 2, returnObjects: true }) as unknown) !== key))
        .map((key) => `${file}: ${key}`),
    );
    expect(Object.keys(sources).length).toBeGreaterThan(100);
    expect(missing).toEqual([]);
  });

  it('every language pack has a bundle and every job error code', () => {
    expect(Object.keys(i18n.store.data).sort()).toEqual([...LANGUAGES].sort());
    for (const lng of LANGUAGES) {
      const errors = (i18n.getResourceBundle(lng, 'translation') as { tasks: { jobs: { errors: object } } }).tasks
        .jobs.errors;
      expect(Object.keys(errors).sort(), lng).toEqual([...JOB_ERROR_CODES].sort());
    }
  });

  it('starts in the language of the Windows setup until another one is chosen', () => {
    const before = window.localStorage.getItem('eve.lang');
    window.localStorage.removeItem('eve.lang');
    expect(storedLanguage()).toBe('vi');
    window.__EVE_LANG__ = 'en';
    expect(storedLanguage()).toBe('en');
    rememberLanguage('vi');
    expect(storedLanguage()).toBe('vi');
    delete window.__EVE_LANG__;
    if (before === null) window.localStorage.removeItem('eve.lang');
    else window.localStorage.setItem('eve.lang', before);
  });

  it('sets <html lang> from the current language (WCAG 3.1.1)', () => {
    expect(document.documentElement.lang).toBe(i18n.language);
  });

  it('never mention any brand other than Eve', () => {
    expect(JSON.stringify([vi, en]).toLowerCase()).not.toMatch(/javis|jarvis/);
  });
});
