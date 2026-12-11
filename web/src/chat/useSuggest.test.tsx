// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../api';
import { jsonResponse, routedFetch } from '../test-utils';
import { useSuggest, useSuggestSwitch } from './useSuggest';

let api: ReturnType<typeof routedFetch>;

beforeEach(() => {
  api = routedFetch({});
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

describe('useSuggest', () => {
  it('asks once for a finished answer and gives the guess', async () => {
    api.queue('POST /api/chat/suggest', jsonResponse(200, { text: 'Giải thích thêm', source: 'light' }));
    const { result } = renderHook(() =>
      useSuggest({ conversationId: 'c1', lastAnswerId: 7, quiet: true, enabled: true }),
    );
    await waitFor(() => expect(result.current[0]).toBe('Giải thích thêm'));
    const call = api.fn.mock.calls.find(([url]) => String(url).includes('/api/chat/suggest'));
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ conversation_id: 'c1', last_message_id: 7 });
  });

  it('asks nothing when switched off, busy or without an answer', () => {
    renderHook(() => useSuggest({ conversationId: 'c1', lastAnswerId: 7, quiet: true, enabled: false }));
    renderHook(() => useSuggest({ conversationId: 'c1', lastAnswerId: 7, quiet: false, enabled: true }));
    renderHook(() => useSuggest({ conversationId: 'c1', lastAnswerId: null, quiet: true, enabled: true }));
    expect(api.fn).not.toHaveBeenCalled();
  });

  it('keeps the switch in this browser, on by default', () => {
    const { result } = renderHook(() => useSuggestSwitch());
    expect(result.current[0]).toBe(true);
    result.current[1](false);
    expect(localStorage.getItem('eve.chat.suggest')).toBe('off');
  });
});
