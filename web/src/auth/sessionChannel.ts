// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Tabs of the same browser share one session cookie, so they tell each other when the owner
// is active, locks, unlocks or signs out. Without BroadcastChannel each tab simply learns it
// from the server on its next request.

export type SessionMessage =
  | { type: 'active'; at: number }
  | { type: 'locked' }
  | { type: 'unlocked' }
  | { type: 'signed-out' };

const NAME = 'eve-session';

function open(): BroadcastChannel | null {
  try {
    return typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel(NAME);
  } catch {
    return null;
  }
}

let sender: BroadcastChannel | null | undefined;

export function postSession(message: SessionMessage): void {
  if (sender === undefined) sender = open();
  try {
    sender?.postMessage(message);
  } catch {
    // the channel was closed; other tabs catch up through the server
  }
}

export function listenSession(listener: (message: SessionMessage) => void): () => void {
  const channel = open();
  if (!channel) return () => undefined;
  channel.onmessage = (event: MessageEvent<unknown>) => {
    const data = event.data as Partial<SessionMessage> | null;
    if (!data || typeof data.type !== 'string') return;
    if (data.type === 'active') {
      if (typeof data.at === 'number' && Number.isFinite(data.at)) listener({ type: 'active', at: data.at });
    } else if (data.type === 'locked' || data.type === 'unlocked' || data.type === 'signed-out') {
      listener({ type: data.type });
    }
  };
  return () => channel.close();
}
