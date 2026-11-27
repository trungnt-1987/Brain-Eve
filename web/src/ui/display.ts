// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Display choices kept on the server for every device (M9.2): language, date format, clock,
// time zone and colour palette. Light/dark and font size stay in the browser (./theme.ts).
//
// A change shows at once; if the server refuses it, the old choice comes back and the caller
// gets the error to show (M9.2 D1). The palette is also cached in this browser so the next
// visit paints in it straight away; the sign-in screen always uses Eve blue (no account yet).
import { useSyncExternalStore } from 'react';

import { type DisplayPrefs, type DisplayResponse, getDisplay, type Palette, saveDisplay } from '../api';
import i18n, { LANGUAGES, type Language, rememberLanguage } from '../i18n';

export const PALETTES: readonly Palette[] = ['eve', 'forest', 'amber', 'violet'];
const PALETTE_KEY = 'eve.palette';

export interface DisplayState {
  prefs: DisplayPrefs;
  /** EVE_TIMEZONE, used while no time zone is chosen; null until the server answered. */
  serverTimezone: string | null;
  loaded: boolean;
}

const EMPTY: DisplayPrefs = {
  version: 1,
  language: null,
  date_format: null,
  hour12: null,
  timezone: null,
  palette: null,
};

let state: DisplayState = { prefs: EMPTY, serverTimezone: null, loaded: false };
const listeners = new Set<() => void>();

function emit(next: DisplayState): void {
  state = next;
  listeners.forEach((notify) => notify());
}

export function displayState(): DisplayState {
  return state;
}

export function useDisplay(): DisplayState {
  return useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    () => state,
    () => state,
  );
}

function isPalette(value: string | null): value is Palette {
  return value !== null && (PALETTES as readonly string[]).includes(value);
}

export function cachedPalette(): Palette {
  try {
    const value = window.localStorage.getItem(PALETTE_KEY);
    return isPalette(value) ? value : 'eve';
  } catch {
    return 'eve';
  }
}

/** Sets <html data-palette>; Eve blue is the bare token set, so it removes the attribute. */
export function applyPalette(palette: Palette | null): void {
  const root = document.documentElement;
  if (!palette || palette === 'eve') delete root.dataset.palette;
  else root.dataset.palette = palette;
}

function cachePalette(palette: Palette): void {
  try {
    window.localStorage.setItem(PALETTE_KEY, palette);
  } catch {
    // ignore: the next visit starts in Eve blue until the server answers
  }
}

function applyAll(prefs: DisplayPrefs): void {
  const palette = prefs.palette ?? 'eve';
  applyPalette(palette);
  cachePalette(palette);
  const lang = prefs.language;
  if (lang && (LANGUAGES as readonly string[]).includes(lang) && i18n.language !== lang) {
    rememberLanguage(lang as Language);
    void i18n.changeLanguage(lang);
  }
}

function fromResponse(response: DisplayResponse): DisplayState {
  const { server_timezone: serverTimezone, ...prefs } = response;
  return { prefs: { ...EMPTY, ...prefs, version: 1 }, serverTimezone, loaded: true };
}

/** Fetch the saved choices and apply them. Failure keeps the browser's own choices. */
export async function loadDisplay(): Promise<void> {
  try {
    const next = fromResponse(await getDisplay());
    applyAll(next.prefs);
    emit(next);
  } catch {
    emit({ ...state, loaded: true });
  }
}

/** Change some choices: shown at once, put back if the server refuses (the error is rethrown). */
export async function changeDisplay(patch: Partial<Omit<DisplayPrefs, 'version'>>): Promise<void> {
  const before = state;
  const languageBefore = i18n.language as Language;
  const prefs: DisplayPrefs = { ...state.prefs, ...patch, version: 1 };
  applyAll(prefs);
  emit({ ...state, prefs });
  try {
    const saved = fromResponse(await saveDisplay(prefs));
    emit(saved);
  } catch (err) {
    applyAll(before.prefs);
    if (i18n.language !== languageBefore) {
      rememberLanguage(languageBefore);
      void i18n.changeLanguage(languageBefore);
    }
    emit(before);
    throw err;
  }
}

/** Forget the account's choices (sign-out): the sign-in screen is Eve blue. */
export function resetDisplay(): void {
  applyPalette(null);
  emit({ prefs: EMPTY, serverTimezone: null, loaded: false });
}
