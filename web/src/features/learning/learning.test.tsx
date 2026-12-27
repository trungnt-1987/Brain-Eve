// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Tự học (M9 PR8b, round 11 H1-H7): the page, its three tabs and "Eve đã nhớ" in the chat.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setBrain, setCsrfToken, type Conversation } from '../../api';
import i18n from '../../i18n';
import type { LearnedMemory, LearningSettings, LearningStatus, Proposal, Run } from '../../learningApi';
import { asPhone, asTurningPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, BRAIN, jsonResponse, routedFetch } from '../../test-utils';
import { UNDO_MS } from '../tasks/UndoToasts';
import { ChatMemories } from './ChatMemories';
import { countChanges, parseDiff } from './diff';
import { LearningPage } from './LearningPage';
import { AUTOSAVE_MS, confidenceLevel, sourceLink } from './MemoriesTab';

const NOW = new Date('2026-11-28T03:00:00Z');

function memory(over: Partial<LearnedMemory> = {}): LearnedMemory {
  return {
    id: 1,
    path: 'memory/learned/2026-11-27-winbox.md',
    title: 'Winbox',
    category: 'preference',
    confidence: 0.9,
    conversation_id: 'c'.repeat(32),
    message_ids: [7, 3],
    commit: 'abc1234',
    status: 'active',
    exists: true,
    body: 'Bạn cấu hình MikroTik bằng Winbox.',
    content_hash: 'a'.repeat(64),
    created_at: '2026-11-27T02:00:00Z',
    updated_at: '2026-11-27T02:00:00Z',
    conversation_title: 'Cấu hình router',
    ...over,
  };
}

function proposal(over: Partial<Proposal> = {}): Proposal {
  return {
    id: 'f'.repeat(32),
    title: 'Thêm bước kiểm tra sao lưu',
    rationale: 'Bạn hay quên kiểm tra bản sao lưu.',
    action: 'write',
    target_path: 'skills/sao-luu.md',
    status: 'draft',
    report: null,
    created_by: 'eve-learning',
    created_at: '2026-11-27T05:00:00Z',
    tested_at: null,
    decided_by: null,
    decided_at: null,
    applied_commit: null,
    rollback_commit: null,
    current_text: '1. Sao lưu\n',
    proposed_text: '1. Sao lưu\n2. Kiểm tra\n',
    diff: '--- a/skills/sao-luu.md\n+++ b/skills/sao-luu.md\n@@ -1 +1,2 @@\n 1. Sao lưu\n+2. Kiểm tra\n',
    ...over,
  };
}

const REPORT = {
  ok: true,
  checks: [
    { name: 'no_secrets', ok: true, detail: '' },
    { name: 'no_regression', ok: true, detail: '' },
  ],
  cases: 3,
  baseline_passed: 3,
  candidate_passed: 3,
  warnings: [],
  harness2: { vendored: false, note: 'not vendored' },
};

const STATUS: LearningStatus = {
  enabled: true,
  paused: false,
  level: 1,
  vault_is_git: true,
  provider: null,
  idle_minutes: 10,
  min_confidence: 0.7,
  max_per_run: 5,
  memories: 2,
  memories_kept: 2,
  runs: 1,
  last_run_at: '2026-11-27T02:00:00Z',
  evidence: {},
  harness2: { vendored: false, license_present: false, note: 'not vendored yet' },
};

const SETTINGS: LearningSettings = {
  paused: false,
  idle_minutes: 10,
  min_confidence: 0.7,
  max_per_run: 5,
  mode: 'auto',
  kinds: { memory: true, wiki: true, skill: false, agent: false, workflow: false, task: false },
  min_turns: 1,
  defaults: { idle_minutes: 10, min_confidence: 0.7, max_per_run: 5 },
  chosen: [],
  updated_at: null,
  updated_by: null,
};

const RUNS: Run[] = [
  {
    id: 2,
    conversation_id: 'c'.repeat(32),
    through_message_id: 7,
    status: 'ok',
    provider: 'anthropic',
    candidates: 2,
    written: 2,
    error: null,
    started_at: '2026-11-27T02:00:00Z',
    finished_at: '2026-11-27T02:00:05Z',
    conversation_title: 'Cấu hình router',
  },
  {
    id: 1,
    conversation_id: 'd'.repeat(32),
    through_message_id: 4,
    status: 'error',
    provider: 'anthropic',
    candidates: 0,
    written: 0,
    error: 'provider_unavailable',
    started_at: '2026-11-26T02:00:00Z',
    finished_at: '2026-11-26T02:00:05Z',
    conversation_title: null,
  },
];

let api: ReturnType<typeof routedFetch>;
const sent: { method: string; url: string; body: unknown; keepalive?: boolean }[] = [];

function Where() {
  const location = useLocation();
  return <p data-testid="where">{`${location.pathname}${location.search}`}</p>;
}

function page(path = '/learning') {
  setBrain(BRAIN.id);
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/learning" element={<LearningPage />} />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  );
}

