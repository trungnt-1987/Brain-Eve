// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

export const LANGUAGES = ['vi', 'en'] as const;
export type Language = (typeof LANGUAGES)[number];

const STORAGE_KEY = 'eve.lang';

declare global {
  interface Window {
    /** Set by the window of Eve for Windows before any script runs: the language of its setup. */
    __EVE_LANG__?: string;
  }
}

export function storedLanguage(): Language {
  let value: string | null | undefined = null;
  try {
    value = window.localStorage.getItem(STORAGE_KEY);
  } catch {
    // storage blocked (private mode); fall back to Vietnamese
  }
  value ??= window.__EVE_LANG__; // Eve for Windows: chosen in its setup
  return LANGUAGES.find((lang) => lang === value) ?? 'vi';
}

export function rememberLanguage(lang: Language): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    // ignore: the choice just will not survive a reload
  }
}

void i18n.use(initReactI18next).init({
  resources: {}, // the words of a language come with loadLanguage(), the ones of a screen with it
  lng: storedLanguage(),
  fallbackLng: 'vi',
  interpolation: { escapeValue: false }, // React already escapes output
  returnNull: false,
});

// Keep <html lang> in step with the UI language, also for a language restored from storage
// on load (WCAG 2.1 SC 3.1.1: screen readers pick the voice from it).
document.documentElement.lang = i18n.language;
i18n.on('languageChanged', (lng) => {
  document.documentElement.lang = lng;
});

/** The texts of the whole app, one file for each language: only the one in use is fetched. index.html
 * names both files (vite.config.ts), so the kept frame of an installed Eve opens offline in either. */
const FILES: Record<Language, () => Promise<{ default: object }>> = {
  vi: () => import('./vi.json'),
  en: () => import('./en.json'),
};
const ready = new Set<Language>();

export function addLanguage(lang: Language, words: object): void {
  i18n.addResourceBundle(lang, 'translation', words, true, false);
  ready.add(lang);
}

export async function loadLanguage(lang: Language): Promise<void> {
  if (!ready.has(lang)) addLanguage(lang, (await FILES[lang]()).default);
}

/** Sent when the words of the chosen language could not be fetched. */
export const LANGUAGE_NOT_LOADED = 'eve:language-not-loaded';

/** The language asked for last: a slower answer for another one changes nothing. */
let wanted: Language | null = null;

/** Show Eve in ``lang``, once its words are here. */
export async function switchLanguage(lang: Language): Promise<void> {
  wanted = lang;
  if (!ready.has(lang)) {
    try {
      await loadLanguage(lang);
    } catch {
      // The choice is remembered, the next start tries again; PwaBands says why nothing changed.
      if (wanted === lang) window.dispatchEvent(new Event(LANGUAGE_NOT_LOADED));
      return;
    }
    if (wanted !== lang) return;
  }
  if (i18n.language !== lang) await i18n.changeLanguage(lang);
}

/** The words of the start; the other language when they cannot be fetched. False: there are none. */
export async function startLanguage(): Promise<boolean> {
  const lang = storedLanguage();
  for (const next of [lang, ...LANGUAGES.filter((other) => other !== lang)]) {
    try {
      await loadLanguage(next);
      if (i18n.language !== next) await i18n.changeLanguage(next);
      return true;
    } catch {
      // the next one
    }
  }
  return false;
}

export default i18n;
