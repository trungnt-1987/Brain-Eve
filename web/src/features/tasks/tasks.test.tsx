// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Nhiệm vụ page (M9 PR6, round 10): filters, list view, the card drawer, "Hoàn tác", the
// "Eve làm" tab and its "..." menu, "Tạo việc" in a chat and "Công việc liên quan".
import { act, fireEvent, render, renderHook, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import { MessageView } from '../../chat/MessageView';
import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch, withoutBrainPrefix } from '../../test-utils';
import { setConfirmHandler } from '../../ui/confirm';
import { noteStep } from '../../ui/layers';
import './i18n';
import * as dates from './dates';
import { RelatedTasks } from './RelatedTasks';
import { TasksPage } from './TasksPage';
import { inNote, UNDO_MS, useUndo } from './UndoToasts';

const CARD = {
  id: 'k1',
  title: 'Cấu hình VLAN',
  description: 'Chia VLAN 10 và 20',
  column: 'backlog',
  position: 0,
  priority: 'normal',
  labels: [],
  due_at: '2026-11-01T00:00:00Z',
  due_all_day: true,
  remind_minutes: null,
  subtasks: [],
  assignee: 'me',
  eve_state: null,
  link_count: 0,
  source: 'web',
  version: 1,
  completed_at: null,
  project_id: null,
  created_at: '2026-10-30T00:00:00Z',
  updated_at: '2026-10-30T00:00:00Z',
};

const JOB = {
  id: 'j1',
  name: 'Kiểm tra backup',
  schedule_kind: 'cron',
  cron: '0 8 * * 1',
  run_at: null,
  interval_minutes: null,
  timezone: 'Asia/Ho_Chi_Minh',
  action: 'remind',
  payload: 'Xem Active Backup',
  provider: null,
  enabled: true,
  next_run_at: '2026-11-30T01:00:00Z',
  last_run_at: null,
  last_status: null,
  last_error: null,
  run_count: 0,
  card_id: null,
  skip_until: null,
  running: false,
  project_id: null,
  created_at: '2026-11-18T00:00:00Z',
};

const CARD_JOB = { ...JOB, id: 'j2', name: 'Eve làm: Cấu hình VLAN', action: 'prompt', card_id: 'k1', cron: null, schedule_kind: 'once', run_at: '2026-11-28T01:00:00Z' };

let api: ReturnType<typeof routedFetch>;

function callsTo(key: string): number[] {
  return api.fn.mock.calls
    .map((c, i) => [`${c[1]?.method ?? 'GET'} ${withoutBrainPrefix(String(c[0])).split('?')[0]}`, i] as const)
    .filter(([k]) => k === key)
    .map(([, i]) => i);
}

function bodyOf(call: number): unknown {
  const init = api.fn.mock.calls[call]?.[1];
  return init?.body ? JSON.parse(String(init.body)) : undefined;
}

function urlOf(call: number): string {
  return withoutBrainPrefix(String(api.fn.mock.calls[call]?.[0]));
}

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/tasks" element={<TasksPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

/** The page under the top bar of a phone. */
function renderPhone(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <PhoneScreen title="Nhiệm vụ">
        <Routes>
          <Route path="/tasks" element={<TasksPage />} />
        </Routes>
      </PhoneScreen>
    </MemoryRouter>,
  );
}