function setup(memories: LearnedMemory[], proposals: Proposal[]) {
  api = routedFetch({
    'GET /api/learning/status': () => jsonResponse(200, STATUS),
    'GET /api/learning/memories': () => jsonResponse(200, memories),
    'GET /api/learning/proposals': () => jsonResponse(200, proposals),
    'GET /api/learning/settings': () => jsonResponse(200, SETTINGS),
    'GET /api/learning/runs': () => jsonResponse(200, RUNS),
    'GET /api/learning/metrics': () =>
      jsonResponse(200, { memories: 2, wiki: 0, tokens: 1200, tokens_today: 300, commits: 2 }),
    'GET /api/learning/log': () =>
      jsonResponse(200, [
        {
          day: '2026-12-07',
          runs: 2,
          written: ['Công cụ MikroTik'],
          proposed: 1,
          tried: [],
          blocked: { 'secret:credential_phrase': 1 },
          errors: 0,
          tokens: 1200,
        },
      ]),
    'GET /api/learning/commits': () =>
      jsonResponse(200, [{ commit: 'abc12345def', at: '2026-12-07T02:00:00Z', run_id: 3, titles: ['Công cụ MikroTik'], status: 'active' }]),
    'POST /api/learning/runs/last/undo': () => jsonResponse(200, { run: 3, undone: ['memory/learned/a.md'], kept: [] }),
    'POST /api/learning/memories/1/undo': () => jsonResponse(200, { commit: 'def5678' }),
    'POST /api/learning/memories/2/undo': () => jsonResponse(200, { commit: 'def5679' }),
    'DELETE /api/learning/memories/1': () => jsonResponse(204, null),
    'DELETE /api/learning/memories/2': () => jsonResponse(204, null),
    'GET /api/learning/curator': () =>
      jsonResponse(200, {
        on: false,
        last: null,
        runs: [
          {
            id: 9,
            status: 'ok',
            at: '2026-12-07T09:00+07:00',
            reason: 'manual',
            memory: 'Mục lục bộ nhớ đã sắp lại.',
            wiki_scope: 'full',
            wiki_reason: '',
            issues: ['Trang wiki/a.md không có liên kết nào tới'],
            error: null,
          },
        ],
      }),
    'POST /api/learning/curator/run': () => jsonResponse(200, { status: 'ok' }),
    'GET /api/learning/auto': () =>
      jsonResponse(200, {
        on: false,
        pending: 2,
        mistakes: {},
        judged_today: 5,
        runs_today: 0,
        caps: { judged: 40, runs: 1, mistakes: 3 },
        runs: [],
      }),
    'GET /api/learning/lessons': () =>
      jsonResponse(200, [
        {
          id: 4,
          agent: 'viet-bai',
          agent_name: 'Viết bài',
          scope: 'team:t1',
          where: 'team',
          team_name: 'Marketing',
          kind: 'method',
          text: 'Tóm tắt trước khi chia việc.',
          source: 'self',
          created_at: '2026-12-07T02:00:00Z',
        },
      ]),
    'DELETE /api/agents/viet-bai/lessons/4': () => jsonResponse(200, {}),
  });
  const inner = api.fn.getMockImplementation();
  if (!inner) throw new Error('routedFetch has no handler');
  api.fn.mockImplementation((input, init) => {
    const method = init?.method ?? 'GET';
    if (method !== 'GET') {
      sent.push({
        method,
        url: String(input),
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
        keepalive: init?.keepalive,
      });
    }
    return inner(input, init);
  });
  vi.stubGlobal('fetch', api.fn);
}

