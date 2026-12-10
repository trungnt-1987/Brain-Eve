// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../api';
import { routedFetch } from '../test-utils';
import { setShownChat, shownChat, startPresence } from './presence';

let api: ReturnType<typeof routedFetch>;

beforeEach(() => {
  api = routedFetch({ 'POST /api/push/presence': () => new Response(null, { status: 204 }) });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  vi.spyOn(document, 'hasFocus').mockReturnValue(true);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  setCsrfToken(null);
});

function reports(): Record<string, unknown>[] {
  return api.fn.mock.calls
    .filter(([url]) => String(url).endsWith('/api/push/presence'))
    .map(([, init]) => JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>);
}

describe('presence (2E N4)', () => {
  it('reports the chat on screen once per change, not for every call', async () => {
    const stop = startPresence();
    await vi.waitFor(() => expect(reports()).toHaveLength(1));
    expect(reports()[0]).toMatchObject({ conversation: '', active: true });
    expect(String(reports()[0]?.tab)).toMatch(/^[A-Za-z0-9_-]+$/);
    setShownChat('a'.repeat(32));
    setShownChat('a'.repeat(32));
    await vi.waitFor(() => expect(reports()).toHaveLength(2));
    expect(reports()[1]).toMatchObject({ conversation: 'a'.repeat(32), active: true });
    expect(shownChat()).toBe('a'.repeat(32));
    setShownChat(null);
    stop();
  });
});
