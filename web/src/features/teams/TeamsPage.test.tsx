// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { Team } from './api';
import { TeamsPage } from './TeamsPage';

const TID = 'a'.repeat(32);

function team(extra: Partial<Team> = {}): Team {
  return {
    id: TID,
    name: 'Marketing',
    purpose: '',
    leader: 'viet-bai',
    status: 'active',
    approval: 'outside',
    level: 1,
    caps: {
      task_turns: null,
      task_steps: null,
      help_depth: null,
      mentions: 3,
      auto_jobs: 5,
      judge_daily: 40,
      volunteer_k: 1,
      react_k: 2,
      judge_off_batch: 1,
    },
    rev: 1,
    members: [
      { slug: 'viet-bai', name: 'Viết bài', role: '', leader: true, missing: false },
      { slug: 'thiet-ke', name: 'Thiết kế', role: '', leader: false, missing: false },
    ],
    jobs_open: 1,
    approvals: 1,
    last_message_id: 2,
    created_at: '2026-12-06T10:00:00Z',
    updated_at: '2026-12-06T10:00:00Z',
    ...extra,
  };
}

let api: ReturnType<typeof routedFetch>;
let count = 1;

beforeEach(async () => {
  count = 1;
  api = routedFetch({
    'GET /api/teams': () =>
      jsonResponse(200, {
        teams: [team()],
        count,
        overload_at: 5,
        cap_ranges: { task_turns: [1, 1000], task_steps: [1, 500], help_depth: [0, 20], mentions: [1, 20], auto_jobs: [0, 50] },
      }),
    [`GET /api/teams/${TID}`]: () => jsonResponse(200, { team: team(), decisions: [] }),
    [`GET /api/teams/${TID}/messages`]: () =>
      jsonResponse(200, {
        messages: [
          { id: 1, author: 'owner', author_name: 'Trưởng nhóm', kind: 'chat', text: 'Viết 3 bài', meta: {}, job_id: null, created_at: '2026-12-06T10:00:00Z' },
          {
            id: 2, author: 'agent:viet-bai', author_name: 'Viết bài', kind: 'proposal', text: 'Đề xuất việc: 3 bài',
            meta: { status: 'open', title: '3 bài', brief: 'Viết 3 bài blog' }, job_id: null, created_at: '2026-12-06T10:01:00Z',
          },
        ],
        pending: [{ agent: 'thiet-ke', name: 'Thiết kế', role: 'member_reply', status: 'running', job_id: null }],
      }),
    [`GET /api/teams/${TID}/reactions`]: () => jsonResponse(200, []),
    [`POST /api/teams/${TID}/messages`]: () =>
      jsonResponse(200, { message: { id: 3 }, job: null, replies: ['viet-bai'], created: true }),
    [`POST /api/teams/${TID}/proposals/2`]: () =>
      jsonResponse(200, {
        id: 2, author: 'agent:viet-bai', author_name: 'Viết bài', kind: 'proposal', text: 'Đề xuất việc: 3 bài',
        meta: { status: 'accepted' }, job_id: 9, created_at: '2026-12-06T10:01:00Z',
      }),
    [`GET /api/teams/${TID}/approvals`]: () =>
      jsonResponse(200, [
        {
          id: 5, job_id: 9, step_id: 3, kind: 'action', title: 'Bán hàng xin chạy 1 hành động ra ngoài', detail: '',
          held_ops: [{ tool: 'send_mail', arguments: { to: 'a@example.com' } }], status: 'pending', note: '',
          decided_by: '', decided_at: null, created_at: '2026-12-06T10:02:00Z',
        },
      ]),
    [`POST /api/teams/${TID}/approvals/5`]: () => jsonResponse(200, { id: 5, status: 'approved' }),
    'GET /api/skills': () =>
      jsonResponse(200, [
        { slug: 'viet-blog', name: 'Viết blog', description: 'Bài blog', group: '', enabled: true, source: 'brain', readonly: false, uses: 0, last_used: null, stale: false },
      ]),
    'GET /api/agents': () =>
      jsonResponse(200, {
        agents: [{ slug: 'viet-bai', name: 'Viết bài', role: 'Viết', skills: [], tags: [] }],
        tags: [],
        core: {},
      }),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

function bodies(key: string) {
  return api.fn.mock.calls
    .filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}`.endsWith(key))
    .map(([, init]) => JSON.parse(String(init?.body ?? 'null')) as Record<string, unknown>);
}

function page(path = '/teams') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <TeamsPage />
    </MemoryRouter>,
  );
}

describe('TeamsPage', () => {
  it('lists teams and opens the chat with typing, proposal and the job switch', async () => {
    const user = userEvent.setup();
    page();
    await user.click(await screen.findByRole('button', { name: /Marketing/ }));
    expect(await screen.findByText('Viết 3 bài')).toBeInTheDocument();
    expect(screen.getByText('Thiết kế đang trả lời')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Tạo việc' }));
    await waitFor(() => expect(bodies(`POST /api/teams/${TID}/proposals/2`)).toEqual([{ accept: true }]));
    expect(await screen.findByText('Đã tạo việc')).toBeInTheDocument();
    await user.click(screen.getByRole('switch'));
    await user.type(screen.getByLabelText('Nhắn cho team'), 'Làm ảnh bìa');
    await user.click(screen.getByRole('button', { name: /Gửi/ }));
    await waitFor(() => expect(bodies(`POST /api/teams/${TID}/messages`)).toHaveLength(1));
    const sent = bodies(`POST /api/teams/${TID}/messages`)[0] ?? {};
    expect(sent.text).toBe('Làm ảnh bìa');
    expect(sent.as_job).toBe(true);
    expect(String(sent.client_msg_id)).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
  });

  it('asks for messages less often once the chat is quiet, and as before when something comes', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let pending: unknown[] = [];
      const old = { id: 1, author: 'owner', author_name: 'Trưởng nhóm', kind: 'chat', text: 'Viết 3 bài', meta: {}, job_id: null, created_at: '2026-12-06T10:00:00Z' };
      const answer = api.fn.getMockImplementation() as typeof fetch;
      api.fn.mockImplementation((url, init) =>
        String(url).includes('/messages?') || String(url).endsWith('/messages')
          ? Promise.resolve(jsonResponse(200, { messages: String(url).includes('after=1') ? [] : [old], pending }))
          : answer(url, init),
      );
      const asked = () => api.fn.mock.calls.filter(([url]) => String(url).includes(`${TID}/messages`)).length;
      const during = async (ms: number) => {
        const before = asked();
        await act(() => vi.advanceTimersByTimeAsync(ms));
        return asked() - before;
      };
      page(`/teams?team=${TID}&tab=chat`);
      await screen.findByText('Viết 3 bài');
      expect(await during(30_000)).toBeGreaterThanOrEqual(9);
      await during(40_000);
      expect(await during(60_000)).toBeLessThanOrEqual(6);
      pending = [{ agent: 'thiet-ke', name: 'Thiết kế', role: 'member_reply', status: 'running', job_id: null }];
      await during(15_000);
      expect(await during(30_000)).toBeGreaterThanOrEqual(9);
    } finally {
      vi.useRealTimers();
    }
  });

  it('lets the owner put an emoji on an assistant message and take it away (v0.1.0, F5)', async () => {
    const owner = { id: 9, message_id: 2, reactor: 'owner', name: 'Trưởng nhóm', value: 'love', emoji: '❤️', source: 'owner' };
    api.queue(`PUT /api/teams/${TID}/messages/2/reaction`, jsonResponse(200, [owner]));
    api.queue(`PUT /api/teams/${TID}/messages/2/reaction`, jsonResponse(200, []));
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=chat`);
    await screen.findByText('Viết 3 bài');
    // Only the assistant's message has the button, not the owner's own.
    expect(screen.getAllByRole('button', { name: 'Thả cảm xúc' })).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: 'Thả cảm xúc' }));
    await user.click(screen.getByRole('button', { name: 'Yêu thích' }));
    await waitFor(() => expect(bodies(`PUT /api/teams/${TID}/messages/2/reaction`)).toEqual([{ emoji: 'love' }]));
    const mine = await screen.findByRole('button', { name: 'Bỏ cảm xúc ❤️' });
    expect(screen.getByTitle('Bạn')).toHaveTextContent('❤️');
    await user.click(mine);
    await waitFor(() => expect(bodies(`PUT /api/teams/${TID}/messages/2/reaction`)).toHaveLength(2));
    expect(bodies(`PUT /api/teams/${TID}/messages/2/reaction`)[1]).toEqual({ emoji: null });
    expect(await screen.findByRole('button', { name: 'Thả cảm xúc' })).toBeInTheDocument();
  });

  it('offers the Brain skills after "/" in the team box', async () => {
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=chat`);
    const box = await screen.findByLabelText('Nhắn cho team');
    await user.type(box, 'Làm theo /viet');
    expect(await screen.findByRole('option', { name: /Viết blog/ })).toBeInTheDocument();
    await user.keyboard('{Enter}');
    expect(box).toHaveValue('Làm theo /viet-blog ');
    expect(bodies(`POST /api/teams/${TID}/messages`)).toHaveLength(0);
  });

  it('sends files with a message through the clip', async () => {
    const extra = routedFetch({
      [`POST /api/teams/${TID}/docs/upload-folder`]: () => jsonResponse(200, { path: `team-files/${TID}` }),
      'POST /api/files/upload': () => jsonResponse(201, { path: `team-files/${TID}/bao-gia.pdf`, commit: 'abc' }),
    });
    const base = api.fn.getMockImplementation();
    if (!base) throw new Error('no fake server');
    api.fn.mockImplementation((input, init) =>
      String(input).includes('/upload') ? extra.fn(input, init) : base(input, init),
    );
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=chat`);
    await screen.findByLabelText('Nhắn cho team');
    await user.upload(screen.getByTestId('team-clip'), new File(['%PDF'], 'bao-gia.pdf', { type: 'application/pdf' }));
    expect(await screen.findByText('bao-gia.pdf')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Gửi/ }));
    await waitFor(() => expect(bodies(`POST /api/teams/${TID}/messages`)).toHaveLength(1));
    const sent = bodies(`POST /api/teams/${TID}/messages`)[0] ?? {};
    expect(sent.attachments).toEqual([`team-files/${TID}/bao-gia.pdf`]);
    expect(sent.text).toBe('');
  });

  it('decides an approval once with a click key', async () => {
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=approvals`);
    expect(await screen.findByText('send_mail')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Yêu cầu sửa' }));
    expect(await screen.findByText('Ghi rõ cần sửa gì.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Duyệt' }));
    await waitFor(() => expect(bodies(`POST /api/teams/${TID}/approvals/5`)).toHaveLength(1));
    const body = bodies(`POST /api/teams/${TID}/approvals/5`)[0] ?? {};
    expect(body.action).toBe('approve');
    expect(String(body.key)).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
  });

  it('lists team documents, uploads into the team folder and attaches a link', async () => {
    const docs = {
      docs: [
        {
          id: 1, kind: 'file', name: 'brief.pdf', path: `team-files/${TID}/brief.pdf`, url: '', chars: 1200,
          truncated: false, untrusted: true, added_by: 'owner', added_at: '2026-12-07T01:00:00Z',
        },
      ],
      folder: 'du-an/marketing',
      upload_folder: `team-files/${TID}`,
      max_docs: 50,
    };
    const extra = routedFetch({
      [`GET /api/teams/${TID}/docs`]: () => jsonResponse(200, docs),
      [`POST /api/teams/${TID}/docs`]: () => jsonResponse(201, { ...docs.docs[0], id: 2 }),
      [`POST /api/teams/${TID}/docs/upload-folder`]: () => jsonResponse(200, { path: `team-files/${TID}` }),
      [`GET /api/teams/${TID}/assets`]: () =>
        jsonResponse(200, {
          files: [{ kind: 'file', name: 'Báo cáo Q1', path: 'bao-cao/q1.md', url: '', exists: true, message_id: 4, at: '2026-12-07T01:00:00Z' }],
          links: [{ kind: 'link', name: 'https://example.net/x', path: '', url: 'https://example.net/x', exists: true, message_id: 4, at: '2026-12-07T01:00:00Z' }],
        }),
      'POST /api/files/upload': () => jsonResponse(201, { path: `team-files/${TID}/ke-hoach.md`, commit: 'abc' }),
    });
    const base = api.fn.getMockImplementation();
    if (!base) throw new Error('no fake server');
    api.fn.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${String(input).split('?')[0]}`;
      return key.includes('/docs') || key.includes('/assets') || key.includes('/files/upload')
        ? extra.fn(input, init)
        : base(input, init);
    });
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=docs`);
    expect(await screen.findByText('brief.pdf')).toBeInTheDocument();
    expect(screen.getByText('nguồn ngoài')).toBeInTheDocument();
    expect(screen.getByText('du-an/marketing')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Báo cáo Q1' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'https://example.net/x' })).toHaveAttribute('href', 'https://example.net/x');

    await user.upload(screen.getByTestId('team-doc-upload'), new File(['# Kế hoạch'], 'ke-hoach.md', { type: 'text/markdown' }));
    await waitFor(() =>
      expect(extra.fn.mock.calls.some(([url]) => String(url).includes(`folder=${encodeURIComponent(`team-files/${TID}`)}`))).toBe(true),
    );
    await waitFor(() => expect(bodies(`POST /api/teams/${TID}/docs`)).toContainEqual({ path: `team-files/${TID}/ke-hoach.md` }));

    await user.type(screen.getByLabelText('https://…'), 'https://example.com/a');
    await user.type(screen.getByLabelText('Tên link (tuỳ chọn)'), 'Trang A');
    await user.click(screen.getByRole('button', { name: 'Gắn link' }));
    await waitFor(() =>
      expect(bodies(`POST /api/teams/${TID}/docs`)).toContainEqual({ url: 'https://example.com/a', name: 'Trang A' }),
    );
  });

  it('warns about overload when creating the fifth team', async () => {
    count = 4;
    const user = userEvent.setup();
    page();
    await user.click(await screen.findByRole('button', { name: /Tạo team/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Đang có 4 team');
  });

  it('shows emoji, the speaking-up badge, the silence link and the goal card in the chat', async () => {
    const extra = routedFetch({
      [`GET /api/teams/${TID}/messages`]: () =>
        jsonResponse(200, {
          messages: [
            {
              id: 1, author: 'owner', author_name: 'Trưởng nhóm', kind: 'chat', text: '@Thiết kế sao không trả lời?',
              meta: { judge_hint: { decision: 7, agent: 'thiet-ke', name: 'Thiết kế', code: 'below_threshold' } },
              job_id: null, created_at: '2026-12-07T01:00:00Z',
            },
            {
              id: 2, author: 'agent:thiet-ke', author_name: 'Thiết kế', kind: 'chat', text: 'Mình góp ý bìa',
              meta: { volunteer: 7, judge_kind: 'message' }, job_id: null, created_at: '2026-12-07T01:01:00Z',
            },
            {
              id: 3, author: 'system', author_name: '', kind: 'opportunity', text: 'Cơ hội',
              meta: {
                opportunity: {
                  id: 'abcdef0123456789', kind: 'job_failed', source: 'kanban', ref: 'kanban', reason: 'Việc "Gửi báo giá" lỗi',
                  benefit: 'Không trễ báo giá', evidence: ['card 12 failed'], status: 'proposed', job_id: null,
                },
              },
              job_id: null, created_at: '2026-12-07T01:02:00Z',
            },
          ],
          pending: [{ agent: '', name: '', role: 'judge', status: 'running', job_id: null }],
        }),
      [`GET /api/teams/${TID}/reactions`]: () =>
        jsonResponse(200, [
          { id: 1, message_id: 1, reactor: 'agent:viet-bai', name: 'Viết bài', value: 'like', emoji: '👍', source: 'judge' },
          { id: 2, message_id: 1, reactor: 'agent:thiet-ke', name: 'Thiết kế', value: 'like', emoji: '👍', source: 'op' },
        ]),
      [`POST /api/teams/${TID}/opportunities/abcdef0123456789`]: () =>
        jsonResponse(200, { id: 'abcdef0123456789', status: 'enqueued', job_id: 12 }),
      [`GET /api/teams/${TID}/judge`]: () => jsonResponse(200, { members: [], decisions: [] }),
    });
    const base = api.fn.getMockImplementation();
    if (!base) throw new Error('no fake server');
    api.fn.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${String(input).split('?')[0]}`;
      return /^GET .*\/(messages|reactions|judge)$|\/opportunities\//.test(key) ? extra.fn(input, init) : base(input, init);
    });
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=chat`);
    expect(await screen.findByText('Mình góp ý bìa')).toBeInTheDocument();
    expect(screen.getByText('tự lên tiếng')).toBeInTheDocument();
    expect(screen.getByText('Đang xét ai nên lên tiếng')).toBeInTheDocument();
    expect(await screen.findByText('👍')).toBeInTheDocument();
    expect(screen.getByText('2')).toBeInTheDocument();
    expect(screen.getByText('Việc "Gửi báo giá" lỗi')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Tạo việc' }));
    await waitFor(() => expect(bodies(`POST /api/teams/${TID}/opportunities/abcdef0123456789`)).toEqual([{ accept: true }]));
    expect(await screen.findByText(/Đã tạo việc · Việc #12/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Xem vì sao Thiết kế im lặng' }));
    await waitFor(() =>
      expect(api.fn.mock.calls.some(([url]) => String(url).endsWith(`/api/teams/${TID}/judge?agent=thiet-ke`))).toBe(true),
    );
  });

  it('has words for every code of a judge decision', () => {
    // The codes server/eve/teams/judge.py and runner.py store.
    const codes = [
      'no_signal', 'batch_full', 'judge_cap', 'below_threshold', 'rejudge_limit', 'model_silent', 'k_zero', 'not_selected',
      'react_only', 'policy_error', 'bad_json', 'timeout', 'model_unavailable', 'code_only', 'wait_expired', 'depth_limit',
      'loop', 'not_member', 'turn_blocked',
    ];
    for (const lng of ['vi', 'en'])
      expect(codes.filter((code) => !i18n.exists(`teams.judge.code.${code}`, { lng, fallbackLng: [] }))).toEqual([]);
  });

  it('sets eagerness and rates a judge decision', async () => {
    const decision = {
      id: 7, agent: 'thiet-ke', name: 'Thiết kế', message_id: 1, root_id: 1, kind: 'message', verdict: 'silent',
      score: 0.4, threshold: 0.6, reason: 'Không liên quan', code: 'below_threshold', volunteer: false, reply_id: null,
      ask_clarify: '', react: '', react_note: '', features: {}, excerpt: 'Viết 3 bài', label: '', label_effect: '',
      created_at: '2026-12-07T01:00:00Z',
    };
    const extra = routedFetch({
      [`GET /api/teams/${TID}/judge`]: () =>
        jsonResponse(200, {
          members: [{ agent: 'thiet-ke', name: 'Thiết kế', eagerness: 'medium', offset: 0, threshold: 0.6, resonance: false }],
          decisions: [decision],
        }),
      [`PUT /api/teams/${TID}/judge/members/thiet-ke`]: () => jsonResponse(200, { agent: 'thiet-ke', eagerness: 'high' }),
      [`POST /api/teams/${TID}/judge/decisions/7/label`]: () =>
        jsonResponse(200, { ...decision, label: 'should_speak', label_effect: 'stored_only' }),
    });
    const base = api.fn.getMockImplementation();
    if (!base) throw new Error('no fake server');
    api.fn.mockImplementation((input, init) => (String(input).includes('/judge') ? extra.fn(input, init) : base(input, init)));
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=judge`);
    expect(await screen.findByText('điểm dưới ngưỡng · Không liên quan')).toBeInTheDocument();
    expect(screen.getByText('Đánh giá chỉ được lưu (Auto của trợ lý đang tắt)')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Độ hăng hái'), 'high');
    await waitFor(() => expect(bodies(`PUT /api/teams/${TID}/judge/members/thiet-ke`)).toEqual([{ eagerness: 'high' }]));
    await user.click(screen.getByRole('button', { name: 'Lẽ ra nên nói' }));
    await waitFor(() =>
      expect(bodies(`POST /api/teams/${TID}/judge/decisions/7/label`)).toEqual([{ label: 'should_speak' }]),
    );
  });

  it('saves a department goal and turns it on', async () => {
    const mandate = {
      team_id: TID, version: 1, status: 'off', outcome: 'Giữ bảng việc không lỗi', metrics: [], sources: ['kanban'], scope: '',
      budget: { observe_per_day: 48, jobs_per_day: 3 }, cadence_min: 60,
      autonomy: { act: [], approve: ['job_failed'], propose: ['file_changed', 'test_failing', 'connection_down'] },
      stop: {}, updated_by: 'owner', updated_at: '2026-12-07T01:00:00Z', observed_at: null,
    };
    const extra = routedFetch({
      [`GET /api/teams/${TID}/mandate`]: () =>
        jsonResponse(200, { mandate: null, opportunities: [], observations: [], versions: [] }),
      [`PUT /api/teams/${TID}/mandate`]: () =>
        jsonResponse(200, { mandate, opportunities: [], observations: [], versions: [] }),
      [`POST /api/teams/${TID}/mandate/status`]: () =>
        jsonResponse(200, { mandate: { ...mandate, status: 'active' }, opportunities: [], observations: [], versions: [] }),
    });
    const base = api.fn.getMockImplementation();
    if (!base) throw new Error('no fake server');
    api.fn.mockImplementation((input, init) => (String(input).includes('/mandate') ? extra.fn(input, init) : base(input, init)));
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=goal`);
    expect(await screen.findByText('Team chưa có mục tiêu.')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Mục tiêu'), 'Giữ bảng việc không lỗi');
    await user.type(screen.getByLabelText('Nguồn được giao (mỗi dòng một nguồn)'), 'kanban');
    await user.selectOptions(screen.getByLabelText('Việc trên bảng bị lỗi'), 'approve');
    await user.click(screen.getByRole('button', { name: /Lưu mục tiêu/ }));
    await waitFor(() => expect(bodies(`PUT /api/teams/${TID}/mandate`)).toHaveLength(1));
    const sent = bodies(`PUT /api/teams/${TID}/mandate`)[0] ?? {};
    expect(sent.sources).toEqual(['kanban']);
    expect(sent.autonomy).toEqual({ act: [], approve: ['job_failed'], propose: ['file_changed', 'test_failing', 'connection_down'] });
    expect(sent.stop).toEqual({ max_open_jobs: null });
    await user.click(await screen.findByRole('button', { name: 'Bật' }));
    await waitFor(() => expect(bodies(`POST /api/teams/${TID}/mandate/status`)).toEqual([{ status: 'active' }]));
    expect(await screen.findByText('Đang chạy')).toBeInTheDocument();
  });

  it('decides an acceptance card in the chat with the checked round and a click key', async () => {
    const extra = routedFetch({
      [`GET /api/teams/${TID}/messages`]: () =>
        jsonResponse(200, {
          messages: [
            {
              id: 4, author: 'system', author_name: '', kind: 'system', text: 'Nghiệm thu chờ Trưởng nhóm xác nhận:\n- bai.md: chưa rõ',
              meta: { acceptance: { job: 9, revision: 2, round: 3, decided: '' } }, job_id: 9, created_at: '2026-12-07T02:00:00Z',
            },
          ],
          pending: [],
        }),
      [`POST /api/teams/${TID}/jobs/9/acceptance/decide`]: () => jsonResponse(200, { acceptance: null }),
    });
    const base = api.fn.getMockImplementation();
    if (!base) throw new Error('no fake server');
    api.fn.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${String(input).split('?')[0]}`;
      return /^GET .*\/messages$|\/acceptance\/decide$/.test(key) ? extra.fn(input, init) : base(input, init);
    });
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=chat`);
    await user.click(await screen.findByRole('button', { name: 'Chưa đạt' }));
    expect(await screen.findByText('Ghi rõ điều cần sửa.')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Điều cần sửa (bắt buộc khi chưa đạt)'), 'Thêm bảng giá');
    await user.click(screen.getByRole('button', { name: 'Chưa đạt' }));
    expect(await screen.findByText('Đã trả lại để sửa')).toBeInTheDocument();
    const [body] = bodies(`POST /api/teams/${TID}/jobs/9/acceptance/decide`);
    expect(body).toMatchObject({ decision: 'reject', note: 'Thêm bảng giá', revision: 2, round: 3 });
    expect(body?.contract_version).toBeUndefined();
    expect(String(body?.decision_key)).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
  });

  it('sets acceptance criteria on a job', async () => {
    const job = {
      id: 9, team_id: TID, title: 'Viết bài', brief: 'Viết bài giới thiệu', status: 'running', blocked: '', blocked_note: '',
      prio: 0, rev: 1, opened_by: 'owner', result: '', caps: {}, turns: 1, steps: 1,
      created_at: '2026-12-07T02:00:00Z', updated_at: '2026-12-07T02:00:00Z', finished_at: null, step_list: [], approval_list: [],
    };
    let saved: unknown = null;
    const extra = routedFetch({
      [`GET /api/teams/${TID}/jobs`]: () => jsonResponse(200, [job]),
      [`GET /api/teams/${TID}/jobs/9`]: () => jsonResponse(200, job),
      [`GET /api/teams/${TID}/jobs/9/acceptance`]: () => jsonResponse(200, { acceptance: saved }),
      [`PUT /api/teams/${TID}/jobs/9/acceptance`]: () => {
        saved = {
          job_id: 9, criteria: [{ kind: 'command_ok', label: '', command: 'python3 kiem.py bai.md' }], fix_rounds: 1,
          rounds_used: 0, status: 'pending', revision: 0, job_rev: 1, round: 0, confirmed_by: '', confirmed_at: null,
          set_by: 'trung', set_at: '2026-12-07T02:01:00Z', last: [], history: [], stale: [], waiting: false, editable: true,
          origin: 'owner', template_version: null, contract_version: 1, contract_hash: 'h', expected_outputs: [], source_refs: [],
          manifest_hash: 'm', completion_valid: false, verification: 'pending',
        };
        return jsonResponse(200, { acceptance: saved });
      },
    });
    const base = api.fn.getMockImplementation();
    if (!base) throw new Error('no fake server');
    api.fn.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${String(input).split('?')[0]}`;
      return /\/jobs/.test(key) ? extra.fn(input, init) : base(input, init);
    });
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=jobs`);
    await user.click(await screen.findByRole('button', { name: 'Viết bài' }));
    expect(await screen.findByText('Việc này chưa có tiêu chí nghiệm thu: team xong là xong.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Thêm tiêu chí' }));
    await user.selectOptions(screen.getByRole('combobox', { name: 'Nghiệm thu' }), 'command_ok');
    await user.type(screen.getByLabelText('Lệnh, ví dụ python3 kiem-tra.py bao-cao/ket-qua.md'), 'python3 kiem.py bai.md');
    const rounds = screen.getByLabelText('Số vòng sửa khi chưa đạt');
    await user.clear(rounds);
    await user.type(rounds, '1');
    await user.click(screen.getByRole('button', { name: 'Lưu tiêu chí' }));
    expect(await screen.findByText('Đã lưu tiêu chí.')).toBeInTheDocument();
    expect(bodies(`PUT /api/teams/${TID}/jobs/9/acceptance`)).toEqual([
      { criteria: [{ kind: 'command_ok', label: '', command: 'python3 kiem.py bai.md' }], fix_rounds: 1 },
    ]);
    expect(screen.getByText('python3 kiem.py bai.md')).toBeInTheDocument();
  });

  it('turns the team quality policy on only after the limit choice, and saves a template version', async () => {
    const usage = {
      attempts: 0, requests: 0, tokens_in: 0, tokens_out: 0, roles: {}, coverage: { status: 'partial' }, reference_usd: null,
      money: { reported_usd: null, estimated_usd: null, subscription_equivalent_usd: null },
    };
    let quality = {
      policy: {
        enabled: false, cost_behavior: 'observe_only', limit_migration: 'retain', reference_usd: null as number | null,
        limit_migration_selected: false, limit_migrated_at: null as string | null, explicit_caps: [] as string[],
      },
      template: null as unknown,
      usage,
    };
    const extra = routedFetch({
      [`GET /api/teams/${TID}/quality`]: () => jsonResponse(200, quality),
      [`PUT /api/teams/${TID}/quality-policy`]: () => {
        quality = {
          ...quality,
          policy: { ...quality.policy, enabled: true, limit_migration: 'observe', limit_migration_selected: true, reference_usd: 3 },
        };
        return jsonResponse(200, quality);
      },
      [`PUT /api/teams/${TID}/acceptance-template`]: () => {
        quality = {
          ...quality,
          template: {
            version: 1, criteria: [{ kind: 'owner_confirm', label: '', target: 'message' }], fix_rounds: 2,
            expected_outputs: [], source_refs: [], created_at: '2026-12-07T02:00:00Z', actor: 'trung',
          },
        };
        return jsonResponse(200, quality);
      },
    });
    const base = api.fn.getMockImplementation();
    if (!base) throw new Error('no fake server');
    api.fn.mockImplementation((input, init) =>
      /\/quality|\/acceptance-template/.test(String(input)) ? extra.fn(input, init) : base(input, init),
    );
    const user = userEvent.setup();
    page(`/teams?team=${TID}&tab=chat`);
    await user.click(await screen.findByRole('button', { name: 'Cài đặt Team' }));
    await user.click(await screen.findByLabelText('Nghiệm thu mặc định'));
    await user.click(screen.getByRole('button', { name: 'Lưu chính sách' }));
    expect(await screen.findByText('Chọn cách áp dụng giới hạn lượt và nhập mức tham khảo hợp lệ.')).toBeInTheDocument();
    expect(bodies(`PUT /api/teams/${TID}/quality-policy`)).toEqual([]);
    await user.selectOptions(screen.getByLabelText('Giới hạn lượt hiện có'), 'observe');
    await user.type(screen.getByLabelText('Mức tham khảo USD (tuỳ chọn)'), '3');
    await user.click(screen.getByRole('button', { name: 'Lưu chính sách' }));
    expect(await screen.findByText('Đã lưu chính sách chất lượng.')).toBeInTheDocument();
    expect(bodies(`PUT /api/teams/${TID}/quality-policy`)).toEqual([
      { enabled: true, reference_usd: 3, limit_migration: 'observe' },
    ]);
    await user.click(screen.getByText('Mẫu nghiệm thu của team'));
    await user.click(screen.getByRole('button', { name: 'Sửa mẫu' }));
    await user.click(screen.getByRole('button', { name: 'Lưu mẫu' }));
    expect(await screen.findByText('Đã lưu bản mới của mẫu. Việc đã có tiêu chí giữ nguyên bản cũ.')).toBeInTheDocument();
    expect(bodies(`PUT /api/teams/${TID}/acceptance-template`)).toEqual([
      { expected_version: 0, criteria: [{ kind: 'owner_confirm', label: '' }], fix_rounds: 2, expected_outputs: [], source_refs: [] },
    ]);
  });
});

describe('Team on a phone (v0.1.29)', () => {
  it('lists teams as rows; a team opens over the list and the arrow comes back', async () => {
    asPhone();
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/teams']}>
        <PhoneScreen title="Team">
          <TeamsPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const row = await screen.findByRole('button', { name: /^Marketing/ });
    expect(row).toHaveTextContent('2 thành viên');
    await user.click(row);
    expect(await screen.findByText('Viết 3 bài')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Marketing.*thành viên/ })).not.toBeInTheDocument();
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: 'Danh sách team' }));
    expect(await screen.findByRole('button', { name: /^Marketing/ })).toBeInTheDocument();
  });
});