beforeEach(async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(NOW);
  sent.length = 0;
  setCsrfToken('csrf');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('diff', () => {
  it('drops the file headers and marks added and removed lines', () => {
    const lines = parseDiff('--- a/x.md\n+++ b/x.md\n@@ -1,2 +1,2 @@\n giữ\n-cũ\n+mới\n+--- không phải đầu tệp\n');
    expect(lines.map((l) => l.kind)).toEqual(['hunk', 'ctx', 'del', 'add', 'add']);
    expect(lines[4]?.text).toBe('--- không phải đầu tệp');
    expect(countChanges(lines)).toEqual({ added: 2, removed: 1 });
  });

  it('reads a diff without hunks as change lines', () => {
    expect(parseDiff('+4. Kiểm tra')).toEqual([{ kind: 'add', text: '4. Kiểm tra' }]);
    expect(parseDiff('')).toEqual([]);
  });
});

describe('memory helpers', () => {
  it('names the confidence and links the first message', () => {
    expect([0.95, 0.85, 0.8, 0.7, 0.5].map(confidenceLevel)).toEqual(['high', 'high', 'mid', 'mid', 'low']);
    expect(sourceLink(memory())).toBe(`/chat?c=${'c'.repeat(32)}&m=3`);
    expect(sourceLink(memory({ message_ids: [] }))).toBe(`/chat?c=${'c'.repeat(32)}`);
    expect(sourceLink(memory({ conversation_title: null }))).toBeNull();
    expect(sourceLink(memory({ conversation_id: null }))).toBeNull();
  });
});

describe('Tự học page', () => {
  it('shows a memory on its card without Markdown marks (QA2-22)', async () => {
    setup([memory({ body: '## Ghi nhớ\nDạng **bảng**. **Vì sao:** xem [mẫu](notes/mau.md), lệnh `ls 2*3*4`.' })], []);
    page();
    const text = await screen.findByText(/Vì sao:/);
    expect(text.textContent).toBe('Ghi nhớ\nDạng bảng. Vì sao: xem mẫu, lệnh ls 2*3*4.');
  });

  it('opens "Chờ duyệt" while a proposal waits, and approves only after a passed test (H1, H4, H5)', async () => {
    setup([memory()], [proposal()]);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page();
    const tab = await screen.findByRole('tab', { name: /Chờ duyệt/ });
    expect(tab).toHaveAttribute('aria-selected', 'true');
    expect(tab).toHaveTextContent('1');
    expect(screen.getByText('Đang bật')).toBeInTheDocument();
    expect(screen.getByText('1 điều đã nhớ')).toBeInTheDocument();

    const card = screen.getByRole('article', { name: 'Thêm bước kiểm tra sao lưu' });
    expect(within(card).getByText('Bạn hay quên kiểm tra bản sao lưu.')).toBeInTheDocument();
    expect(within(card).getByText('Eve rút từ trò chuyện', { exact: false })).toBeInTheDocument();
    const added = card.querySelector('.lrn-diff-add');
    expect(added).toHaveTextContent('2. Kiểm tra');
    expect(card.querySelector('.lrn-diff')).not.toHaveTextContent('+++ b/');
    expect(within(card).getByText(/Chưa chạy thử/, { selector: 'p' })).toBeInTheDocument();
    const approve = within(card).getByRole('button', { name: 'Duyệt' });
    expect(approve).toBeDisabled();
    expect(approve).toHaveAccessibleDescription('Chạy thử đạt thì mới duyệt được.');

    await user.click(within(card).getByRole('button', { name: 'Xem toàn văn trước/sau' }));
    expect(within(card).getByText('Trước').nextSibling).toHaveTextContent('1. Sao lưu');

    api.queue('POST /api/learning/proposals/' + 'f'.repeat(32) + '/test', jsonResponse(200, proposal({ status: 'passed', report: REPORT })));
    await user.click(within(card).getByRole('button', { name: 'Chạy thử' }));
    expect(await screen.findByText('Chạy thử đạt.')).toBeInTheDocument();
    expect(within(card).getByText('Đạt 3/3 ca (trước khi đổi: 3/3)')).toBeInTheDocument();
    expect(within(card).getByText('Không chứa bí mật')).toBeInTheDocument();

    await user.click(within(card).getByRole('button', { name: 'Duyệt' }));
    const dialog = screen.getByRole('alertdialog', { name: 'Duyệt đề xuất "Thêm bước kiểm tra sao lưu"?' });
    expect(within(dialog).getByText('skills/sao-luu.md')).toBeInTheDocument();
    expect(within(dialog).getByText(/1 dòng thêm, 0 dòng bớt/)).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Huỷ' })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(sent.some((s) => s.url.endsWith('/approve'))).toBe(false);

    api.queue('POST /api/learning/proposals/' + 'f'.repeat(32) + '/approve', jsonResponse(200, proposal({ status: 'applied', report: REPORT })));
    await user.click(within(card).getByRole('button', { name: 'Duyệt' }));
    await user.click(screen.getByRole('button', { name: 'Duyệt và áp dụng' }));
    expect(await screen.findByText('Đã áp dụng đề xuất.')).toBeInTheDocument();
    expect(sent.filter((s) => s.url.endsWith('/approve'))).toHaveLength(1);
    expect(screen.getByText('Không có đề xuất nào chờ duyệt.')).toBeInTheDocument();
    // Handled ones fold away; an applied one can be undone there.
    await user.click(screen.getByText('Đã xử lý (1)'));
    expect(screen.getByRole('button', { name: 'Hoàn tác' })).toBeInTheDocument();
  });

  it('opens "Eve đã nhớ" when nothing waits, grouped by kind, with search and "Học từ" (H2)', async () => {
    setup(
      [
        memory(),
        memory({
          id: 2,
          title: 'Dự án Eve',
          category: 'project',
          confidence: 0.6,
          body: 'Đang làm Eve trên máy test.',
          status: 'edited',
          conversation_title: null,
        }),
      ],
      [proposal({ status: 'rejected' })],
    );
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page();
    expect(await screen.findByRole('tab', { name: /Eve đã nhớ/ })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('heading', { level: 3, name: /Sở thích/ })).toHaveTextContent('1');
    expect(screen.getByRole('heading', { level: 3, name: /Công việc/ })).toBeInTheDocument();
    expect(screen.getByText('Tin cậy cao')).toBeInTheDocument();
    expect(screen.getByText('Tin cậy thấp')).toBeInTheDocument();
    expect(screen.getByText('Học từ một cuộc trò chuyện đã xoá')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Học từ: Cấu hình router' })).toHaveAttribute(
      'href',
      `/chat?c=${'c'.repeat(32)}&m=3`,
    );

    // Without accents, "may test" finds "máy test".
    await user.type(screen.getByRole('searchbox', { name: 'Tìm trong điều Eve đã nhớ' }), 'may test');
    expect(screen.queryByText('Winbox')).not.toBeInTheDocument();
    expect(screen.getByText('Dự án Eve')).toBeInTheDocument();
    await user.clear(screen.getByRole('searchbox'));
    await user.click(screen.getByRole('button', { name: /^Công việc/ }));
    expect(screen.queryByText('Winbox')).not.toBeInTheDocument();
  });

  it('saves a correction as you type, with the hash it read (H2)', async () => {
    setup([memory()], []);
    api.queue(
      'PUT /api/learning/memories/1',
      jsonResponse(200, { ...memory({ body: 'Bạn dùng Winbox 4.', status: 'edited', content_hash: 'b'.repeat(64) }), conversation_title: null }),
    );
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page();
    await user.click(await screen.findByRole('button', { name: 'Mở: Winbox' }));
    const drawer = screen.getByRole('complementary', { name: 'Điều Eve đã nhớ' });
    const box = within(drawer).getByLabelText('Nội dung');
    await user.clear(box);
    await user.type(box, 'Bạn dùng Winbox 4.');
    expect(within(drawer).getByText('Chưa lưu')).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(AUTOSAVE_MS + 10);
    });
    await waitFor(() => expect(within(drawer).getByText('Đã lưu')).toBeInTheDocument());
    const put = sent.find((s) => s.method === 'PUT');
    expect(put?.body).toEqual({ body: 'Bạn dùng Winbox 4.', base_hash: 'a'.repeat(64) });
    // The chat title is kept although the edit answer does not carry it.
    expect(within(drawer).getByRole('link', { name: 'Học từ: Cấu hình router' })).toBeInTheDocument();
    expect(within(drawer).getByRole('link', { name: 'Mở trong Second Brain' })).toHaveAttribute(
      'href',
      `/brain?note=${encodeURIComponent('memory/learned/2026-11-27-winbox.md')}`,
    );
  });

  it('deletes at once behind "Hoàn tác" and sends the delete only after 8 seconds (H3)', async () => {
    setup([memory()], []);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page();
    await user.click(await screen.findByRole('button', { name: 'Mở: Winbox' }));
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    expect(screen.queryByText('Bạn cấu hình MikroTik bằng Winbox.')).not.toBeInTheDocument();
    expect(screen.getByText('Đã xoá "Winbox". Eve sẽ không học lại đúng điều này.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    expect(screen.getByText('Bạn cấu hình MikroTik bằng Winbox.')).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(UNDO_MS + 10);
    });
    expect(sent.some((s) => s.method === 'DELETE')).toBe(false);

    await user.click(screen.getByRole('button', { name: 'Mở: Winbox' }));
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    expect(sent.some((s) => s.method === 'DELETE')).toBe(false);
    await act(async () => {
      vi.advanceTimersByTime(UNDO_MS + 10);
    });
    await waitFor(() =>
      expect(sent.filter((s) => s.method === 'DELETE').map((s) => s.url)).toEqual(['/api/b/main0001/learning/memories/1']),
    );
    expect(screen.getByText('Eve chưa nhớ điều gì.')).toBeInTheDocument();
  });

  it('sends a waiting delete at once, with keepalive, when the tab is hidden or closed', async () => {
    setup([memory()], []);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page();
    await user.click(await screen.findByRole('button', { name: 'Mở: Winbox' }));
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    expect(sent.some((s) => s.method === 'DELETE')).toBe(false);
    await act(async () => {
      window.dispatchEvent(new Event('pagehide'));
    });
    await waitFor(() => expect(sent.filter((s) => s.method === 'DELETE')).toHaveLength(1));
    expect(sent.find((s) => s.method === 'DELETE')?.keepalive).toBe(true);
    expect(screen.queryByRole('button', { name: 'Hoàn tác' })).not.toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(UNDO_MS + 10);
    });
    expect(sent.filter((s) => s.method === 'DELETE')).toHaveLength(1); // not sent twice
  });

  it('undoes a memory as Eve wrote it, and a link can open one (H2, H7)', async () => {
    setup([memory(), memory({ id: 2, title: 'Trà', body: 'Bạn thích trà.' })], []);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page('/learning?memory=2');
    const drawer = await screen.findByRole('complementary', { name: 'Điều Eve đã nhớ' });
    expect(within(drawer).getByRole('heading', { name: 'Trà' })).toBeInTheDocument();
    await user.click(within(drawer).getByRole('button', { name: 'Hoàn tác' }));
    expect(await screen.findByText('Đã hoàn tác "Trà". Eve sẽ không học lại đúng điều này.')).toBeInTheDocument();
    expect(sent.map((s) => `${s.method} ${s.url}`)).toEqual(['POST /api/b/main0001/learning/memories/2/undo']);
    expect(screen.queryByText('Bạn thích trà.')).not.toBeInTheDocument();
  });

  it('marks the proposal a notice opened (H8)', async () => {
    setup([memory()], [proposal({ id: 'e'.repeat(32), status: 'applied' })]);
    page(`/learning?proposal=${'e'.repeat(32)}`);
    const card = await screen.findByRole('article', { name: 'Thêm bước kiểm tra sao lưu' });
    expect(screen.getByRole('tab', { name: /Chờ duyệt/ })).toHaveAttribute('aria-selected', 'true');
    expect(card).toHaveClass('lrn-focus');
    expect(card.closest('details')).toHaveAttribute('open');
  });

  it('switches learning off next to its status and sets this Brain’s numbers, back to the default too (H6, M12)', async () => {
    setup([memory()], []);
    api.queue('PATCH /api/learning/settings', jsonResponse(200, { ...SETTINGS, paused: true }));
    api.queue(
      'PATCH /api/learning/settings',
      jsonResponse(200, { ...SETTINGS, paused: true, idle_minutes: 60, chosen: ['idle_minutes'] }),
    );
    api.queue('PATCH /api/learning/settings', jsonResponse(200, { ...SETTINGS, paused: true }));
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page('/learning?tab=activity');
    // The switch sits in the status row, on while learning runs; the Activity tab has none (M12).
    const toggle = await screen.findByRole('switch', { name: 'Tự học' });
    expect(screen.getAllByRole('switch')).toHaveLength(1);
    expect(toggle).toBeChecked();
    await user.click(toggle);
    await waitFor(() => expect(screen.getByText('Đang tắt')).toBeInTheDocument());
    expect(screen.getByRole('switch', { name: 'Tự học' })).not.toBeChecked();
    expect(screen.getByRole('heading', { name: /Nhật ký học gần đây/ })).toBeInTheDocument();
    const idle = screen.getByRole('combobox', { name: 'Thời gian chờ' });
    expect(within(idle).getByRole('option', { name: 'Mặc định (10 phút)' })).toBeInTheDocument();
    await user.selectOptions(idle, '60');
    await waitFor(() => expect(idle).toHaveValue('60'));
    expect(within(idle).getByRole('option', { name: '1 giờ' })).toBeInTheDocument();
    await user.selectOptions(idle, '');
    await waitFor(() => expect(idle).toHaveValue(''));
    expect(sent.map((s) => s.body)).toEqual([{ paused: true }, { idle_minutes: 60 }, { idle_minutes: null }]);

    expect(screen.getByRole('link', { name: 'Cấu hình router' })).toHaveAttribute('href', `/chat?c=${'c'.repeat(32)}`);
    expect(screen.getByText('Cuộc trò chuyện đã xoá')).toBeInTheDocument();
    // The reason in words, never the bare code (QA2-16).
    expect(screen.getByText(/Model chưa được cấu hình/)).toBeInTheDocument();
    expect(screen.queryByText(/provider_unavailable/)).not.toBeInTheDocument();
    expect(screen.getByText(/nhớ 2 điều/)).toBeInTheDocument();
  });

  it('shows the loop: mode, switches, figures, diary with blocked items, undo of the last run (H20)', async () => {
    setup([memory()], []);
    api.queue('PATCH /api/learning/settings', jsonResponse(200, { ...SETTINGS, mode: 'dry_run' }));
    answerConfirm(true);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page('/learning?tab=activity');
    const dry = await screen.findByRole('radio', { name: /Chạy thử/ });
    expect(screen.getByRole('radio', { name: /Tự ghi/ })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: /Ghi nhớ/ })).toBeChecked();
    // 5G: skills, assistants, workflows and tasks are proposals now, switchable.
    expect(screen.getByRole('checkbox', { name: /Kỹ năng/ })).toBeEnabled();
    expect(screen.getByRole('checkbox', { name: /Kỹ năng/ })).not.toBeChecked();
    await user.click(dry);
    await waitFor(() => expect(screen.getByRole('radio', { name: /Chạy thử/ })).toBeChecked());
    expect(sent.at(-1)?.body).toEqual({ mode: 'dry_run' });
    expect(await screen.findByText('Commit học')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Nhật ký học theo ngày' })).toBeInTheDocument();
    expect(screen.getByText(/có bí mật \(mật khẩu, khoá\) \(1\)/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Dừng' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Hoàn tác lần học gần nhất' }));
    expect(await screen.findByText('Đã hoàn tác 1 ghi nhớ của lần học gần nhất.')).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it('keeps the advice for learning, the Curator and learning from mistakes on Activity (5G)', async () => {
    setup([memory()], []);
    api.queue('PATCH /api/learning/settings', jsonResponse(200, { ...SETTINGS, guidance: 'Bỏ qua giờ họp' }));
    api.queue('PATCH /api/learning/settings', jsonResponse(200, { ...SETTINGS, guidance: 'Bỏ qua giờ họp', curator_on: true }));
    api.queue('PATCH /api/learning/settings', jsonResponse(200, { ...SETTINGS, guidance: 'Bỏ qua giờ họp', curator_on: true, auto_fix: true }));
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page('/learning?tab=activity');
    const box = await screen.findByRole('textbox', { name: 'Hướng dẫn cho Eve khi học' });
    await user.type(box, 'Bỏ qua giờ họp');
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(sent.at(-1)?.body).toEqual({ guidance: 'Bỏ qua giờ họp' }));
    expect(await screen.findByText('Trang wiki/a.md không có liên kết nào tới')).toBeInTheDocument();
    await user.click(screen.getByRole('checkbox', { name: 'Tự chạy mỗi 24 giờ' }));
    await waitFor(() => expect(sent.at(-1)?.body).toEqual({ curator_on: true }));
    expect(screen.getByText(/chấm 5\/40/)).toBeInTheDocument();
    await user.click(screen.getByRole('checkbox', { name: 'Bật học từ lỗi' }));
    await waitFor(() => expect(sent.at(-1)?.body).toEqual({ auto_fix: true }));
    expect(await screen.findByText(/Chưa bật loại nào/)).toBeInTheDocument();
  });

  it('turns on writing straight into the wiki, off by default', async () => {
    setup([memory()], []);
    api.queue('PATCH /api/learning/settings', jsonResponse(200, { ...SETTINGS, wiki_direct: true }));
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page('/learning?tab=activity');
    const box = await screen.findByRole('checkbox', { name: 'Ghi thẳng vào wiki, không cần duyệt' });
    expect(box).not.toBeChecked();
    await user.click(box);
    await waitFor(() => expect(sent.at(-1)?.body).toEqual({ wiki_direct: true }));
    await waitFor(() => expect(box).toBeChecked());
  });

  it('keeps the eveone.vn copy off until the owner switches it on', async () => {
    setup([memory()], []);
    const off = { on: false, job_id: null, next_run_at: null, last_run_at: null, last_status: null, last_error: null };
    api.queue('GET /api/learning/eveone', jsonResponse(200, off));
    api.queue('PUT /api/learning/eveone', jsonResponse(200, { ...off, on: true, job_id: 'j1' }));
    api.queue('GET /api/learning/eveone', jsonResponse(200, { ...off, on: true, job_id: 'j1' }));
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page('/learning?tab=activity');
    const box = await screen.findByRole('checkbox', { name: 'Tự lấy thông tin từ eveone.vn mỗi ngày lúc 03:00' });
    expect(box).not.toBeChecked();
    await user.click(box);
    await waitFor(() => expect(sent.at(-1)?.body).toEqual({ on: true }));
    await waitFor(() => expect(box).toBeChecked());
  });

  it('lists every assistant\u2019s lessons and revokes one (K5)', async () => {
    setup([memory()], []);
    answerConfirm(true);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    page('/learning?tab=lessons');
    expect(await screen.findByText('Tóm tắt trước khi chia việc.')).toBeInTheDocument();
    expect(screen.getByText(/Marketing/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Viết bài' })).toHaveAttribute('href', '/partners?p=agent%3Aviet-bai');
    await user.click(screen.getByRole('button', { name: 'Thu hồi' }));
    expect(await screen.findByText('Đã thu hồi bài học.')).toBeInTheDocument();
    expect(sent.at(-1)?.method).toBe('DELETE');
    vi.unstubAllGlobals();
  });

  it('says so when the page cannot load', async () => {
    api = routedFetch({});
    vi.stubGlobal('fetch', api.fn);
    page();
    expect(await screen.findByRole('alert')).toHaveTextContent('Không tải được dữ liệu Tự học.');
  });
});

