// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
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
    caps: { task_turns: null, task_steps: null, help_depth: null, mentions: 3 },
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
        cap_ranges: { task_turns: [1, 1000], task_steps: [1, 500], help_depth: [0, 20], mentions: [1, 20] },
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

  it('warns about overload when creating the fifth team', async () => {
    count = 4;
    const user = userEvent.setup();
    page();
    await user.click(await screen.findByRole('button', { name: /Tạo team/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Đang có 4 team');
  });
});
