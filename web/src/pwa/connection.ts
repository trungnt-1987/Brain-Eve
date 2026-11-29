// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Whether the Eve server answers (round 12 P2). Every API call reports what happened: a
// network failure, or nginx or Cloudflare saying the server behind them is down (an HTML 5xx
// page; Eve's own errors are JSON), marks Eve as out of reach; any other answer marks it back. While out of reach, /api/health is asked again
// after 3, 5, 10 and then every 30 seconds, and at once when the device comes back online or
// the tab is shown again. The "Mất kết nối" band reads this state.
import { useSyncExternalStore } from 'react';

const DELAYS_MS = [3_000, 5_000, 10_000, 30_000];

let reachable = true;
let attempt = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
let watching = false;
const listeners = new Set<() => void>();

function set(next: boolean): void {
  if (next === reachable) return;
  reachable = next;
  if (next) {
    clearTimeout(timer);
    timer = undefined;
    attempt = 0;
  } else {
    schedule();
  }
  listeners.forEach((listener) => listener());
}

function schedule(): void {
  clearTimeout(timer);
  const delay = DELAYS_MS[Math.min(attempt, DELAYS_MS.length - 1)];
  attempt += 1;
  timer = setTimeout(() => {
    timer = undefined;
    void checkNow();
  }, delay);
}

/** Answers that mean nginx or Cloudflare is up but the Eve server behind it is not: 502, 503,
 * 504, Cloudflare's 520-530. Eve's own errors (a 500, an provider that is not ready) are JSON. */
export function isGatewayDown(response: Response): boolean {
  return response.status >= 500 && !(response.headers.get('content-type') ?? '').includes('json');
}

/** Called by the API client after each request. */
export function reportResponse(response: Response): void {
  set(!isGatewayDown(response));
}

/** Called by the API client when fetch itself failed (no network, server unreachable). An
 * aborted request says nothing about the server. */
export function reportFailure(error: unknown): void {
  if (error instanceof DOMException && error.name === 'AbortError') return;
  set(false);
}

/** Ask the server now; true when it answered. */
export async function checkNow(): Promise<boolean> {
  try {
    const response = await fetch('/api/health', { cache: 'no-store', credentials: 'same-origin' });
    set(!isGatewayDown(response));
  } catch {
    set(false);
  }
  // Still out of reach: ask again later, also when this check found it out of reach before.
  if (!reachable) schedule();
  return reachable;
}

export function isReachable(): boolean {
  return reachable;
}

function watch(): void {
  if (watching || typeof window === 'undefined') return;
  watching = true;
  window.addEventListener('offline', () => set(false));
  window.addEventListener('online', () => void checkNow());
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && !reachable) void checkNow();
  });
  if (navigator.onLine === false) set(false);
}

function subscribe(listener: () => void): () => void {
  watch();
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** True while the server answers. */
export function useReachable(): boolean {
  return useSyncExternalStore(subscribe, isReachable, () => true);
}

/** Tests only: back to the first state. */
export function resetConnection(): void {
  clearTimeout(timer);
  timer = undefined;
  attempt = 0;
  reachable = true;
  listeners.forEach((listener) => listener());
}
