// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import type { ChatMessage, Conversation } from '../api';
import {
  groupChats,
  groupOf,
  latestContext,
  notePathFor,
  toolsUsed,
} from './groups';

const NOW = new Date(2026, 10, 26, 15, 0, 0);

function chat(id: string, updated: Date, pinned = false): Conversation {
  return {
    id,
    title: id,
    provider: 'anthropic',
    model: null,
    has_summary: false,
    pinned,
    created_at: updated.toISOString(),
    updated_at: updated.toISOString(),
  };
}

function msg(id: number, role: 'user' | 'assistant', meta?: ChatMessage['meta']): ChatMessage {
  return {
    id,
    role,
    content: `m${id}`,
    provider: null,
    model: null,
    input_tokens: 0,
    output_tokens: 0,
    tokens_estimated: false,
    status: 'complete',
    created_at: NOW.toISOString(),
    meta,
  };
}

const daysAgo = (n: number) => new Date(NOW.getTime() - n * 86_400_000);

describe('chat groups', () => {
  it('puts each chat in the right group by local day', () => {
    expect(groupOf(chat('a', new Date(2026, 10, 26, 0, 5)), NOW)).toBe('today');
    expect(groupOf(chat('b', new Date(2026, 10, 25, 23, 59)), NOW)).toBe('yesterday');
    expect(groupOf(chat('c', daysAgo(5)), NOW)).toBe('week');
    expect(groupOf(chat('d', daysAgo(20)), NOW)).toBe('month');
    expect(groupOf(chat('e', daysAgo(90)), NOW)).toBe('older');
    expect(groupOf(chat('f', daysAgo(90), true), NOW)).toBe('pinned');
  });

  it('orders groups pinned first, newest first inside, and leaves out empty groups', () => {
    const groups = groupChats(
      [chat('old', daysAgo(90)), chat('t1', daysAgo(0.1)), chat('pin', daysAgo(40), true), chat('t2', daysAgo(0.01))],
      NOW,
    );
    expect(groups.map((g) => g.id)).toEqual(['pinned', 'today', 'older']);
    expect(groups[1]?.items.map((c) => c.id)).toEqual(['t2', 't1']);
  });

  it('puts unread chats under the pinned ones, and only by time in the archived view', () => {
    const unread = { ...chat('new', daysAgo(3)), unread: true };
    const rows = [chat('pin', daysAgo(1), true), unread, chat('t', daysAgo(0.1))];
    expect(groupChats(rows, NOW).map((g) => [g.id, g.items.map((c) => c.id)])).toEqual([
      ['pinned', ['pin']],
      ['unread', ['new']],
      ['today', ['t']],
    ]);
    expect(groupChats(rows, NOW, true).map((g) => g.id)).toEqual(['today', 'yesterday', 'week']);
  });
});

describe('chat helpers', () => {
  it('counts tools used, most used first, with failures', () => {
    const rows = [
      msg(2, 'assistant', { tools: [{ name: 'b', status: 'ok' }, { name: 'a', status: 'error' }] }),
      msg(4, 'assistant', { tools: [{ name: 'a', status: 'ok' }] }),
    ];
    expect(toolsUsed(rows)).toEqual([
      { name: 'a', count: 2, failed: 1 },
      { name: 'b', count: 1, failed: 0 },
    ]);
  });

  it('takes the context of the newest answer only', () => {
    const note = { kind: 'memory' as const, path: 'x.md', title: 'X', learned: false };
    expect(latestContext([msg(2, 'assistant', { context: [note] }), msg(3, 'user')])).toEqual([note]);
    expect(latestContext([msg(2, 'assistant', { context: [note] }), msg(4, 'assistant')])).toEqual([]);
    expect(latestContext([])).toEqual([]);
  });

  it('builds a safe note path from a Vietnamese title', () => {
    const when = new Date(2026, 10, 26, 14, 8, 5);
    expect(notePathFor('Đặt lịch sao lưu Synology!', when)).toBe(
      'tro-chuyen/2026-11-26-140805-dat-lich-sao-luu-synology.md',
    );
    expect(notePathFor('../../etc/passwd', when)).toBe('tro-chuyen/2026-11-26-140805-etc-passwd.md');
    expect(notePathFor('???', when)).toBe('tro-chuyen/2026-11-26-140805.md');
    expect(notePathFor('a'.repeat(80), when)).toBe(`tro-chuyen/2026-11-26-140805-${'a'.repeat(48)}.md`);
  });
});
