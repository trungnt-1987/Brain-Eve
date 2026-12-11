// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Gợi ý câu tiếp theo" (v0.4.0): after Eve's reply the empty chat box shows a guess of the next
// message in grey; Tab fills it in. Nothing is ever sent for the owner. The switch lives in
// this browser (the "+" menu), the guess comes from the server, which uses only the light Model.
import { useCallback, useEffect, useState, useSyncExternalStore } from 'react';

import { request } from '../api';

const KEY = 'eve.chat.suggest';
const CHANGED = 'eve-suggest-changed';

function read(): boolean {
  try {
    return localStorage.getItem(KEY) !== 'off';
  } catch {
    return true;
  }
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener(CHANGED, onChange);
  window.addEventListener('storage', onChange);
  return () => {
    window.removeEventListener(CHANGED, onChange);
    window.removeEventListener('storage', onChange);
  };
}

/** On unless the owner switched it off in this browser. */
export function useSuggestSwitch(): [boolean, (on: boolean) => void] {
  const on = useSyncExternalStore(subscribe, read, () => true);
  const set = useCallback((next: boolean) => {
    try {
      localStorage.setItem(KEY, next ? 'on' : 'off');
    } catch {
      // A browser that keeps nothing: the switch lasts until the page closes.
    }
    window.dispatchEvent(new Event(CHANGED));
  }, []);
  return [on, set];
}

interface Args {
  conversationId: string | null;
  /** Id of the last stored message, when it is Eve's finished answer; else null. */
  lastAnswerId: number | null;
  /** An answer is being written, or the owner is typing. */
  quiet: boolean;
  enabled: boolean;
}

/** The guess for this answer, or "". It drops the moment the chat moves on. */
export function useSuggest({ conversationId, lastAnswerId, quiet, enabled }: Args): [string, () => void] {
  const [shown, setShown] = useState<{ key: string; text: string } | null>(null);
  const key = conversationId && lastAnswerId ? `${conversationId}:${lastAnswerId}` : '';
  useEffect(() => {
    if (!enabled || !quiet || !key || !conversationId || !lastAnswerId) return undefined;
    let alive = true;
    request<{ text: string }>(
      'POST',
      '/api/chat/suggest',
      { conversation_id: conversationId, last_message_id: lastAnswerId },
      { background: true },
    ).then(
      (answer) => {
        if (alive) setShown({ key, text: answer.text });
      },
      () => undefined, // a guess is a bonus: a failure shows nothing
    );
    return () => {
      alive = false;
    };
  }, [enabled, quiet, key, conversationId, lastAnswerId]);
  const text = enabled && shown?.key === key ? shown.text : '';
  return [text, () => setShown(null)];
}