const PREVIEW = 'p'.repeat(22);

function preview() {
  return {
    conversation_id: 'c'.repeat(32),
    status: 'review',
    preview_id: PREVIEW,
    items: [
      { index: 0, title: 'Lab', category: 'profile', content: 'Lab của bạn chạy Proxmox 9.', confidence: 0.9 },
      { index: 1, title: 'Router', category: 'profile', content: 'Bạn dùng MikroTik ở nhà.', confidence: 0.75 },
      {
        index: 2,
        title: 'Ngôn ngữ',
        category: 'instruction',
        content: 'Luôn trả lời bạn bằng tiếng Việt.',
        confidence: 0.6,
      },
    ],
    rejected: {},
    expires_at: '2026-11-28T06:45:00Z',
    error: null,
  };
}

describe('"Eve đã nhớ" in the chat (H7)', () => {
  const chat = { id: 'c'.repeat(32), title: 'Cấu hình router', project_id: null } as unknown as Conversation;

  function panel(c: Conversation = chat) {
    setBrain(BRAIN.id);
    return render(
      <MemoryRouter>
        <ChatMemories chat={c} busy={false} />
      </MemoryRouter>,
    );
  }

  it('lists what Eve learned here, undoes or deletes it, and learns now', async () => {
    setup([], []);
    api.queue(
      `GET /api/learning/memories?conversation_id=${'c'.repeat(32)}`,
      jsonResponse(200, [memory(), memory({ id: 2, title: 'Trà', status: 'edited' })]),
    );
    api.queue(`POST /api/learning/extract/${'c'.repeat(32)}/preview`, jsonResponse(200, preview()));
    api.queue(
      `POST /api/learning/previews/${PREVIEW}`,
      jsonResponse(200, {
        conversation_id: 'c'.repeat(32),
        status: 'ok',
        written: ['memory/learned/x.md'],
        candidates: 3,
        rejected: { not_chosen: 1 },
        error: null,
        proposed: ['p1'],
      }),
    );
    api.queue(
      `GET /api/learning/memories?conversation_id=${'c'.repeat(32)}`,
      jsonResponse(200, [memory({ id: 3, title: 'Mới' })]),
    );
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    panel();
    expect(await screen.findByRole('link', { name: 'Winbox' })).toHaveAttribute('href', '/learning?tab=memories&memory=1');

    await user.click(screen.getByRole('button', { name: 'Hoàn tác: Winbox' }));
    expect(await screen.findByText('Đã bỏ "Winbox".')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Hoàn tác: Trà' }));
    expect(await screen.findByText('Đã bỏ "Trà".')).toBeInTheDocument();
    expect(sent.map((s) => `${s.method} ${s.url}`)).toEqual([
      'POST /api/b/main0001/learning/memories/1/undo',
      'DELETE /api/b/main0001/learning/memories/2',
    ]);

    // "Học thêm" lists Eve's suggestions first (C1): high and medium start ticked, low not.
    await user.click(screen.getByRole('button', { name: 'Học thêm từ cuộc này' }));
    const dialog = await screen.findByRole('dialog', { name: 'Eve gợi ý ghi nhớ' });
    const lab = within(dialog).getByRole('checkbox', { name: 'Lab' });
    const router = within(dialog).getByRole('checkbox', { name: 'Router' });
    const lang = within(dialog).getByRole('checkbox', { name: 'Ngôn ngữ' });
    expect(lab).toHaveFocus();
    expect([lab, router, lang].map((b) => (b as HTMLInputElement).checked)).toEqual([true, true, false]);
    expect(within(dialog).getByText(/Sẽ chờ duyệt ở Tự học/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Học thêm từ cuộc này' })).toBeDisabled();
    await user.click(lab);
    await user.click(lang);
    await user.click(within(dialog).getByRole('button', { name: 'Ghi nhớ 2 mục' }));
    expect(await screen.findByText('Eve nhớ thêm 1 điều. Có 1 đề xuất mới chờ duyệt.')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    const kept = sent.find((s) => s.url.endsWith(`/previews/${PREVIEW}`));
    expect(kept?.body).toEqual({ chosen: [1, 2] });
    expect(await screen.findByRole('link', { name: 'Mới' })).toBeInTheDocument();
  });

  it('closes the list without writing, and says when there is nothing or it expired', async () => {
    setup([], []);
    api.queue(`POST /api/learning/extract/${'c'.repeat(32)}/preview`, jsonResponse(200, preview()));
    api.queue(`DELETE /api/learning/previews/${PREVIEW}`, new Response(null, { status: 204 }));
    api.queue(
      `POST /api/learning/extract/${'c'.repeat(32)}/preview`,
      jsonResponse(200, { ...preview(), status: 'nothing_new', preview_id: null, items: [] }),
    );
    api.queue(`POST /api/learning/extract/${'c'.repeat(32)}/preview`, jsonResponse(200, preview()));
    api.queue(
      `POST /api/learning/previews/${PREVIEW}`,
      jsonResponse(410, { error: { code: 'preview_expired', message: 'expired' } }),
    );
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    panel();
    const learn = await screen.findByRole('button', { name: 'Học thêm từ cuộc này' });

    await user.click(learn);
    await screen.findByRole('dialog', { name: 'Eve gợi ý ghi nhớ' });
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(
      await screen.findByText('Đã đóng, Eve chưa ghi gì. Đoạn này vẫn được tự học như thường sau đó.'),
    ).toBeInTheDocument();
    await waitFor(() => expect(sent.some((s) => s.method === 'DELETE' && s.url.endsWith(`/previews/${PREVIEW}`))).toBe(true));

    await user.click(learn);
    expect(await screen.findByText('Không có gì mới để nhớ.')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(learn);
    const dialog = await screen.findByRole('dialog', { name: 'Eve gợi ý ghi nhớ' });
    for (const name of ['Lab', 'Router']) await user.click(within(dialog).getByRole('checkbox', { name }));
    await user.click(within(dialog).getByRole('button', { name: 'Không nhớ gì từ đoạn này' }));
    expect(await screen.findByText('Danh sách đã hết hạn, bạn bấm Học thêm lại.')).toBeInTheDocument();
    expect(sent.find((s) => s.url.endsWith(`/previews/${PREVIEW}`) && s.method === 'POST')?.body).toEqual({ chosen: [] });
  });

  it('folds long suggestions, ignores a click beside the box, and closes the list on pagehide', async () => {
    setup([], []);
    const long = 'Máy chủ lab chạy Proxmox 9 trên Dell R740, '.repeat(4);
    const shown = preview();
    shown.items = [{ index: 0, title: 'Lab', category: 'profile', content: long, confidence: 0.9 }, ...shown.items.slice(1)];
    api.queue(`POST /api/learning/extract/${'c'.repeat(32)}/preview`, jsonResponse(200, shown));
    api.queue(`DELETE /api/learning/previews/${PREVIEW}`, new Response(null, { status: 204 }));
    api.queue(`POST /api/learning/extract/${'c'.repeat(32)}/preview`, jsonResponse(200, preview()));
    api.queue(
      `POST /api/learning/previews/${PREVIEW}`,
      jsonResponse(200, { conversation_id: 'c'.repeat(32), status: 'unsaved', written: [], candidates: 3,
                           rejected: {}, error: 'vault_error', proposed: [] }),
    );  // prettier-ignore
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    panel();
    await user.click(await screen.findByRole('button', { name: 'Học thêm từ cuộc này' }));
    const dialog = await screen.findByRole('dialog', { name: 'Eve gợi ý ghi nhớ' });

    // L3: a long suggestion starts folded; "Xem đủ" opens it, short ones have no toggle.
    const more = within(dialog).getByRole('button', { name: 'Xem đủ' });
    expect(more).toHaveAttribute('aria-expanded', 'false');
    expect(within(dialog).getByText(long.trim()).className).toContain('lrn-clamp');
    await user.click(more);
    expect(within(dialog).getByRole('button', { name: 'Thu gọn' })).toHaveAttribute('aria-expanded', 'true');
    expect(within(dialog).getByText(long.trim()).className).not.toContain('lrn-clamp');
    expect(within(dialog).getAllByRole('button', { name: /Xem đủ|Thu gọn/ })).toHaveLength(1);

    // F6: a click beside the box does not close it.
    const scrim = document.querySelector('.lrn-modal-scrim');
    expect(scrim).not.toBeNull();
    if (scrim) await user.click(scrim);
    expect(screen.getByRole('dialog')).toBeInTheDocument();

    // F8: closing or reloading the tab closes the list on the server too.
    window.dispatchEvent(new Event('pagehide'));
    await waitFor(() => expect(sent.some((s) => s.method === 'DELETE' && s.url.endsWith(`/previews/${PREVIEW}`))).toBe(true));

    // F1: a choice Eve could not write says so; pressing "Học thêm" again is the retry.
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('button', { name: 'Học thêm từ cuộc này' }));
    const again = await screen.findByRole('dialog', { name: 'Eve gợi ý ghi nhớ' });
    await user.click(within(again).getByRole('button', { name: 'Ghi nhớ 2 mục' }));
    expect(await screen.findByText('Eve chưa ghi được, bạn bấm Học thêm để thử lại.')).toBeInTheDocument();
  });

  it('says project chats are not used for learning', async () => {
    setup([], []);
    panel({ ...chat, project_id: 'p'.repeat(16) } as Conversation);
    expect(screen.getByText('Trò chuyện trong dự án không dùng để tự học.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Học thêm từ cuộc này' })).not.toBeInTheDocument();
    await act(async () => undefined);
    expect(api.fn).not.toHaveBeenCalled();
  });

  it('keeps the side panel quiet when the list cannot load', async () => {
    setup([], []);
    api.queue(`GET /api/learning/memories?conversation_id=${'c'.repeat(32)}`, jsonResponse(500, { error: { code: 'x', message: 'x' } }));
    panel();
    expect(await screen.findByText('Eve chưa nhớ điều gì từ cuộc này.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('link', { name: 'Mở trang Tự học' }));
  });
});

describe('Tự học on a phone (v0.1.29)', () => {
  it('puts the state, its switch and the tabs on top, the help in the menu of the bar', async () => {
    asPhone();
    setup([], [proposal()]);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    setBrain(BRAIN.id);
    render(
      <MemoryRouter initialEntries={['/learning']}>
        <PhoneScreen title="Tự học">
          <LearningPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('switch', { name: /[Tt]ự học/ })).toBeChecked();
    const tabs = within(screen.getByRole('tablist')).getAllByRole('tab');
    expect(tabs.length).toBeGreaterThan(3);
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: 'Thao tác của trang' }));
    await user.click(screen.getByRole('button', { name: 'Giải thích trang này' }));
    expect(screen.getByRole('dialog', { name: /Tự học/ })).toBeInTheDocument();
  });

  it('asks before a proposal is lost that the server refused', async () => {
    asPhone();
    setup([], []);
    api.queue('POST /api/learning/proposals', jsonResponse(400, { error: { code: 'x', message: 'Đường dẫn không hợp lệ' } }));
    const ask = answerConfirm(false);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    setBrain(BRAIN.id);
    render(
      <MemoryRouter initialEntries={['/learning?tab=review']}>
        <PhoneScreen title="Tự học">
          <LearningPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: 'Thao tác của trang' }));
    await user.click(screen.getByRole('button', { name: 'Tạo đề xuất thủ công' }));
    const sheet = within(screen.getByRole('dialog', { name: 'Tạo đề xuất thủ công' }));
    await user.type(sheet.getByRole('textbox', { name: 'Tên đề xuất' }), 'Quy trình đổi trả');
    await user.click(sheet.getByRole('button', { name: 'Tạo đề xuất' }));
    expect(await sheet.findByRole('alert')).toHaveClass('lrn-note-bad');
    await user.keyboard('{Escape}');
    expect(ask).toHaveBeenCalledOnce();
    expect(sheet.getByRole('textbox', { name: 'Tên đề xuất' })).toHaveValue('Quy trình đổi trả');
  });

  it('keeps the memory being corrected when the phone is turned, also when it could not be saved', async () => {
    const turn = asTurningPhone();
    setup([memory()], []);
    api.queue('PUT /api/learning/memories/1', jsonResponse(500, { error: { code: 'x', message: 'Máy chủ bận' } }));
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    setBrain(BRAIN.id);
    render(
      <MemoryRouter initialEntries={['/learning?tab=memories']}>
        <PhoneScreen title="Tự học">
          <LearningPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: /^Winbox/ }));
    const box = () => screen.getByRole('textbox', { name: 'Nội dung' });
    await user.clear(box());
    await user.type(box(), 'Bạn dùng Winbox 4.');
    turn(false);
    turn(true);
    expect(screen.getByRole('dialog', { name: 'Winbox' })).toBeInTheDocument();
    expect(box()).toHaveValue('Bạn dùng Winbox 4.');
    // The save sent at the turn was refused: the sheet drawn since says so.
    expect(await screen.findByText(/Máy chủ bận/)).toBeInTheDocument();
  });
});
