// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Which chat this page shows, and whether the owner is in front of it (v0.0.3 Đợt 2, 2E table
// N4, as ma_nguon-mau's push presence). The server skips the "Eve đã trả lời xong" push while
// any page on any device shows that chat to the owner; the service worker asks the pages of
// its own device the same question before showing a push about a chat.
import { request } from '../api';

/** A page counts as watched when visible and focused or touched in the last two minutes. */
const TOUCH_MS = 2 * 60 * 1000;
/** Heartbeat while the owner is in front of the page (the server forgets a report after 75 s). */
const BEAT_MS = 30 * 1000;

let shown: string | null = null;
let touched = Date.now();
let lastSent = '';
let started = false;
const tab = `t${Math.random().toString(36).slice(2, 12)}${Date.now().toString(36)}`;

/** The chat on screen now (ChatPage), or null. */
export function setShownChat(id: string | null): void {
  if (shown === id) return;
  shown = id;
  void report();
}

export function shownChat(): string | null {
  return shown;
}

function active(): boolean {
  if (document.visibilityState !== 'visible') return false;
  return document.hasFocus() || Date.now() - touched < TOUCH_MS;
}

async function report(force = false): Promise<void> {
  if (!started) return;
  const on = active();
  const key = `${shown ?? ''}|${on ? 1 : 0}`;
  if (!force && key === lastSent) return;
  lastSent = key;
  try {
    await request<unknown>('POST', '/api/push/presence', { tab, conversation: shown ?? '', active: on }, { background: true });
  } catch {
    lastSent = ''; // try again on the next beat
  }
}

/** Start reporting (once per page). Returns a stop function for tests. */
export function startPresence(): () => void {
  if (started || typeof document === 'undefined') return () => undefined;
  started = true;
  const touch = () => {
    touched = Date.now();
  };
  const changed = () => void report();
  const beat = window.setInterval(() => {
    if (active()) void report(true);
  }, BEAT_MS);
  // The service worker asks which chat this page shows before a push about a chat.
  const onAsk = (event: MessageEvent<{ type?: string }>) => {
    if (event.data?.type !== 'eve-which-chat') return;
    event.ports[0]?.postMessage({ conversation: active() ? (shown ?? '') : '' });
  };
  document.addEventListener('visibilitychange', changed);
  window.addEventListener('focus', changed);
  window.addEventListener('blur', changed);
  window.addEventListener('pointerdown', touch, { passive: true });
  window.addEventListener('keydown', touch);
  navigator.serviceWorker?.addEventListener('message', onAsk);
  void report(true);
  return () => {
    started = false;
    window.clearInterval(beat);
    document.removeEventListener('visibilitychange', changed);
    window.removeEventListener('focus', changed);
    window.removeEventListener('blur', changed);
    window.removeEventListener('pointerdown', touch);
    window.removeEventListener('keydown', touch);
    navigator.serviceWorker?.removeEventListener('message', onAsk);
  };
}
