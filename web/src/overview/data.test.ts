// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import { channelHealth, nextBackgroundRun, recentNotes, sinceText, todayEntries, todoItems } from './data';
import { at, channel, job } from './fixtures';

const NOW = new Date(2026, 10, 26, 12, 0, 0);

describe('overview data', () => {
  it('tells which channel needs attention and why', () => {
    expect(channelHealth(channel('telegram', 'Telegram'))).toEqual({ state: 'ok' });
    expect(channelHealth(channel('t', 'T', { enabled: false }))).toEqual({ state: 'off' });
    expect(channelHealth(channel('t', 'T', { available: false }))).toEqual({ state: 'off' });
    expect(channelHealth(channel('t', 'T', { missing_secrets: ['x'] }))).toMatchObject({ problem: 'token' });
    expect(channelHealth(channel('t', 'T', { poll_failures: 2 }))).toEqual({ state: 'ok' });
    expect(channelHealth(channel('t', 'T', { poll_failures: 3 }))).toMatchObject({ problem: 'polling', failures: 3 });
    expect(channelHealth(channel('t', 'T', { polling: false, webhook_set: false }))).toMatchObject({
      problem: 'webhook',
    });
    expect(channelHealth(channel('t', 'T', { owner_bound: false }))).toMatchObject({ problem: 'owner' });
  });

  it('collects the things to handle', () => {
    const items = todoItems(
      {
        channels: [channel('zalo_bot', 'Zalo Bot', { owner_bound: false }), channel('telegram', 'Telegram')],
        unread: 4,
        proposals: [
          { status: 'draft' },
          { status: 'passed' },
          { status: 'applied' },
        ] as never,
        board: {
          backlog: [],
          todo: [{ column: 'todo', due_at: '2026-11-25T01:00:00Z' }],
          doing: [{ column: 'doing', due_at: '2026-12-25T01:00:00Z' }],
          done: [{ column: 'done', due_at: '2026-11-01T01:00:00Z' }],
        } as never,
        jobs: [job('a', 'A', { last_status: 'error' }), job('b', 'B', { last_status: 'error', enabled: false })],
      },
      NOW,
    );
    expect(items.map((i) => [i.kind, i.count])).toEqual([
      ['channel', 1],
      ['inbox', 4],
      ['learning', 2],
      ['overdue', 1],
      ['jobError', 1],
    ]);
    expect(items[0]).toMatchObject({ label: 'Zalo Bot', problem: 'owner' });
    expect(todoItems({}, NOW)).toEqual([]);
  });

  it("lists today's runs, done and to come, in order", () => {
    const entries = todayEntries(
      [
        job('a', 'Sao lưu', { last_run_at: at(2, 0, NOW), next_run_at: at(2, 0, new Date(2026, 10, 27)) }),
        job('b', 'Họp', { next_run_at: at(14, 30, NOW) }),
        job('c', 'Lỗi', { last_run_at: at(8, 0, NOW), last_status: 'error' }),
        job('d', 'Tắt', { enabled: false, next_run_at: at(15, 0, NOW) }),
      ],
      NOW,
    );
    expect(entries.map((e) => [e.job.name, e.past, e.failed])).toEqual([
      ['Sao lưu', true, false],
      ['Lỗi', true, true],
      ['Họp', false, false],
    ]);
  });

  it('finds the next background run and the newest notes', () => {
    const next = nextBackgroundRun(
      [
        job('a', 'Nhắc', { next_run_at: at(13, 0, NOW) }),
        job('b', 'Tóm tắt', { action: 'prompt', next_run_at: at(18, 0, NOW) }),
        job('c', 'Bản tin', { action: 'prompt', next_run_at: at(16, 0, NOW) }),
      ],
      NOW,
    );
    expect(next?.job.name).toBe('Bản tin');
    const notes = recentNotes([
      { path: 'a.md', title: 'A', folder: '', tags: [], modified_at: '2026-11-20T00:00:00Z' },
      { path: 'b.md', title: 'B', folder: '', tags: [], modified_at: '2026-11-26T00:00:00Z' },
      { path: 'c.md', title: 'C', folder: '', tags: [], modified_at: null },
      // QA7-018: what Eve runs on is not the owner's recent writing.
      { path: 'skills/ban-hang/SKILL.md', title: 'Win-Loss Review', folder: 'skills', tags: [], modified_at: '2026-11-27T00:00:00Z' },
      { path: 'agents/tro-ly.md', title: 'Trợ lý', folder: 'agents', tags: [], modified_at: '2026-11-27T00:00:00Z' },
      { path: 'workflows/quy-trinh.md', title: 'Quy trình', folder: 'workflows', tags: [], modified_at: '2026-11-27T00:00:00Z' },
    ]);
    expect(notes.map((n) => n.path)).toEqual(['b.md', 'a.md']);
  });

  it('passes the failure count of a channel that stopped receiving', () => {
    const [item] = todoItems({ channels: [channel('zalo_bot', 'Zalo Bot', { poll_failures: 4 })] }, NOW);
    expect(item).toMatchObject({ kind: 'channel', problem: 'polling', failures: 4 });
  });

  it('says how long ago something happened', () => {
    const ago = (ms: number) => new Date(NOW.getTime() - ms);
    expect(sinceText(ago(25 * 60_000), NOW, 'en')).toBe('25 minutes ago');
    expect(sinceText(ago(3 * 3_600_000), NOW, 'en')).toBe('3 hours ago');
    expect(sinceText(ago(86_400_000), NOW, 'en')).toBe('yesterday');
    expect(sinceText(ago(10_000), NOW, 'en')).toBe('1 minute ago');
    expect(sinceText(ago(10 * 86_400_000), NOW, 'en')).toBe('16/11/2026' /* Settings › Display default: day/month/year */);
    expect(sinceText(ago(25 * 60_000), NOW, 'vi')).toBe('25 phút trước');
  });
});
