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
import { MessageResonance } from './MessageResonance';
import { AutoSection, GoalsSection, PresentationSection } from './ResonancePanels';

const AUTO_OFF = {
  agent: 'viet-bai',
  auto: false,
  tier: 3,
  interval_minutes: null,
  next_wake_at: null,
  last_wake_at: null,
  last_result: '',
  turns_today: 0,
  daily_cap: 12,
  score: 0,
  checkbacks: [{ id: 4, due_at: '2026-12-06T01:00:00Z', note: 'Hạn nộp thuế', status: 'waiting' }],
};
const GOAL = {
  id: 9,
  agent: 'viet-bai',
  title: 'Viết bài giới thiệu',
  criteria: ['Dưới 500 chữ', 'Có lời kêu gọi'],
  target_path: 'notes/gioi-thieu.md',
  revision: 1,
  status: 'waiting',
  scope: 'pending',
  budget: 6,
  calls_used: 2,
  attempts: 1,
  last_score: 0.5,
  last_reason: 'Thiếu lời kêu gọi',
  deadline: null,
  next_wake_at: null,
  wake_reason: 'new',
  has_draft: true,
  untrusted: false,
  created_at: '2026-12-05T09:00:00Z',
  events: [{ kind: 'created', detail: '', model_called: false, revision: 1, created_at: '2026-12-05T09:00:00Z' }],
};
const LESSON = {
  id: 3,
  agent: 'viet-bai',
  rule: 'compact',
  text: '',
  status: 'proposed',
  evidence: { old: 'Một tin rất dài', new: 'Tin ngắn', reason: 'too_long' },
  created_at: '2026-12-05T09:00:00Z',
};

let fetchApi: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  fetchApi = routedFetch({
    'GET /api/auto/viet-bai': () => jsonResponse(200, AUTO_OFF),
    'POST /api/auto/viet-bai': () => jsonResponse(200, { ...AUTO_OFF, auto: true, next_wake_at: '2026-12-05T10:02:00Z' }),
    'DELETE /api/auto/viet-bai/checkbacks/4': () => jsonResponse(200, { ...AUTO_OFF.checkbacks[0], status: 'cancelled' }),
    'GET /api/goals': () => jsonResponse(200, [GOAL]),
    'POST /api/goals': () => jsonResponse(201, GOAL),
    'POST /api/goals/9/commands': () => jsonResponse(200, { ...GOAL, scope: 'granted', status: 'open' }),
    'GET /api/goals/lessons': () => jsonResponse(200, [LESSON]),
    'POST /api/goals/lessons/3': () => new Response(null, { status: 204 }),
  });
  vi.stubGlobal('fetch', fetchApi.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  setCsrfToken(null);
});

const bodyOf = (method: string, path: string) =>
  fetchApi.fn.mock.calls
    .filter(([url, init]) => String(url).endsWith(path) && (init?.method ?? 'GET') === method)
    .map(([, init]) => JSON.parse(String(init?.body ?? 'null')) as unknown);

describe('Auto and Cộng hưởng', () => {
  it('asks before Auto goes on and sends the confirmation', async () => {
    const ask = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<AutoSection slug="viet-bai" />);
    const user = userEvent.setup();
    const box = await screen.findByRole('checkbox', { name: 'Bật Auto' });
    expect(screen.getByText(/Hạn nộp thuế/)).toBeInTheDocument();
    await user.click(box);
    expect(ask).toHaveBeenCalledTimes(1);
    expect(bodyOf('POST', '/api/auto/viet-bai')).toEqual([]);
    await user.click(box);
    await waitFor(() => expect(bodyOf('POST', '/api/auto/viet-bai')).toEqual([{ on: true, confirm: true }]));
    expect(await screen.findByText('Lần thức tới')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Huỷ mốc' }));
    await waitFor(() => expect(bodyOf('DELETE', '/api/auto/viet-bai/checkbacks/4')).toHaveLength(1));
  });

  it('shows a goal with its buttons and creates one', async () => {
    render(
      <MemoryRouter>
        <GoalsSection slug="viet-bai" />
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    expect(await screen.findByText('Viết bài giới thiệu')).toBeInTheDocument();
    expect(screen.getByText('Chờ chủ')).toBeInTheDocument();
    expect(screen.getByText('Có bản nháp chờ cho phép ghi')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Cho phép ghi' }));
    await waitFor(() => expect(bodyOf('POST', '/api/goals/9/commands')).toEqual([{ action: 'approve_scope' }]));

    await user.click(screen.getByRole('button', { name: 'Giao mục tiêu' }));
    await user.type(screen.getByRole('textbox', { name: 'Mục tiêu' }), 'Tóm tắt tuần');
    await user.type(screen.getByLabelText(/Tiêu chí đạt/), 'Ba ý chính{enter}Có link');
    const allow = screen.getByRole('checkbox', { name: /Cho phép ghi vào/ });
    expect(allow).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Giao' }));
    await waitFor(() =>
      expect(bodyOf('POST', '/api/goals')).toEqual([
        {
          agent: 'viet-bai',
          title: 'Tóm tắt tuần',
          criteria: ['Ba ý chính', 'Có link'],
          target_path: '',
          deadline: null,
          budget: 6,
          allow_write: false,
        },
      ]),
    );
  });

  it('applies a presentation lesson only on the owner click', async () => {
    render(<PresentationSection slug="viet-bai" />);
    const user = userEvent.setup();
    expect(await screen.findByText('Nhắn ngắn gọn hơn')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Áp dụng' }));
    await waitFor(() => expect(bodyOf('POST', '/api/goals/lessons/3')).toEqual([{ action: 'apply' }]));
  });

  it('draws emoji, the Auto choice and the report feedback', async () => {
    const onReact = vi.fn();
    const onFeedback = vi.fn();
    render(
      <MessageResonance
        choices={['❤️', '👍']}
        reaction={{ emoji: '👍', speak: null, auto: true }}
        report
        onReact={onReact}
        onFeedback={onFeedback}
      />,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Bỏ 👍' }));
    expect(onReact).toHaveBeenLastCalledWith(null);
    await user.click(screen.getByRole('button', { name: 'Thả ❤️' }));
    expect(onReact).toHaveBeenLastCalledWith('❤️');
    await user.click(screen.getByRole('button', { name: 'Nên im' }));
    expect(onReact).toHaveBeenLastCalledWith('👍', 'silent');
    await user.click(screen.getByRole('button', { name: 'Chưa ổn' }));
    await user.click(screen.getByRole('button', { name: 'Dài quá' }));
    expect(onFeedback).toHaveBeenLastCalledWith('not_ok', 'too_long');
  });
});
