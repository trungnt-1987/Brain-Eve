// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

import en from './en.json';
import vi from './vi.json';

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
  resources: { vi: { translation: vi }, en: { translation: en } },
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

export default i18n;
