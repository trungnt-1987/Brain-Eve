// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Whether the signed-in account has two-factor sign-in on (optional since v0.0.3 Đợt 5, 5B).
// Confirmation boxes ask for the 6-digit code when it is on and for the password or PIN when
// it is off; the server checks whichever comes. Unknown counts as on, the stricter wording.
import { useSyncExternalStore } from 'react';

let on = true;
const listeners = new Set<() => void>();

export function setTwoFactorOn(value: boolean | undefined): void {
  const next = value ?? true;
  if (next === on) return;
  on = next;
  for (const listener of listeners) listener();
}

export function twoFactorOn(): boolean {
  return on;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useTwoFactorOn(): boolean {
  return useSyncExternalStore(subscribe, twoFactorOn, twoFactorOn);
}

// Eve for Windows before its first PIN (ADR 0029): the account has no PIN and no password, so
// there is nothing to ask for. The boxes leave their field out and send a word in its place; the
// server lets the step pass because Windows' own sign-in is the only lock.
let noSecret = false;
export const NO_SECRET = 'windows';

export function setNoSecret(value: boolean): void {
  if (value === noSecret) return;
  noSecret = value;
  for (const listener of listeners) listener();
}

export function useNoSecret(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => noSecret,
    () => noSecret,
  );
}
