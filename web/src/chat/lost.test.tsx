// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import type { ChatMessage, Conversation } from '../api';
import * as api from '../api';
import { type Lost, useAsked } from './lost';

const SENT = Date.parse('2026-12-26T08:00:00Z');
const row = (id: number, role: string, content: string) =>
  ({ id, role, content, status: 'complete', created_at: '', meta: null }) as unknown as ChatMessage;

beforeEach(() => vi.useFakeTimers({ now: SENT }));
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

async function lostWith(createdAt: string, chats: Set<string> | null): Promise<Lost['state'] | undefined> {
  vi.spyOn(api, 'listMessages').mockResolvedValue([row(1, 'user', 'Viết thư'), row(2, 'assistant', 'Thư đây')]);
  const { result } = renderHook(() => useAsked());
  let state: Lost['state'] | undefined;
  result.current.sent({ text: 'Viết thư', conversationId: null, before: new Map(), chats, sentAt: SENT });
  result.current.drop();
  result.current.follow(() => ({
    listChats: () => Promise.resolve([{ id: 'c1', created_at: createdAt } as Conversation]),
    onRows: () => undefined,
    onFree: (lost) => {
      state = lost.state;
    },
  }));
  await act(async () => void (await vi.advanceTimersByTimeAsync(5000)));
  return state;
}

it('does not take an older chat with the same words for the one just asked (R3S-03)', async () => {
  expect(await lostWith('2026-12-25T08:00:00Z', null)).toBe('missing');
  expect(await lostWith('2026-12-26T08:00:01Z', null)).toBe('answered');
  // With the chats known, their ids decide: the clocks of the two machines do not matter.
  expect(await lostWith('2026-12-26T07:00:00Z', new Set())).toBe('answered');
  expect(await lostWith('2026-12-26T07:00:00Z', new Set(['c1']))).toBe('missing');
});
