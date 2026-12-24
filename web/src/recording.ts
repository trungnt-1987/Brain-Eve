// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Whether this tab holds the microphone for a meeting (v0.1.30), for the sign-in page: it stands outside
// the app and must not load the meetings to say so. features/meetings/live.ts keeps it up to date.
import { useSyncExternalStore } from 'react';

export interface Recording {
  ms: number;
  /** Let go of the microphone. What was recorded stays in this browser. */
  stop: () => void;
}

let recording: Recording | null = null;
const listeners = new Set<() => void>();

export function setRecording(next: Recording | null): void {
  if (next === recording) return;
  recording = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export const useRecording = (): Recording | null => useSyncExternalStore(subscribe, () => recording);
