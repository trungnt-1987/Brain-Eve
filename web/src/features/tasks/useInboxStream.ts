// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Live inbox updates over server-sent events (EVE-039). The server closes the stream every
// few minutes; we reconnect only while the tab is visible so a forgotten tab does not keep
// the session alive. Hidden tabs rely on Web Push instead.
import { useEffect, useRef, useState } from 'react';

import { brainPath } from '../../api';
import type { InboxItem } from './api';

export type StreamState = 'connecting' | 'live' | 'paused';

const RETRY_MS = 5000;

export function useInboxStream(onItem: (item: InboxItem) => void, onReady?: (unread: number) => void) {
  const [state, setState] = useState<StreamState>(() =>
    typeof EventSource === 'undefined' ? 'paused' : 'connecting',
  );
  const handlers = useRef({ onItem, onReady });

  useEffect(() => {
    handlers.current = { onItem, onReady };
  });

  useEffect(() => {
    if (typeof EventSource === 'undefined') return undefined;
    let source: EventSource | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let stopped = false;

    const connect = () => {
      if (stopped || source) return;
      if (document.visibilityState !== 'visible') {
        setState('paused');
        return;
      }
      setState('connecting');
      source = new EventSource(brainPath('/api/inbox/stream'), { withCredentials: true });
      source.addEventListener('ready', (event) => {
        setState('live');
        const data = JSON.parse((event as MessageEvent<string>).data) as { unread: number };
        handlers.current.onReady?.(data.unread);
      });
      source.addEventListener('item', (event) => {
        handlers.current.onItem(JSON.parse((event as MessageEvent<string>).data) as InboxItem);
      });
      const restart = () => {
        source?.close();
        source = null;
        setState('paused');
        if (!stopped) timer = setTimeout(connect, RETRY_MS);
      };
      source.addEventListener('bye', restart);
      source.onerror = restart;
    };

    const onVisibility = () => {
      if (document.visibilityState === 'visible') connect();
    };
    document.addEventListener('visibilitychange', onVisibility);
    connect();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
      source?.close();
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, []);

  return state;
}