beforeEach(async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date('2026-11-27T03:00:00Z'));
  api = routedFetch({
    'GET /api/kanban': () => jsonResponse(200, { backlog: [CARD], todo: [], doing: [], done: [] }),
    'GET /api/kanban/done': () => jsonResponse(200, []),
    'GET /api/kanban/cards/k1': () => jsonResponse(200, CARD),
    'GET /api/kanban/cards/k1/links': () => jsonResponse(200, []),
    'GET /api/kanban/cards/k1/runs': () => jsonResponse(200, []),
    'PATCH /api/kanban/cards/k1': (init) =>
      jsonResponse(200, { ...CARD, ...(JSON.parse(String(init?.body)) as object), version: 2 }),
    'POST /api/kanban/cards/k1/move': (init) =>
      jsonResponse(200, { ...CARD, ...(JSON.parse(String(init?.body)) as object), version: 2 }),
    'DELETE /api/kanban/cards/k1': () => new Response(null, { status: 204 }),
    'GET /api/projects': () => jsonResponse(200, []),
    'GET /api/jobs/meta': () =>
      jsonResponse(200, { timezone: 'Asia/Ho_Chi_Minh', now: '2026-11-27T10:00:00+07:00', scheduler_running: true }),
    'GET /api/jobs': () => jsonResponse(200, [JOB, CARD_JOB]),
    'GET /api/jobs/runs/failed': () =>
      jsonResponse(200, [
        {
          id: 5,
          job_id: 'j1',
          card_id: null,
          trigger: 'schedule',
          status: 'error',
          started_at: '2026-11-26T01:00:00Z',
          finished_at: '2026-11-26T01:00:02Z',
          error: 'Không gửi được',
          output: '',
          job_name: 'Kiểm tra backup',
        },
      ]),
    'POST /api/jobs/j1/skip': () => jsonResponse(200, { ...JOB, skip_until: '2026-11-30T01:00:00Z' }),
    'POST /api/jobs/j1/duplicate': () => jsonResponse(201, { ...JOB, id: 'j3', name: 'Kiểm tra backup (bản sao)' }),
    'DELETE /api/jobs/j1': () => new Response(null, { status: 204 }),
    'GET /api/learning/status': () => jsonResponse(200, { enabled: true, level: 1, runs: 3 }),
    'GET /api/channels': () => jsonResponse(200, []),
    'GET /api/backup': () =>
      jsonResponse(200, {
        next_run: '2026-11-27T02:30:00+07:00',
        last_backup: { at: '2026-11-26T02:31:00Z', ok: false, file: null, size: null, actor: 'cli' },
        stale: true,
      }),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  window.localStorage.clear();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

const setup = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

describe('Nhiệm vụ, "Eve làm" left open', () => {
  it('shows the next and last time of a job once it has fired, without a word from the user (RQA3-04)', async () => {
    // Two minutes from now, then a day later; the first look finds the server still at work.
    const due = { ...JOB, next_run_at: '2026-11-27T03:02:00Z', last_run_at: null };
    let rows: object[] = [due];
    const rest = api.fn.getMockImplementation() as typeof fetch;
    const isList = (url: unknown) => /\/jobs(\?|$)/.test(String(url));
    api.fn.mockImplementation((input, init) =>
      isList(input) ? Promise.resolve(jsonResponse(200, rows)) : rest(input, init),
    );
    const reads = () => api.fn.mock.calls.filter(([url]) => isList(url));
    const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
    renderAt('/tasks?tab=eve');
    expect(await screen.findByText(/10:02/)).toBeInTheDocument();
    await wait(100_000);
    expect(reads()).toHaveLength(1);
    await wait(23_000);
    expect(reads()).toHaveLength(2);
    rows = [{ ...JOB, next_run_at: '2026-11-28T03:02:00Z', last_run_at: '2026-11-27T03:02:00Z' }];
    await wait(10_500);
    expect(reads()).toHaveLength(3);
    expect(screen.getByText(/28\/11\/2026 10:02/)).toBeInTheDocument();
    // These reads do not keep the session awake.
    expect((reads().at(-1)?.[1]?.headers as Record<string, string>)['X-Eve-Background']).toBe('1');
    await wait(60_000);
    expect(reads()).toHaveLength(3);
  });
});

describe('Nhiệm vụ, "Của tôi"', () => {
  it('counts the chips and moves every late task to today, with "Hoàn tác"', async () => {
    const user = setup();
    api.queue(
      'POST /api/kanban/reschedule-overdue',
      jsonResponse(200, [{ id: 'k1', version: 2, due_at: '2026-11-01T00:00:00Z', due_all_day: true }]),
    );
    renderAt('/tasks');
    await screen.findByRole('button', { name: 'Mở thẻ Cấu hình VLAN' });
    const late = screen.getByRole('button', { name: /^Quá hạn/ });
    expect(late).toHaveTextContent('1');
    expect(screen.getByRole('button', { name: /^Hôm nay/ })).toHaveTextContent('0');
    await user.click(late);
    expect(late).toHaveAttribute('aria-pressed', 'true');
    await user.click(screen.getByRole('button', { name: 'Dời tất cả sang hôm nay' }));
    expect(await screen.findByText('Đã dời 1 việc sang hôm nay.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    await waitFor(() => expect(callsTo('POST /api/kanban/restore-due')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/kanban/restore-due')[0] as number)).toEqual({
      items: [{ id: 'k1', version: 2, due_at: '2026-11-01T00:00:00Z', due_all_day: true }],
    });
  });

  it('ticks a task done in the list view and remembers the view', async () => {
    const user = setup();
    renderAt('/tasks');
    await screen.findByRole('button', { name: 'Mở thẻ Cấu hình VLAN' });
    await user.click(screen.getByRole('button', { name: 'Danh sách' }));
    expect(window.localStorage.getItem('eve.tasks.view')).toBe('list');
    await user.click(screen.getByRole('button', { name: 'Đánh dấu xong: Cấu hình VLAN' }));
    await waitFor(() => expect(callsTo('POST /api/kanban/cards/k1/move')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/kanban/cards/k1/move')[0] as number)).toEqual({ version: 1, column: 'done', index: 10000 });
    expect(await screen.findByText('Đã xong "Cấu hình VLAN".')).toBeInTheDocument();
  });

  it('says under the field when a new task has no name (UI-044)', async () => {
    const user = setup();
    renderAt('/tasks');
    await screen.findByRole('button', { name: 'Mở thẻ Cấu hình VLAN' });
    const field = screen.getAllByRole('textbox', { name: 'Thêm việc…' })[0] as HTMLElement;
    await user.click(screen.getAllByRole('button', { name: 'Thêm' })[0] as HTMLElement);
    expect(await screen.findByText('Chưa nhập tên việc.')).toBeInTheDocument();
    expect(field).toHaveAttribute('aria-invalid', 'true');
    await user.type(field, 'V');
    expect(screen.queryByText('Chưa nhập tên việc.')).not.toBeInTheDocument();
  });

  it('draws the cards of the board once, not with every key of a new task', async () => {
    const user = setup();
    renderAt('/tasks');
    const card = await screen.findByRole('button', { name: 'Mở thẻ Cấu hình VLAN' });
    const drawn = vi.spyOn(dates, 'isOverdue');
    await user.type(screen.getByRole('textbox', { name: 'Thêm việc…' }), 'Gọi nhà cung cấp');
    expect(drawn).not.toHaveBeenCalled();
    // What a card does is still what the page does now.
    await user.click(card);
    expect(await screen.findByRole('complementary', { name: 'Chi tiết việc' })).toBeInTheDocument();
    drawn.mockRestore();
  });

  it('deletes only after 8 seconds, and "Hoàn tác" keeps the card', async () => {
    const user = setup();
    renderAt('/tasks?card=k1');
    const drawer = await screen.findByRole('complementary', { name: 'Chi tiết việc' });
    await within(drawer).findByDisplayValue('Cấu hình VLAN');
    await user.click(within(drawer).getByRole('button', { name: 'Xoá việc' }));
    expect(screen.queryByRole('button', { name: 'Mở thẻ Cấu hình VLAN' })).toBeNull();
    expect(screen.getByText('Đã xoá "Cấu hình VLAN".')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    expect(await screen.findByRole('button', { name: 'Mở thẻ Cấu hình VLAN' })).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(UNDO_MS + 100);
    });
    expect(callsTo('DELETE /api/kanban/cards/k1')).toHaveLength(0);

    await user.click(screen.getByRole('button', { name: 'Mở thẻ Cấu hình VLAN' }));
    const again = await screen.findByRole('complementary', { name: 'Chi tiết việc' });
    await user.click(await within(again).findByRole('button', { name: 'Xoá việc' }));
    await act(async () => {
      vi.advanceTimersByTime(UNDO_MS + 100);
    });
    await waitFor(() => expect(callsTo('DELETE /api/kanban/cards/k1')).toHaveLength(1));
    expect(urlOf(callsTo('DELETE /api/kanban/cards/k1')[0] as number)).toBe('/api/kanban/cards/k1?version=1');
  });

  it('deletes several ticked rows after one question, and one "Hoàn tác" brings all back (QA3-002)', async () => {
    const cards = [1, 2, 3, 4, 5].map((n) => ({ ...CARD, id: `b${n}`, title: `Việc hàng loạt ${n}`, position: n }));
    const routes: Record<string, () => Response> = {
      'GET /api/kanban': () => jsonResponse(200, { backlog: cards, todo: [], doing: [], done: [] }),
      'GET /api/kanban/done': () => jsonResponse(200, []),
      'GET /api/projects': () => jsonResponse(200, []),
    };
    for (const c of cards) {
      routes[`GET /api/kanban/cards/${c.id}`] = () => jsonResponse(200, c);
      routes[`DELETE /api/kanban/cards/${c.id}`] = () => new Response(null, { status: 204 });
    }
    api = routedFetch(routes);
    vi.stubGlobal('fetch', api.fn);
    const asked: string[] = [];
    let answer = false;
    setConfirmHandler((options) => {
      asked.push(options.body);
      return Promise.resolve(answer);
    });
    try {
      const user = setup();
      renderAt('/tasks');
      await screen.findByRole('button', { name: 'Mở thẻ Việc hàng loạt 1' });
      await user.click(screen.getByRole('button', { name: 'Danh sách' }));
      await user.click(screen.getByRole('checkbox', { name: 'Chọn tất cả dòng trên trang này' }));
      const bulk = screen.getByRole('region', { name: 'Thao tác với các dòng đã chọn' });
      // "Huỷ" at the question: nothing goes, the rows stay ticked.
      await user.click(within(bulk).getByRole('button', { name: 'Xoá' }));
      expect(asked).toEqual(['Xoá 5 nhiệm vụ đã chọn?']);
      expect(screen.getByRole('button', { name: 'Mở thẻ Việc hàng loạt 1' })).toBeInTheDocument();
      // Agreed: one note for all five, and its "Hoàn tác" brings every one back.
      answer = true;
      await user.click(within(screen.getByRole('region', { name: 'Thao tác với các dòng đã chọn' })).getByRole('button', { name: 'Xoá' }));
      expect(await screen.findByText('Đã xoá 5 nhiệm vụ.')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Mở thẻ Việc hàng loạt 1' })).toBeNull();
      expect(screen.getAllByRole('button', { name: 'Hoàn tác' })).toHaveLength(1);
      await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
      for (const c of cards) expect(await screen.findByRole('button', { name: `Mở thẻ ${c.title}` })).toBeInTheDocument();
      await act(async () => {
        vi.advanceTimersByTime(UNDO_MS + 100);
      });
      expect(api.fn.mock.calls.filter((c) => c[1]?.method === 'DELETE')).toHaveLength(0);
      // Not undone: all five are deleted when the 8 seconds are over.
      await user.click(screen.getByRole('checkbox', { name: 'Chọn tất cả dòng trên trang này' }));
      await user.click(within(screen.getByRole('region', { name: 'Thao tác với các dòng đã chọn' })).getByRole('button', { name: 'Xoá' }));
      await screen.findByText('Đã xoá 5 nhiệm vụ.');
      await act(async () => {
        vi.advanceTimersByTime(UNDO_MS + 100);
      });
      await waitFor(() => expect(api.fn.mock.calls.filter((c) => c[1]?.method === 'DELETE')).toHaveLength(5));
    } finally {
      setConfirmHandler(null);
    }
  });

  it('marks several ticked rows done with one note, one "Hoàn tác" for all, a long title cut (QA3-005)', async () => {
    const cards = [1, 2, 3].map((n) => ({ ...CARD, id: `b${n}`, title: `Việc ${n}`, position: n }));
    const moves: { id: string; column: string }[] = [];
    const routes: Record<string, (init?: RequestInit) => Response> = {
      'GET /api/kanban': () => jsonResponse(200, { backlog: cards, todo: [], doing: [], done: [] }),
      'GET /api/kanban/done': () => jsonResponse(200, []),
      'GET /api/projects': () => jsonResponse(200, []),
    };
    for (const c of cards) {
      routes[`POST /api/kanban/cards/${c.id}/move`] = (init) => {
        const { column } = JSON.parse(String(init?.body)) as { column: string };
        moves.push({ id: c.id, column });
        return jsonResponse(200, { ...c, column, version: c.version + 1 });
      };
    }
    api = routedFetch(routes);
    vi.stubGlobal('fetch', api.fn);
    const user = setup();
    renderAt('/tasks');
    await screen.findByRole('button', { name: 'Mở thẻ Việc 1' });
    await user.click(screen.getByRole('button', { name: 'Danh sách' }));
    await user.click(screen.getByRole('checkbox', { name: 'Chọn tất cả dòng trên trang này' }));
    await user.click(within(screen.getByRole('region', { name: 'Thao tác với các dòng đã chọn' })).getByRole('button', { name: 'Đánh dấu xong' }));
    expect(await screen.findByText('Đã xong 3 nhiệm vụ.')).toBeInTheDocument();
    const undoButtons = screen.getAllByRole('button', { name: 'Hoàn tác' });
    expect(undoButtons).toHaveLength(1);
    await user.click(undoButtons[0] as HTMLElement);
    await waitFor(() => expect(moves.filter((m) => m.column === 'backlog').map((m) => m.id)).toEqual(['b1', 'b2', 'b3']));
    expect(inNote('x'.repeat(300))).toHaveLength(61);
  });

  it('says "Đang tải…" on "Eve làm" until the list was read, not "none" (QA3-006)', async () => {
    let answer: (r: Response) => void = () => undefined;
    api.queue('GET /api/jobs', new Promise<Response>((done) => (answer = done)));
    renderAt('/tasks?tab=eve');
    expect((await screen.findAllByText('Đang tải…')).length).toBeGreaterThan(0);
    expect(screen.queryByText('Chưa có lời nhắc nào.')).toBeNull();
    await act(async () => {
      answer(jsonResponse(200, []));
      await Promise.resolve();
    });
    expect(await screen.findByText('Chưa có lời nhắc nào.')).toBeInTheDocument();
  });

  it('keeps the "Hoàn tác" of every waiting delete in reach, however many (QA3-002)', async () => {
    const sent: number[] = [];
    const back: number[] = [];
    const { result } = renderHook(() => useUndo());
    act(() => {
      result.current.push({ text: 'Đã chuyển', undo: () => undefined });
      for (let n = 1; n <= 6; n += 1) {
        result.current.push({ text: `Đã xoá ${n}`, undo: () => back.push(n), commit: () => void sent.push(n) });
      }
    });
    // The note of the move (already sent) made room; no waiting delete lost its note.
    expect(result.current.entries.map((e) => e.text)).toEqual([1, 2, 3, 4, 5, 6].map((n) => `Đã xoá ${n}`));
    const first = result.current.entries[0];
    act(() => result.current.undo(first?.id ?? 0));
    await act(async () => {
      vi.advanceTimersByTime(UNDO_MS + 100);
    });
    expect(back).toEqual([1]);
    expect(sent).toEqual([2, 3, 4, 5, 6]);
  });

  it('adds a subtask in the drawer and says when Eve has no provider', async () => {
    const user = setup();
    api.queue(
      'POST /api/kanban/cards/k1/delegate',
      jsonResponse(409, { error: { code: 'no_provider', message: 'no provider' } }),
    );
    renderAt('/tasks?card=k1');
    const drawer = await screen.findByRole('complementary', { name: 'Chi tiết việc' });
    await user.type(await within(drawer).findByLabelText('Thêm việc con…'), 'Đặt IP cổng{Enter}');
    await waitFor(() => expect(callsTo('PATCH /api/kanban/cards/k1')).toHaveLength(1));
    expect(bodyOf(callsTo('PATCH /api/kanban/cards/k1')[0] as number)).toEqual({
      subtasks: [{ text: 'Đặt IP cổng', done: false }],
      version: 1,
    });
    await user.click(within(drawer).getByRole('button', { name: 'Giao cho Eve, làm ngay' }));
    expect(
      await within(drawer).findByText('Chưa có Model nào. Kết nối một Model ở trang Models AI (Cài đặt) trước khi giao việc cho Eve.'),
    ).toBeInTheDocument();
    expect(bodyOf(callsTo('POST /api/kanban/cards/k1/delegate')[0] as number)).toEqual({ when: 'now' });
  });

  it('shows whom a task of a meeting was given to, and changes it', async () => {
    const mid = 'a'.repeat(32);
    const card = { ...CARD, source: 'meeting', member_id: 'm1', member_name: 'Lê An', meeting_id: mid };
    let meeting = () => jsonResponse(200, { id: mid, title: 'Họp tiến độ', deleted_at: null });
    api = routedFetch({
      'GET /api/kanban': () => jsonResponse(200, { backlog: [card], todo: [], doing: [], done: [] }),
      'GET /api/kanban/done': () => jsonResponse(200, []),
      'GET /api/kanban/cards/k1': () => jsonResponse(200, card),
      'PATCH /api/kanban/cards/k1': () => jsonResponse(200, { ...card, member_id: 'm2', member_name: 'Trần Bình' }),
      'GET /api/kanban/cards/k1/links': () => jsonResponse(200, []),
      'GET /api/jobs': () => jsonResponse(200, []),
      'GET /api/projects': () => jsonResponse(200, []),
      'GET /api/meeting-members': () => jsonResponse(200, [{ id: 'm1', name: 'Lê An' }, { id: 'm2', name: 'Trần Bình' }]),
      [`GET /api/meetings/${mid}`]: () => meeting(),
    });
    vi.stubGlobal('fetch', api.fn);
    const { unmount } = renderAt('/tasks?card=k1');
    const person = await screen.findByRole('combobox', { name: 'Người làm' });
    expect(person).toHaveDisplayValue('Lê An');
    expect(screen.getByText('Người làm: Lê An')).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Họp tiến độ' })).toHaveAttribute('href', `/meetings/${mid}`);
    fireEvent.change(person, { target: { value: 'm2' } });
    await waitFor(() => expect(person).toHaveDisplayValue('Trần Bình'));
    expect(bodyOf(callsTo('PATCH /api/kanban/cards/k1')[0] ?? -1)).toMatchObject({ member_id: 'm2' });
    unmount();

    meeting = () => jsonResponse(404, { error: { code: 'not_found', message: 'x', details: {} } });
    renderAt('/tasks?card=k1');
    expect(await screen.findByText('Cuộc họp đã xoá')).toBeInTheDocument();
  });

  it('tells two people with one name apart on the board', async () => {
    const given = (id: string, member_id: string) => ({ ...CARD, id, title: `Việc ${id}`, member_id, member_name: 'Lê Minh' });
    api = routedFetch({
      'GET /api/kanban': () => jsonResponse(200, { backlog: [given('k1', 'm1'), given('k2', 'm2'), given('k3', 'm9')], todo: [], doing: [], done: [] }),
      'GET /api/kanban/done': () => jsonResponse(200, []),
      'GET /api/jobs': () => jsonResponse(200, []),
      'GET /api/projects': () => jsonResponse(200, []),
      'GET /api/meeting-members': () =>
        jsonResponse(200, [{ id: 'm1', name: 'Lê Minh', role: 'Kế toán' }, { id: 'm2', name: 'Lê Minh', role: 'Kỹ thuật' }]),
    });
    vi.stubGlobal('fetch', api.fn);
    renderAt('/tasks');
    expect(await screen.findByText('Người làm: Lê Minh (Kế toán)')).toBeInTheDocument();
    expect(screen.getByText('Người làm: Lê Minh (Kỹ thuật)')).toBeInTheDocument();
    // Left the directory: the name on the card is all there is.
    expect(screen.getByText('Người làm: Lê Minh')).toBeInTheDocument();
  });

  it('saves the title by itself 2 seconds after the last key', async () => {
    const user = setup();
    renderAt('/tasks?card=k1');
    const drawer = await screen.findByRole('complementary', { name: 'Chi tiết việc' });
    const title = await within(drawer).findByDisplayValue('Cấu hình VLAN');
    await user.type(title, ' tầng 2');
    expect(callsTo('PATCH /api/kanban/cards/k1')).toHaveLength(0);
    await act(async () => {
      vi.advanceTimersByTime(2100);
    });
    await waitFor(() => expect(callsTo('PATCH /api/kanban/cards/k1')).toHaveLength(1));
    expect(bodyOf(callsTo('PATCH /api/kanban/cards/k1')[0] as number)).toEqual({ title: 'Cấu hình VLAN tầng 2', version: 1 });
  });
});

describe('Nhiệm vụ, "Eve làm"', () => {
  it('lists the sections; skip, duplicate and delete with "Hoàn tác" sit in the "..." menu', async () => {
    const user = setup();
    renderAt('/tasks?tab=eve');
    const reminders = await screen.findByRole('region', { name: /Lời nhắc/ });
    expect(await within(reminders).findByText('Kiểm tra backup')).toBeInTheDocument();
    expect(within(reminders).getByText('Thứ Hai, lúc 08:00')).toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: /Chạy lỗi/ })).getByText('Kiểm tra backup')).toBeInTheDocument();
    expect(await screen.findByText('Đang bật · mức 1 · 3 lần chạy')).toBeInTheDocument();
    // Backup now has its own screen (M11 EVE-106): the last run, the next one and a link.
    const backup = screen.getByText('Sao lưu').closest('li') as HTMLElement;
    expect(await within(backup).findByText(/Lần gần nhất .* · lỗi · lần tới/)).toBeInTheDocument();
    expect(within(backup).getByText('Chưa có bản sao lưu mới trong 26 giờ qua')).toBeInTheDocument();
    expect(within(backup).getByRole('link', { name: 'Mở trang' })).toHaveAttribute('href', '/settings/backup');
    expect(screen.getByText('Không gửi được')).toBeInTheDocument();

    // A card's own job is only opened from here.
    const owned = screen.getByText('Eve làm: Cấu hình VLAN').closest('li') as HTMLElement;
    expect(within(owned).queryByRole('button', { name: 'Chạy ngay' })).toBeNull();
    expect(within(owned).getByText('Của thẻ "Cấu hình VLAN"')).toBeInTheDocument();

    const more = screen.getByRole('button', { name: 'Thao tác khác cho Kiểm tra backup' });
    await user.click(more);
    await user.click(screen.getByRole('menuitem', { name: 'Bỏ qua lần tới' }));
    await waitFor(() => expect(callsTo('POST /api/jobs/j1/skip')).toHaveLength(1));
    await user.click(more);
    await user.click(screen.getByRole('menuitem', { name: 'Nhân bản' }));
    await waitFor(() => expect(callsTo('POST /api/jobs/j1/duplicate')).toHaveLength(1));
    await user.click(more);
    await user.click(screen.getByRole('menuitem', { name: 'Xoá' }));
    expect(screen.getByText('Đã xoá "Kiểm tra backup".')).toBeInTheDocument();
    expect(within(reminders).queryByText('Kiểm tra backup')).toBeNull();
    expect(callsTo('DELETE /api/jobs/j1')).toHaveLength(0);
    await act(async () => {
      vi.advanceTimersByTime(UNDO_MS + 100);
    });
    await waitFor(() => expect(callsTo('DELETE /api/jobs/j1')).toHaveLength(1));

    await user.click(within(owned).getByRole('button', { name: 'Mở thẻ' }));
    expect(await screen.findByRole('complementary', { name: 'Chi tiết việc' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Của tôi' })).toHaveAttribute('aria-selected', 'true');
  });
});

describe('a notice about a job (PR8, round 11 T2)', () => {
  it('opens the job with its run history from /tasks?tab=eve&job=<id>, and closing drops the link', async () => {
    const user = setup();
    api.queue('GET /api/jobs/j1/runs', jsonResponse(200, []));
    renderAt('/tasks?tab=eve&job=j1');
    const drawer = await screen.findByRole('complementary', { name: 'Sửa việc' });
    expect(within(drawer).getByDisplayValue('Kiểm tra backup')).toBeInTheDocument();
    await waitFor(() => expect(callsTo('GET /api/jobs/j1/runs')).toHaveLength(1));
    await user.click(within(drawer).getByRole('button', { name: 'Đóng' }));
    expect(screen.queryByRole('complementary', { name: 'Sửa việc' })).toBeNull();
  });

  it('shows nothing for a job that is gone', async () => {
    renderAt('/tasks?tab=eve&job=khong-co');
    expect(await screen.findByRole('region', { name: /Lời nhắc/ })).toBeInTheDocument();
    expect(screen.queryByRole('complementary', { name: 'Sửa việc' })).toBeNull();
  });
});

describe('links between tasks, chats and notes (round 10, C4 and G2)', () => {
  it('makes a task from a chat message and links to it', async () => {
    const user = setup();
    const make = vi.fn(() => Promise.resolve('k9'));
    render(
      <MemoryRouter>
        <MessageView
          message={{
            id: 3,
            role: 'assistant',
            content: '## Đổi mật khẩu Wi-Fi\nTrước thứ Hai',
            provider: 'anthropic',
            model: null,
            input_tokens: 0,
            output_tokens: 0,
            tokens_estimated: false,
            status: 'complete',
            created_at: '2026-11-27T03:00:00Z',
          }}
          locale="vi"
          busy={false}
          onCreateTask={make}
        />
      </MemoryRouter>,
    );
    await user.click(screen.getByRole('button', { name: 'Tạo việc' }));
    expect(make).toHaveBeenCalledTimes(1);
    expect(await screen.findByRole('link', { name: 'Mở thẻ' })).toHaveAttribute('href', '/tasks?card=k9');
    expect(screen.getByRole('button', { name: 'Đã tạo việc' })).toBeDisabled();
  });

  it('lists the cards that link to a note', async () => {
    api.queue('GET /api/kanban/linked', jsonResponse(200, [{ ...CARD, column: 'doing' }]));
    render(
      <MemoryRouter>
        <RelatedTasks path="mang/vlan.md" />
      </MemoryRouter>,
    );
    const link = await screen.findByRole('link', { name: /Cấu hình VLAN/ });
    expect(link).toHaveAttribute('href', '/tasks?card=k1');
    expect(link).toHaveTextContent('Đang làm');
    const call = callsTo('GET /api/kanban/linked')[0] as number;
    expect(urlOf(call)).toBe('/api/kanban/linked?kind=note&target=mang%2Fvlan.md');
  });
});

describe('Nhiệm vụ on a phone (04/12)', () => {
  beforeEach(() => asPhone());

  it('shows the lists as tiles with their count and opens one list under a back button', async () => {
    const user = setup();
    renderPhone('/tasks');
    const late = await screen.findByRole('button', { name: /^Quá hạn/ });
    await waitFor(() => expect(late).toHaveTextContent('1'));
    const tiles = within(screen.getByRole('navigation', { name: 'Danh sách việc' })).getAllByRole('button');
    expect(tiles.map((r) => r.textContent?.replace(/\d+$/, ''))).toEqual([
      'Tất cả',
      'Hôm nay',
      'Sắp tới',
      'Quá hạn',
      'Chưa có hạn',
      'Đã xong',
      'Lịch',
    ]);
    expect(screen.queryByRole('group', { name: 'Lọc việc' })).not.toBeInTheDocument();
    expect(screen.queryByText('Cấu hình VLAN')).not.toBeInTheDocument();
    await user.click(late);
    const banner = within(screen.getByRole('banner'));
    expect(banner.getByRole('heading', { level: 2, name: 'Quá hạn' })).toBeInTheDocument();
    expect(await screen.findByText('Cấu hình VLAN')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Dời tất cả sang hôm nay' })).toBeInTheDocument();
    await user.click(banner.getByRole('button', { name: 'Quay lại các danh sách' }));
    expect(screen.getByRole('navigation', { name: 'Danh sách việc' })).toBeInTheDocument();
  });

  it('finds a task from the search icon of the top bar', async () => {
    const user = setup();
    renderPhone('/tasks');
    await waitFor(() => expect(screen.getByRole('button', { name: /^Tất cả/ })).toHaveTextContent('1'));
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: 'Tìm việc' }));
    await user.type(screen.getByRole('searchbox', { name: 'Tìm việc' }), 'vlan');
    expect(within(screen.getByRole('list', { name: 'Tìm việc' })).getByText('Cấu hình VLAN')).toBeInTheDocument();
    await user.type(screen.getByRole('searchbox', { name: 'Tìm việc' }), ' khác');
    expect(screen.getByText('Không có việc nào khớp.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Đóng ô tìm' }));
    expect(screen.getByRole('navigation', { name: 'Danh sách việc' })).toBeInTheDocument();
  });

  it('offers the moves of a task and its deletion last in the "⋯" of its row', async () => {
    const user = setup();
    renderPhone('/tasks?list=all');
    await user.click(await screen.findByRole('button', { name: 'Thao tác khác: Cấu hình VLAN' }));
    const menu = within(screen.getByRole('dialog', { name: 'Cấu hình VLAN' }));
    const rows = menu.getAllByRole('button').map((b) => b.textContent);
    expect(rows.at(-1)).toBe('Xoá việc');
    expect(menu.getByRole('button', { name: 'Chuyển sang Đang làm' })).toBeInTheDocument();
  });

  it('puts a task that was not saved back into its box', async () => {
    const user = setup();
    api.queue('POST /api/kanban/cards', jsonResponse(500, { error: { code: 'x', message: 'Máy chủ bận' } }));
    renderPhone('/tasks?list=all');
    const box = await screen.findByRole('textbox', { name: /Thêm việc/ });
    await user.type(box, 'Gọi nhà cung cấp{Enter}');
    await waitFor(() => expect(callsTo('POST /api/kanban/cards')).toHaveLength(1));
    await waitFor(() => expect(screen.getByRole('textbox', { name: /Thêm việc/ })).toHaveValue('Gọi nhà cung cấp'));
  });

  it('asks before a job being written is dropped, not when nothing was changed', async () => {
    const user = setup();
    renderPhone('/tasks?tab=eve');
    const back = () => within(screen.getByRole('banner')).getByRole('button', { name: 'Đóng' });
    await user.click(await screen.findByRole('button', { name: 'Việc mới cho Eve' }));
    const ask = answerConfirm(false, true);
    await user.click(back());
    expect(ask).not.toHaveBeenCalled();
    await user.click(await screen.findByRole('button', { name: 'Việc mới cho Eve' }));
    const typed = () => screen.queryAllByRole('textbox').find((box) => (box as HTMLInputElement).value === 'Xem nhật ký');
    await user.type((await screen.findAllByRole('textbox'))[0] as HTMLElement, 'Xem nhật ký');
    await user.click(back());
    expect(ask).toHaveBeenCalledOnce();
    expect(typed()).toBeInTheDocument();
    await user.click(back());
    await waitFor(() => expect(typed()).toBeUndefined());
  });

  it('the browser’s Back closes the job form only', async () => {
    const user = setup();
    window.history.replaceState({ idx: 0 }, '', '/');
    window.history.pushState({ idx: 1 }, '', '/tasks');
    noteStep();
    renderPhone('/tasks?tab=eve');
    await user.click(await screen.findByRole('button', { name: 'Việc mới cho Eve' }));
    expect((await screen.findAllByRole('textbox')).length).toBeGreaterThan(0);
    window.history.back();
    await waitFor(() => expect(screen.queryAllByRole('textbox')).toEqual([]));
    await waitFor(() => expect(window.location.pathname).toBe('/tasks'));
    expect(screen.getByRole('button', { name: 'Việc mới cho Eve' })).toBeInTheDocument();
  });

  it('"Eve làm" lists its parts and opens one at a time', async () => {
    const user = setup();
    renderPhone('/tasks?tab=eve');
    const rows = within(await screen.findByRole('navigation', { name: 'Danh sách việc' })).getAllByRole('button');
    expect(rows.map((r) => r.textContent?.replace(/\d+$/, ''))).toEqual(['Lời nhắc', 'Việc định kỳ', 'Chạy lỗi', 'Việc nền', 'Lịch']);
    await user.click(screen.getByRole('button', { name: /^Chạy lỗi/ }));
    expect(screen.getByRole('heading', { level: 2, name: 'Chạy lỗi' })).toBeInTheDocument();
    expect(await screen.findByText(/Không gửi được/)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /^Lời nhắc/ })).not.toBeInTheDocument();
  });
});
