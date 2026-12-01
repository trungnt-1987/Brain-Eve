// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { ChatMessage } from '../api';
import { jsonResponse } from '../test-utils';
import { allMessages, chatMarkdown, exportFileName } from './export';

function msg(id: number, role: 'user' | 'assistant', content: string): ChatMessage {
  return {
    id,
    role,
    content,
    provider: null,
    model: null,
    input_tokens: 0,
    output_tokens: 0,
    tokens_estimated: false,
    status: 'complete',
    created_at: '2026-11-26T08:00:00Z',
  };
}

const LABELS = { untitled: '(chưa đặt tên)', you: 'Anh', exported: (w: string) => `Xuất lúc ${w}` };

afterEach(() => vi.unstubAllGlobals());

describe('chat export', () => {
  it('writes the chat as Markdown under each author and skips empty messages', () => {
    const text = chatMarkdown(
      { title: 'Kế hoạch\nbackup', provider: 'anthropic', model: 'claude-opus-5-5' },
      [msg(1, 'user', 'Lịch backup?'), msg(2, 'assistant', ''), msg(3, 'assistant', '**2 giờ** sáng.')],
      LABELS,
      'vi-VN',
      new Date('2026-11-26T09:00:00Z'),
    );
    const lines = text.split('\n');
    expect(lines[0]).toBe('# Kế hoạch backup');
    expect(lines[2]).toMatch(/^> Xuất lúc .+ · anthropic \/ claude-opus-5-5$/);
    expect(text.match(/^## /gm)).toHaveLength(2);
    expect(text).toContain('## Anh · ');
    expect(text).toContain('## Eve · ');
    expect(text.endsWith('**2 giờ** sáng.\n')).toBe(true);
  });

  it('makes a plain ASCII file name from the title and the day', () => {
    const day = new Date(2026, 10, 26, 9);
    expect(exportFileName('Script: kiểm tra C:\\ "ổ đĩa" Đà Nẵng?', day)).toBe(
      'eve-one-script-kiem-tra-c-o-dia-da-nang-2026-11-26.md',
    );
    expect(exportFileName('../..', day)).toBe('eve-one-2026-11-26.md');
    expect(exportFileName('a'.repeat(200), day)).toBe(`eve-one-${'a'.repeat(60)}-2026-11-26.md`);
  });

  it('reads every page of a long chat, oldest first', async () => {
    const first = Array.from({ length: 500 }, (_, i) => msg(101 + i, 'user', `m${101 + i}`));
    const older = Array.from({ length: 100 }, (_, i) => msg(1 + i, 'user', `m${1 + i}`));
    const fetchMock = vi.fn((input: RequestInfo | URL) =>
      Promise.resolve(jsonResponse(200, String(input).includes('before_id=101') ? older : first)),
    );
    vi.stubGlobal('fetch', fetchMock);
    const rows = await allMessages('c1');
    expect(rows).toHaveLength(600);
    expect(rows[0]?.id).toBe(1);
    expect(rows.at(-1)?.id).toBe(600);
    expect(String(fetchMock.mock.calls[0]?.[0])).toContain('/messages?limit=500');
  });
});
