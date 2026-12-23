// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Shared test doubles: URL-routed fetch and a scriptable WebSocket.
import { vi } from 'vitest';

import type { SessionInfo } from './api';
import type { BrainInfo, BrainList } from './brains/api';
import { setConfirmHandler, type ConfirmHandler } from './ui/confirm';

export function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

type Handler = (init?: RequestInit) => Response;

/** The route of a request: a key with a query (``GET /path?a=1``) wins when the request has
 * those query values; otherwise the method and path. */
function routeOf(method: string, url: string, known: Iterable<string>): string {
  const [path = '', query = ''] = url.split('?');
  const params = new URLSearchParams(query);
  for (const key of known) {
    const [m, target = ''] = key.split(' ');
    const [kPath, kQuery] = target.split('?');
    if (m !== method || kQuery === undefined || kPath !== path) continue;
    if ([...new URLSearchParams(kQuery)].every(([k, v]) => params.get(k) === v)) return key;
  }
  return `${method} ${path}`;
}

/** The one Brain the tests run in. */
export const BRAIN: BrainInfo = {
  id: 'main0001',
  label: 'Brain chính',
  position: 0,
  is_default: true,
  paused: false,
  created_at: '2026-11-18T00:00:00Z',
};

export const BRAINS: BrainList = { brains: [BRAIN], max_brains: 10 };

/** ``GET /api/auth/display`` with nothing chosen yet. */
export const DISPLAY_DEFAULTS = {
  version: 1,
  language: null,
  date_format: null,
  hour12: null,
  timezone: null,
  palette: null,
  graph: null,
  server_timezone: 'Asia/Ho_Chi_Minh',
};

/** The browser in use, as GET /api/auth/sessions lists it. */
export const THIS_DEVICE = {
  ref: 'a1b2c3d4e5f6a1b2c3d4e5f6',
  current: true,
  device: { browser: 'Chrome', os: 'Windows', kind: 'desktop' },
  ip: '192.168.116.1',
  created_at: '2026-11-28T01:00:00Z',
  authenticated_at: '2026-11-28T01:00:00Z',
  last_seen_at: '2026-11-28T08:00:00Z',
  expires_at: '2026-12-12T01:00:00Z',
  locked: false,
  needs_code: false,
};

/** ``/api/b/<id>/x`` and ``/ws/b/<id>/x`` as ``/api/x`` and ``/ws/x``, so routes stay short. */
export function withoutBrainPrefix(url: string): string {
  return url.replace(/^\/(api|ws)\/b\/[a-z0-9]{8}(?=\/|\?|$)/, '/$1');
}

/** fetch mock answering by "METHOD path" (or "METHOD path?query", see routeOf); queued answers
 * first, then the defaults. */
export function routedFetch(defaults: Record<string, Handler> = {}) {
  const queues = new Map<string, (Response | Promise<Response>)[]>();
  // The display choices this fake server keeps; a PATCH changes only the fields it names.
  let displaySaved: object = DISPLAY_DEFAULTS;
  const fn = vi.fn<typeof fetch>((input, init) => {
    const url = withoutBrainPrefix(String(input));
    const method = init?.method ?? 'GET';
    const keys = [routeOf(method, url, [...queues.keys(), ...Object.keys(defaults)]), `${method} ${url.split('?')[0]}`];
    for (const key of keys) {
      const queued = queues.get(key);
      if (queued && queued.length > 0) return Promise.resolve(queued.shift() as Response);
      const handler = defaults[key];
      if (handler) return Promise.resolve(handler(init));
    }
    if (keys[1] === 'GET /api/brains') return Promise.resolve(jsonResponse(200, BRAINS));
    // Display choices (M9.2): nothing saved yet, and a save is taken as sent.
    if (keys[1] === 'GET /api/auth/display') return Promise.resolve(jsonResponse(200, displaySaved));
    if (keys[1] === 'PATCH /api/auth/display') {
      const sent = JSON.parse(String(init?.body ?? '{}')) as object;
      displaySaved = { ...displaySaved, ...sent };
      return Promise.resolve(jsonResponse(200, displaySaved));
    }
    // Cài đặt > Tài khoản và bảo mật (M9 PR9): only this device, and an empty log.
    if (keys[1] === 'GET /api/auth/sessions') return Promise.resolve(jsonResponse(200, { limit: 5, sessions: [THIS_DEVICE] }));
    if (keys[1] === 'GET /api/auth/security-log') return Promise.resolve(jsonResponse(200, { entries: [], next_before: null }));
    const key = keys[1];
    return Promise.resolve(jsonResponse(404, { error: { code: 'not_found', message: key } }));
  });
  return {
    fn,
    /** ``response`` may be a promise: an answer that comes later. */
    queue(key: string, response: Response | Promise<Response>) {
      const list = queues.get(key) ?? [];
      list.push(response);
      queues.set(key, list);
    },
  };
}

export const CHAT_DEFAULTS: Record<string, Handler> = {
  'GET /api/chat/conversations?archived=true': () => jsonResponse(200, []),
  'GET /api/models': () =>
    jsonResponse(200, {
      default: 'anthropic',
      tools_enabled: true,
      providers: [
        {
          id: 'anthropic',
          label: 'Anthropic API',
          default_model: 'claude-opus-5-5',
          context_window: 1000000,
          supports_tools: true,
          offline: false,
          configured: true,
          note: null,
          models: ['claude-haiku-5-5', 'claude-sonnet-5-5', 'claude-opus-5-5'],
          effort: true,
        },
        {
          id: 'ollama',
          label: 'Ollama (offline)',
          default_model: 'qwen3:4b',
          context_window: 8192,
          supports_tools: true,
          offline: true,
          configured: false,
          note: 'set EVE_OLLAMA_BASE_URL',
        },
      ],
    }),
  'GET /api/chat/conversations': () => jsonResponse(200, []),
  'GET /api/projects': () => jsonResponse(200, []),
};

export class FakeWebSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;
  static instances: FakeWebSocket[] = [];

  readonly url: string;
  readyState = FakeWebSocket.CONNECTING;
  sent: unknown[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(JSON.parse(data));
  }

  close() {
    this.readyState = FakeWebSocket.CLOSED;
  }

  /** Test side: open the socket. */
  open() {
    this.readyState = FakeWebSocket.OPEN;
    this.onopen?.();
  }

  /** Test side: deliver a server event. */
  emit(event: unknown) {
    this.onmessage?.({ data: JSON.stringify(event) });
  }

  /** Test side: drop the connection. */
  drop(code: number) {
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.({ code });
  }

  static last(): FakeWebSocket {
    const ws = FakeWebSocket.instances.at(-1);
    if (!ws) throw new Error('no socket');
    return ws;
  }
}

/** A signed-in, unlocked owner session as /api/auth/session returns it. */
export const SESSION: SessionInfo = {
  username: 'trung',
  role: 'owner',
  csrf_token: 'tok',
  locked: false,
  pin_set: false,
  pin_unlock: false,
  lock_minutes: 15,
  quick_unlock_days: 7,
};

/** Answer the app's "are you sure?" questions (ui/confirm) without drawing the dialog: one answer
 * is given every time, several are given in turn (the last one then stays). The returned mock
 * records the questions asked; test-setup puts the real host back after each test. */
export function answerConfirm(...answers: boolean[]) {
  const queue = [...answers];
  const ask = vi.fn<ConfirmHandler>(async () => {
    const next = queue.length > 1 ? queue.shift() : queue[0];
    return next ?? false;
  });
  setConfirmHandler(ask);
  return ask;
}
