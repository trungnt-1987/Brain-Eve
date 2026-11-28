// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Cài Eve lên máy" (round 12 P1). Chrome and Edge offer installing through the
// beforeinstallprompt event, kept here for the button. Safari on iPhone and iPad has no such
// event: there the owner adds Eve with Share > Add to Home Screen, which the hint explains.
// Installing needs HTTPS (or localhost), so on the test VM over plain http nothing shows.
import { useSyncExternalStore } from 'react';

interface InstallPromptEvent extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>;
}

export type InstallState = 'installed' | 'ready' | 'ios' | 'none';

let offer: InstallPromptEvent | null = null;
let installedNow = false;
let watching = false;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((listener) => listener());

/** Opened from the home screen icon, full screen. */
export function runsInstalled(): boolean {
  if (installedNow) return true;
  const standalone = typeof window.matchMedia === 'function' && window.matchMedia('(display-mode: standalone)').matches;
  return standalone || (navigator as Navigator & { standalone?: boolean }).standalone === true;
}

/** iPhone, iPad (iPadOS says it is a Mac with a touch screen) or iPod. */
export function onAppleMobile(): boolean {
  const ua = navigator.userAgent;
  return /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
}

function state(): InstallState {
  if (runsInstalled()) return 'installed';
  if (offer) return 'ready';
  if (onAppleMobile() && window.isSecureContext) return 'ios';
  return 'none';
}

/** Start listening before the first render: the browser may offer installing early. */
export function watchInstall(): void {
  if (watching || typeof window === 'undefined') return;
  watching = true;
  window.addEventListener('beforeinstallprompt', (event) => {
    offer = event as InstallPromptEvent;
    emit();
  });
  window.addEventListener('appinstalled', () => {
    offer = null;
    installedNow = true;
    emit();
  });
}

function subscribe(listener: () => void): () => void {
  watchInstall();
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useInstallState(): InstallState {
  return useSyncExternalStore(subscribe, state, () => 'none');
}

/** Show the browser's install dialog. True when the owner installed Eve. */
export async function installNow(): Promise<boolean> {
  const event = offer;
  if (!event) return false;
  offer = null; // the browser lets each offer be used once
  emit();
  await event.prompt();
  const { outcome } = await event.userChoice;
  return outcome === 'accepted';
}

/** Tests only. */
export function resetInstall(): void {
  offer = null;
  installedNow = false;
  emit();
}
