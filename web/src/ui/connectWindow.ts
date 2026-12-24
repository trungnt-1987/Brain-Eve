// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Signing in to another service (Meta, Threads, Google, a messaging platform) without leaving
// Eve (v0.1.14). The sign-in opens in its own small window; when the service sends the browser
// back to Eve, that window hands the result to the Eve window that is waiting and closes itself.
// Before this the Eve window itself was sent away, so in the installed app a failed sign-in and
// "back to the home page" left Eve showing facebook.com.
//
// Windows talk over a BroadcastChannel, never through ``window.opener``: the service may cut it
// (Cross-Origin-Opener-Policy). A window that opens on Eve with a sign-in result asks whether an
// Eve window is waiting; no answer means it is the only one and carries on as a normal page.

import { inDesktop } from '../desktop/bridge';

const CHANNEL = 'eve-connect';
const WINDOW = 'eve-connect';
/** The query markers the services' return pages use (see the cards that read them). */
const RETURN_KEYS = ['meta', 'threads', 'google', 'oauth'];
const ANSWER_MS = 400;
const WAIT_MAX_MS = 20 * 60 * 1000;

interface Handover {
  type: 'result';
  path: string;
}

function channel(): BroadcastChannel | null {
  try {
    return typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel(CHANNEL);
  } catch {
    return null;
  }
}

/**
 * Opens ``url`` in a separate window and waits for its result. ``onGone`` runs when the window
 * is closed without a result (so the button that started it can be pressed again). If the browser
 * blocks the window, the sign-in goes on in this one, as it used to. In Eve for Windows the page
 * opens in the person's own browser; Eve's window hears of the result from the server.
 */
export function openConnectWindow(url: string, onGone?: () => void): void {
  if (inDesktop()) {
    window.open(url, '_blank', 'noopener');
    window.setTimeout(() => onGone?.(), 1000); // nothing to watch: the button can be pressed again
    return;
  }
  const popup = window.open(url, WINDOW, 'popup=yes,width=640,height=780');
  const bus = channel();
  if (!popup || !bus) {
    window.location.assign(url);
    return;
  }
  let done = false;
  const stop = () => {
    if (done) return;
    done = true;
    window.clearInterval(watch);
    window.clearTimeout(limit);
    bus.close();
  };
  bus.onmessage = (event: MessageEvent<{ type?: string; path?: string }>) => {
    const data = event.data;
    if (!data || done) return;
    if (data.type === 'ping') {
      bus.postMessage({ type: 'pong' });
    } else if (data.type === 'result' && typeof data.path === 'string' && /^\/(?![/\\])/.test(data.path)) {
      stop();
      // The page reads the result from its address, as it did when the window was sent away.
      window.location.assign(data.path);
    }
  };
  const watch = window.setInterval(() => {
    if (popup.closed) {
      stop();
      onGone?.();
    }
  }, 1000);
  const limit = window.setTimeout(() => {
    stop();
    onGone?.();
  }, WAIT_MAX_MS);
}

/** Whether this address is the return page of a sign-in (carries one of the markers). */
export function isConnectReturn(search: string): boolean {
  const params = new URLSearchParams(search);
  return RETURN_KEYS.some((key) => params.has(key));
}

/**
 * Called before Eve draws anything. When this window is the sign-in window being sent back to Eve,
 * the result goes to the Eve window that is waiting and this window closes: true (draw nothing).
 */
export async function handOverConnectReturn(): Promise<boolean> {
  if (!isConnectReturn(window.location.search)) return false;
  const bus = channel();
  if (!bus) return false;
  const answered = await new Promise<boolean>((resolve) => {
    const timer = window.setTimeout(() => resolve(false), ANSWER_MS);
    bus.onmessage = (event: MessageEvent<{ type?: string }>) => {
      if (event.data?.type === 'pong') {
        window.clearTimeout(timer);
        resolve(true);
      }
    };
    bus.postMessage({ type: 'ping' });
  });
  if (answered) {
    const message: Handover = { type: 'result', path: window.location.pathname + window.location.search };
    bus.postMessage(message);
  }
  bus.close();
  if (answered) window.close();
  return answered;
}
