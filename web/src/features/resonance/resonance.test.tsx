// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import { GOALS_CHANGED, pursueMessage } from './api';
import { MessageResonance } from './MessageResonance';
import { PursueMessage } from './PursueMessage';
import { AutoSection, GoalsSection, MethodSection, PresentationSection, ReviewerSection } from './ResonancePanels';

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
  checkbacks: [
    {
      id: 4,
      due_at: '2026-12-06T01:00:00Z',
      note: 'Hạn nộp thuế',
      status: 'waiting',
    },
  ],
};
const GOAL = {
  id: 9,
  agent: 'viet-bai',
  title: 'Viết bài giới thiệu',
  criteria: [
    { id: 'c1', description: 'Dưới 500 chữ', evaluator: 'human_confirmation', params: {} },
    {
      id: 'c2',
      description: 'Có lời kêu gọi',
      evaluator: 'artifact_contract',
      params: { must_contain: ['Đăng ký'] },
    },
  ],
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
  events: [
    {
      kind: 'created',
      detail: '',
      model_called: false,
      revision: 1,
      created_at: '2026-12-05T09:00:00Z',
    },
  ],
  frame: {
    understanding: 'Bài giới thiệu ngắn cho trang chủ',
    relevant_quote: '',
    horizon: { kind: 'review', from_user: false, quote: '', reason: '' },
    stage: 'delivery',
    mode: 'achieve',
    assumptions: ['Viết cho khách mới'],
    constraints: [],
    targets: [],
    open_questions: [],
  },
  guards: [
    {
      id: 'gd1',
      description: 'Bảng giá còn nguyên',
      evaluator: 'artifact_contract',
      params: { path: 'gia/bang.md' },
    },
  ],
  guard_state: {},
  block_reason: 'scope',
  health: '',
  accepted_sha: '',
  reviewer: '',
  team: '',
  maker_used: 0,
  reviewer_used: 0,
  review_rounds: 0,
  review_verdict: '',
  review_fixes: '',
  method: 'work.checklist.v1',
  method_label: 'Rà đủ ý trước khi trả',
  held_calls: 0,
  confirmations: {},
  submissions: [
    {
      id: 'sub_0123456789abcdef',
      revision: 1,
      sha256: 'x',
      size: 10,
      source: 'background',
      status: 'awaiting_scope',
      created_at: '2026-12-05T09:05:00Z',
    },
  ],
  trial: null,
};
const CONFIRM_GOAL = {
  ...GOAL,
  id: 10,
  title: 'Thư cảm ơn',
  status: 'waiting',
  scope: 'none',
  target_path: '',
  block_reason: 'confirm',
  frame: { ...GOAL.frame, understanding: 'Thư cảm ơn', assumptions: [] },
  has_draft: false,
  last_reason: '',
  guards: [],
  submissions: [],
  method: 'work.v1',
  method_label: 'Cách làm mặc định',
  criteria: [
    {
      id: 'c1',
      description: 'Giọng thân thiện',
      evaluator: 'human_confirmation',
      params: {},
    },
  ],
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
    'POST /api/auto/viet-bai': () =>
      jsonResponse(200, {
        ...AUTO_OFF,
        auto: true,
        next_wake_at: '2026-12-05T10:02:00Z',
      }),
    'DELETE /api/auto/viet-bai/checkbacks/4': () => jsonResponse(200, { ...AUTO_OFF.checkbacks[0], status: 'cancelled' }),
    'GET /api/goals': () => jsonResponse(200, [GOAL, CONFIRM_GOAL]),
    'GET /api/goals/9/drafts/sub_0123456789abcdef': () =>
      jsonResponse(200, {
        ...GOAL.submissions[0],
        goal_id: 9,
        text: 'Bản nháp giới thiệu',
      }),
    'POST /api/goals/10/commands': () => jsonResponse(200, { ...CONFIRM_GOAL, status: 'succeeded' }),
    'GET /api/goals/reviewer/viet-bai': () => jsonResponse(200, { agent: 'viet-bai', reviewer: '' }),
    'PUT /api/goals/reviewer/viet-bai': () => jsonResponse(200, { agent: 'viet-bai', reviewer: 'bien-tap' }),
    'GET /api/goals/methods': () =>
      jsonResponse(200, [
        {
          id: 1,
          revision: 2,
          from_method: 'work.v1',
          to_method: 'work.checklist.v1',
          to_label: 'Rà đủ ý trước khi trả',
          status: 'won',
          reason: '',
          results: [],
          calls: 4,
        },
      ]),
    'POST /api/goals': () => jsonResponse(201, GOAL),
    'POST /api/goals/9/commands': () => jsonResponse(200, { ...GOAL, scope: 'granted', status: 'open' }),
    'GET /api/goals/lessons': () => jsonResponse(200, [LESSON]),
    'POST /api/goals/lessons/3': () => new Response(null, { status: 204 }),
    'POST /api/goal-requests': () => jsonResponse(200, { goal: { ...GOAL, source_message_id: 41 }, created: true }),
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
    const ask = answerConfirm(false, true);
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
    expect(screen.getAllByText('Chờ chủ')).toHaveLength(2);
    expect(screen.getByText('Có bản nháp chờ cho phép ghi')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Cho phép ghi' }));
    await waitFor(() => expect(bodyOf('POST', '/api/goals/9/commands')).toEqual([{ action: 'approve_scope' }]));

    // Frame, guard, method and the draft preview.
    expect(screen.getByText('Bài giới thiệu ngắn cho trang chủ')).toBeInTheDocument();
    expect(screen.getByText('Viết cho khách mới')).toBeInTheDocument();
    expect(screen.getByText(/Bảng giá còn nguyên/)).toBeInTheDocument();
    expect(screen.getByText('Cách làm: Rà đủ ý trước khi trả')).toBeInTheDocument();
    await user.click(screen.getByText('Sản phẩm đã nộp (1)'));
    await user.click(screen.getByRole('button', { name: 'Xem trước' }));
    expect(await screen.findByText('Bản nháp giới thiệu')).toBeInTheDocument();
    // The owner confirms a criterion only the owner can judge.
    expect(screen.getByText('Chờ chủ xác nhận tiêu chí')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Đạt' }));
    await waitFor(() => expect(bodyOf('POST', '/api/goals/10/commands')).toEqual([{ action: 'confirm', criterion: 'c1', verdict: 'met' }]));
    // Going back to the old method asks first.
    answerConfirm(true);
    await user.click(screen.getByRole('button', { name: 'Quay lại cách cũ' }));
    await waitFor(() =>
      expect(bodyOf('POST', '/api/goals/9/commands')).toContainEqual({
        action: 'revert_method',
      }),
    );

    await user.click(screen.getByRole('button', { name: 'Giao mục tiêu' }));
    await user.type(screen.getByRole('textbox', { name: 'Mục tiêu' }), 'Tóm tắt tuần');
    await user.type(screen.getByRole('textbox', { name: 'Tiêu chí 1' }), 'Ba ý chính');
    await user.click(screen.getByRole('button', { name: 'Thêm tiêu chí' }));
    await user.type(screen.getByRole('textbox', { name: 'Tiêu chí 2' }), 'Có link');
    const second = screen.getAllByRole('combobox', { name: 'Ai kiểm' })[1];
    if (!second) throw new Error('missing criterion row');
    await user.selectOptions(second, 'artifact_contract');
    await user.type(screen.getByRole('textbox', { name: /Phải có các cụm từ/ }), 'http, Nguồn');
    const allow = screen.getByRole('checkbox', { name: /Cho phép ghi vào/ });
    expect(allow).toBeDisabled();
    // A deadline that has passed is said at once and nothing is sent (QA3-17).
    const due = screen.getByLabelText('Hạn (không bắt buộc)');
    fireEvent.change(due, { target: { value: '2020-01-01T08:00' } });
    await user.click(screen.getByRole('button', { name: 'Giao' }));
    expect(await screen.findByText(/Hạn đã qua/)).toBeInTheDocument();
    expect(bodyOf('POST', '/api/goals')).toEqual([]);
    fireEvent.change(due, { target: { value: '' } });
    await user.click(screen.getByRole('button', { name: 'Giao' }));
    await waitFor(() =>
      expect(bodyOf('POST', '/api/goals')).toEqual([
        {
          agent: 'viet-bai',
          title: 'Tóm tắt tuần',
          criteria: [
            { description: 'Ba ý chính', evaluator: 'human_confirmation' },
            {
              description: 'Có link',
              evaluator: 'artifact_contract',
              params: { must_contain: ['http', 'Nguồn'] },
            },
          ],
          target_path: '',
          deadline: null,
          budget: 6,
          allow_write: false,
        },
      ]),
    );
  });

  it('picks a reviewer and lists the methods tried', async () => {
    render(
      <>
        <ReviewerSection
          slug="viet-bai"
          candidates={[
            { slug: 'viet-bai', name: 'Viết bài' },
            { slug: 'bien-tap', name: 'Biên tập' },
          ]}
        />
        <MethodSection slug="viet-bai" />
      </>,
    );
    const user = userEvent.setup();
    const select = await screen.findByRole('combobox', {
      name: 'Trợ lý review',
    });
    expect(screen.queryByRole('option', { name: 'Viết bài' })).toBeNull();
    await user.selectOptions(select, 'bien-tap');
    await waitFor(() => expect(bodyOf('PUT', '/api/goals/reviewer/viet-bai')).toEqual([{ reviewer: 'bien-tap' }]));
    expect(await screen.findByText('tốt hơn, đã áp dụng')).toBeInTheDocument();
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

  it('pursues a message once and says where the goal is', async () => {
    let made: { id: number; title: string } | null = null;
    const onPursue = vi.fn(() => pursueMessage('a'.repeat(32), 41).then((r) => ((made = r.goal), r.goal)));
    const { rerender } = render(<PursueMessage onPursue={onPursue} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Theo đuổi tin này' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã lập mục tiêu «Viết bài giới thiệu»');
    expect(bodyOf('POST', '/api/goal-requests')).toEqual([{ conversation_id: 'a'.repeat(32), message_id: 41 }]);
    expect(made).not.toBeNull();
    expect(screen.getByRole('button', { name: 'Đã theo đuổi' })).toBeDisabled();
    rerender(<PursueMessage goalId={9} onPursue={onPursue} />);
    expect(onPursue).toHaveBeenCalledTimes(1);
  });

  it('reloads the goal list when a goal is set from the chat', async () => {
    render(
      <MemoryRouter>
        <GoalsSection slug="viet-bai" />
      </MemoryRouter>,
    );
    await screen.findByText('Viết bài giới thiệu');
    const before = fetchApi.fn.mock.calls.filter(([url]) => String(url).includes('/api/goals?agent=viet-bai')).length;
    window.dispatchEvent(new Event(GOALS_CHANGED));
    await waitFor(() =>
      expect(fetchApi.fn.mock.calls.filter(([url]) => String(url).includes('/api/goals?agent=viet-bai')).length).toBe(
        before + 1,
      ),
    );
  });
});
