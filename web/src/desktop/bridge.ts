// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Eve for Windows (ADR 0029): this page runs in Eve's own window, not in a browser.
// The page may say a few words to the window (minimize, close ...) by opening an
// ``eve-window:`` address; it has no other way in. The window tells the page what happened
// with an ``eve-desktop`` event, and only after the page said it is ready.
import { request, type SessionInfo } from '../api';
import type { Release } from '../features/update/api';

declare global {
  interface Window {
    /** Set by the window before any script of the page runs. */
    __EVE_DESKTOP__?: boolean;
  }
}

export const inDesktop = (): boolean => window.__EVE_DESKTOP__ === true;

/** What the person's own press sends; "stay" takes a first press of the X back. */
type PressWord = 'minimize' | 'maximize' | 'close' | 'stay' | 'tray' | 'quit';
/** What the page says by itself: a browser may stop a window.open nobody pressed for. */
type OwnWord = 'ready' | 'signin' | 'locked' | 'taskbar' | 'language-vi' | 'language-en';

const GAP_MS = 250;
let line: Promise<unknown> = Promise.resolve();

/** A word leaves the page where it is, but the page would first ask whether to leave it (a meeting
 * is being recorded, a note is not saved). This listener comes before those. */
let speaking = false;
window.addEventListener('beforeunload', (event) => speaking && event.stopImmediatePropagation(), { capture: true });

export function press(word: PressWord): void {
  if (inDesktop()) window.open(`eve-window:${word}`);
}

/** One after the other: a second address asked for at once would replace the first. */
export function say(word: OwnWord): void {
  if (!inDesktop()) return;
  line = line.then(() => {
    speaking = true;
    window.location.assign(`eve-window:${word}`); // refused by the window: the page stays
    return new Promise((next) => window.setTimeout(next, GAP_MS)).finally(() => {
      speaking = false;
    });
  });
}

export interface DesktopNews {
  /** locked: from the tray or with Windows; close: ask what the X means; pin: locking needs a
   * PIN first; settings, open: show that screen. */
  kind: 'locked' | 'close' | 'pin' | 'settings' | 'open';
  url?: string;
}

export function onDesktop(listener: (news: DesktopNews) => void): () => void {
  const hear = (event: Event) => listener((event as CustomEvent<DesktopNews>).detail);
  window.addEventListener('eve-desktop', hear);
  return () => window.removeEventListener('eve-desktop', hear);
}

/** The page's own screens ask the same way the window does. */
export function tellPage(news: DesktopNews): void {
  window.dispatchEvent(new CustomEvent('eve-desktop', { detail: news }));
}

// -- a screen the window asked for, kept until Eve's screens are there ------------------------

let wanted: string | null = null;
let go: ((url: string) => void) | null = null;

export function openScreen(url: string): void {
  if (go) go(url);
  else wanted = url;
}

/** The signed-in frame says how to get to a screen; one asked for before opens now. */
export function handleScreens(open: (url: string) => void): () => void {
  go = open;
  if (wanted !== null) {
    const url = wanted;
    wanted = null;
    open(url);
  }
  return () => {
    go = null;
  };
}

// -- /api/desktop -----------------------------------------------------------------------------

export type Level = 'save' | 'balanced' | 'strong';

export interface DesktopState {
  version: string;
  /** What the X does; null: asked at the first press. */
  close: 'tray' | 'quit' | null;
  lock_with_windows: boolean;
  level: Level;
  limit_mb: number;
  memory_mb: number;
  cpu_percent: number;
  /** blocked: switched off in Windows itself, only there it comes back on. */
  autostart: 'on' | 'off' | 'blocked' | 'unknown';
  home: string;
  size_mb: number;
  pin_set: boolean;
}

export type DesktopChange = Partial<Pick<DesktopState, 'close' | 'lock_with_windows' | 'level'>> & { autostart?: boolean };

export const getDesktop = (background = false) => request<DesktopState>('GET', '/api/desktop', undefined, { background });
export const changeDesktop = (change: DesktopChange) => request<DesktopState>('PATCH', '/api/desktop', change);
export const showInWindows = (what: 'data' | 'log') => request<undefined>('POST', `/api/desktop/show/${what}`);
export const protect = (pin: string, password: string) => request<undefined>('POST', '/api/desktop/protect', { pin, password });
export const finishFirstRun = () => request<undefined>('POST', '/api/desktop/first-run/done');
export const findOllama = () => request<{ url: string | null; models: string[] }>('GET', '/api/desktop/ollama');

/** A newer Eve for this computer. Eve checks twice a day; the user decides whether and when. */
export interface WindowsUpdate {
  /** Null: this version is the newest, as far as Eve knows. */
  version: string | null;
  size_mb: number;
  done_mb: number;
  /** Downloaded: it goes on when the meeting being recorded is over. */
  waiting: boolean;
  when: 'now' | 'tonight' | null;
  phase: 'idle' | 'downloading' | 'installing' | 'failed';
  problem: 'disk' | 'network' | 'damaged' | 'setup' | 'in_use' | 'terms' | null;
  checked_at: string | null;
  check_ok: boolean | null;
  /** What the versions after this one bring, newest first. */
  newer: Release[];
}
export const getWindowsUpdate = () => request<WindowsUpdate>('GET', '/api/desktop/update', undefined, { background: true });
export const checkWindowsUpdate = () => request<WindowsUpdate>('POST', '/api/desktop/update/check');
export const chooseWindowsUpdate = (when: WindowsUpdate['when']) => request<WindowsUpdate>('POST', '/api/desktop/update', { when });

/** Claude Code comes from its maker, fetched by Eve in the background. */
export interface ClaudeCode {
  /** absent: nobody asked for it. waiting: it comes in a moment. */
  phase: 'absent' | 'waiting' | 'downloading' | 'unpacking' | 'ready' | 'failed';
  problem: 'disk' | 'network' | 'damaged' | 'blocked' | null;
  size_mb: number;
  done_mb: number;
}
export const getClaudeCode = () => request<ClaudeCode>('GET', '/api/desktop/claude-code', undefined, { background: true });
export const fetchClaudeCode = () => request<ClaudeCode>('POST', '/api/desktop/claude-code');

export interface ClaudeRun {
  state: 'idle' | 'waiting' | 'ended' | 'done';
  account: string | null;
  run: string;
}
export const startClaude = () => request<ClaudeRun>('POST', '/api/desktop/claude/start');
export const claudeState = (run: string) =>
  request<ClaudeRun>('GET', `/api/desktop/claude/${encodeURIComponent(run)}`, undefined, { background: true });
export const stopClaude = (run: string) => request<undefined>('POST', `/api/desktop/claude/${encodeURIComponent(run)}/stop`);

/** Nothing opens Eve but Windows itself yet: no PIN, no password. */
export const isOpenAccount = (session: SessionInfo): boolean => session.no_secret === true;
