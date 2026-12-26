// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The words of a language are fetched when it is used (v0.1.34). Each case starts with none.
import { beforeEach, describe, expect, it, vi } from 'vitest';

async function fresh(stored: string | null, broken: string[] = []) {
  vi.resetModules();
  for (const lang of ['vi', 'en']) {
    vi.doMock(`./${lang}.json`, () => {
      if (broken.includes(lang)) throw new Error('no connection');
      return { default: { hello: lang === 'vi' ? 'Xin chào' : 'Hello' } };
    });
  }
  if (stored === null) window.localStorage.removeItem('eve.lang');
  else window.localStorage.setItem('eve.lang', stored);
  return import('./index');
}

describe('the words of a language', () => {
  beforeEach(() => {
    vi.doUnmock('./vi.json');
    vi.doUnmock('./en.json');
  });

  it('come alone at the start, the others when they are chosen', async () => {
    const { default: i18n, startLanguage, switchLanguage } = await fresh(null);
    expect(await startLanguage()).toBe(true);
    expect(i18n.t('hello')).toBe('Xin chào');
    expect(i18n.hasResourceBundle('en', 'translation')).toBe(false);
    await switchLanguage('en');
    expect(i18n.language).toBe('en');
    expect(i18n.t('hello')).toBe('Hello');
    expect(document.documentElement.lang).toBe('en');
  });

  it('start in the language chosen before', async () => {
    const { default: i18n, startLanguage } = await fresh('en');
    await startLanguage();
    expect(i18n.t('hello')).toBe('Hello');
    expect(i18n.hasResourceBundle('vi', 'translation')).toBe(false);
  });

  it('follow the last choice when a slower one arrives after it', async () => {
    const { default: i18n, startLanguage, switchLanguage } = await fresh(null);
    await startLanguage();
    await Promise.all([switchLanguage('en'), switchLanguage('vi')]);
    expect(i18n.language).toBe('vi');
  });

  it('stay as they are when the others cannot be fetched, and the start says when there are none', async () => {
    const first = await fresh(null, ['en']);
    await first.startLanguage();
    const said = vi.fn();
    window.addEventListener(first.LANGUAGE_NOT_LOADED, said, { once: true });
    await first.switchLanguage('en');
    expect(said).toHaveBeenCalledTimes(1); // the page says why nothing changed (RQA1-02)
    expect(first.default.t('hello')).toBe('Xin chào');
    const second = await fresh('en', ['en']);
    expect(await second.startLanguage()).toBe(true);
    expect(second.default.t('hello')).toBe('Xin chào');
    const none = await fresh(null, ['vi', 'en']);
    expect(await none.startLanguage()).toBe(false);
  });
});
