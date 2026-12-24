// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What Eve found in the words of a meeting (v0.1.30, part 3): the way there, the draft and its approval.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, asTurningPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import type { Meeting, Note, Review, Task } from './api';
import { MeetingsPage } from './MeetingsPage';

const MID = 'a'.repeat(32);
const PID = 'b'.repeat(32);
const ONE = `/api/meetings/${MID}`;
const REVIEW = `${ONE}/review`;

const MEETING: Meeting = {
  id: MID,
  title: 'Họp tiến độ',
  kind: 'project',
  project_id: null,
  source: 'record',
  status: 'draft',
  error: null,
  consent_at: '2026-12-24T03:00:00Z',
  marks: [],
  file_name: null,
  file_bytes: 0,
  duration_ms: 600_000,
  has_audio: true,
  audio_bytes: 4_800_000,
  keep_audio: false,
  audio_delete_at: '2027-01-23T03:00:00Z',
  deleted_at: null,
  purge_at: null,
  started_at: '2026-12-24T03:00:00Z',
  ended_at: '2026-12-24T03:10:00Z',
  updated_at: '2026-12-24T03:10:00Z',
  words_error: null,
  wait_until: null,
  wait_reason: null,
  review_error: null,
  given: 0,
  progress: null,
  attendees: [{ member_id: 'm1', name: 'Lê An', role: 'Kỹ thuật' }],
  received: [],
};
const AN = { id: 'm1', name: 'Lê An', role: 'Kỹ thuật', email: '', project_ids: [] };
const BINH = { id: 'm2', name: 'Trần Bình', role: 'Kế toán', email: '', project_ids: [] };
const note = (id: number, kind: Note['kind'], text: string): Note => ({ id, kind, text, lines: [1], edited: false });
const task = (id: number, text: string, more: Partial<Task> = {}): Task => ({
  id,
  text,
  member_id: 'm1',
  name: 'Lê An',
  due: '2026-12-25',
  due_said: 'mai',
  due_other: [],
  lines: [2],
  chosen: true,
  minor: false,
  same_as: null,
  by_hand: false,
  card_id: null,
  ...more,
});

let fetchApi: ReturnType<typeof routedFetch>;
let routes: Parameters<typeof routedFetch>[0] & object;
let meeting: Meeting;
let review: Review;

const refuse = () => jsonResponse(500, { error: { code: 'internal', message: 'hỏng', details: {} } });

const meanwhile = () => jsonResponse(409, { error: { code: 'conflict', message: 'changed', details: { reason: 'changed_meanwhile' } } });

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  setCsrfToken('t');
  meeting = MEETING;
  review = {
    notes: [note(1, 'summary', 'Nguồn điện chưa xong.'), note(2, 'decision', 'Dùng tạm đường cũ.')],
    tasks: [task(1, 'Gọi bên điện'), task(2, 'Hỏi nhà mạng', { member_id: null, name: '', due: null, due_said: 'tuần sau' })],
    missing: [],
    unheard: [],
    stale: false,
    place: null,
    approved_at: null,
  };
  const one = () => jsonResponse(200, meeting);
  routes = {
    'GET /api/meetings': () => jsonResponse(200, { meetings: [meeting], limits: { max_minutes: 180, max_upload_bytes: 1, max_part_bytes: 1, audio_days: 30 } }),
    [`GET ${ONE}`]: one,
    [`PATCH ${ONE}`]: (init) => {
      meeting = { ...meeting, ...(JSON.parse(init?.body as string) as object) };
      review = { ...review, place: null };
      return one();
    },
    [`GET ${ONE}/words`]: () =>
      jsonResponse(200, {
        voices: [],
        lines: [
          { id: 1, start_ms: 0, end_ms: 4000, voice: null, text: 'Chào cả nhóm.', edited: false },
          { id: 2, start_ms: 19_000, end_ms: 23_000, voice: null, text: 'Mai em gọi bên điện.', edited: false },
        ],
        missing: [],
      }),
    [`GET ${REVIEW}`]: () => jsonResponse(200, review),
    [`POST ${REVIEW}`]: () => {
      meeting = { ...meeting, status: 'reading', review_error: null, progress: { done: 1, total: 4, checking: false } };
      return one();
    },
    [`POST ${REVIEW}/approve`]: () => {
      meeting = { ...meeting, status: 'approved', given: 2 };
      review = { ...review, tasks: review.tasks.map((t) => ({ ...t, card_id: `k${t.id}` })), approved_at: '2026-12-24T04:00:00Z' };
      return one();
    },
    [`POST ${REVIEW}/tasks`]: (init) =>
      jsonResponse(201, task(9, (JSON.parse(init?.body as string) as { text: string }).text, { member_id: null, name: '', due: null, due_said: '', lines: [], by_hand: true })),
    [`PUT ${REVIEW}/notes/decision`]: (init) =>
      jsonResponse(200, (JSON.parse(init?.body as string) as { texts: string[] }).texts.map((text, k) => note(20 + k, 'decision', text))),
    'GET /api/meeting-members': () => jsonResponse(200, [AN, BINH]),
    'POST /api/meeting-members': (init) => jsonResponse(201, { ...BINH, ...(JSON.parse(init?.body as string) as object), id: 'm3' }),
    'GET /api/projects': () => jsonResponse(200, [{ id: PID, name: 'Mạng văn phòng' }]),
  };
  for (const n of [1, 2])
    routes[`PATCH ${REVIEW}/tasks/${n}`] = (init) => {
      const more = JSON.parse(init?.body as string) as Partial<Task>;
      const name = [AN, BINH].find((one) => one.id === more.member_id)?.name;
      review = { ...review, tasks: review.tasks.map((one) => (one.id === n ? { ...one, ...more, ...(name && { name }), ...('due' in more && { due_other: [] }) } : one)) };
      return jsonResponse(200, review.tasks[n - 1]);
    };
  fetchApi = routedFetch(routes);
  vi.stubGlobal('fetch', fetchApi.fn);
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined);
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  window.dispatchEvent(new Event('eve:sign-out')); // forgets what was typed
  setCsrfToken(null);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** The bodies of all calls to one address, in order. */
const sent = (route: string): unknown[] => {
  const [method, path] = route.split(' ');
  return fetchApi.fn.mock.calls
    .filter(([input, init]) => String(input).endsWith(path ?? '') && (init?.method ?? 'GET') === method)
    .map(([, init]) => JSON.parse((init?.body as string | undefined) ?? 'null') as unknown);
};

function open(phone = false) {
  const page = (
    <Routes>
      <Route path="meetings/*" element={<MeetingsPage />} />
      <Route path="settings/models" element={<p>Trang Models</p>} />
    </Routes>
  );
  render(<MemoryRouter initialEntries={[`/meetings/${MID}`]}>{phone ? <PhoneScreen title="Cuộc họp">{page}</PhoneScreen> : page}</MemoryRouter>);
}

const press = async (name: string | RegExp) => userEvent.click(await screen.findByRole('button', { name }));
const row = async (text: string) => (await screen.findByRole('checkbox', { name: `Giao việc: ${text}` })).closest('li') as HTMLElement;
const approve = () => screen.getByRole('button', { name: 'Duyệt, giao việc' });

describe('the way to the draft', () => {
  it('shows how far the reading is and until when it waits', async () => {
    meeting = { ...MEETING, status: 'reading', progress: { done: 1, total: 4, checking: false }, wait_until: '2026-12-24T08:05:00Z' };
    open();
    expect(await screen.findByText('Tìm việc cần làm, quyết định, ý chính: 1/3 phần')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Đã đọc 1 / 4 phần' })).toHaveValue(1);
    expect(screen.getByText(/Model chưa trả lời/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Duyệt, giao việc' })).not.toBeInTheDocument();
  });

  it('says why there is none, leads to the page Models and starts again', async () => {
    meeting = { ...MEETING, status: 'text', review_error: 'no_model' };
    open();
    expect(await screen.findByText(/Chưa có Model nào dùng được/)).toBeInTheDocument();
    expect(screen.getAllByRole('link').some((link) => link.getAttribute('href') === '/settings/models')).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: 'Làm lại' }));
    expect(await screen.findByText('Eve đang đọc lời họp')).toBeInTheDocument();
  });

  it('says that there is no meeting at an address that is cut off', async () => {
    fetchApi.fn.mockImplementation((input) => Promise.resolve(String(input).endsWith('/meetings/abc') ? jsonResponse(422, { error: { code: 'invalid_request', message: 'invalid request', details: {} } }) : jsonResponse(200, [])));
    render(
      <MemoryRouter initialEntries={['/meetings/abc']}>
        <Routes>
          <Route path="meetings/*" element={<MeetingsPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText('Cuộc họp hoặc dự án không còn nữa.')).toBeInTheDocument();
  });

  it('gives a reason it does not know a plain text', async () => {
    meeting = { ...MEETING, status: 'text', review_error: 'xyz' };
    open();
    expect(await screen.findByText('Có lỗi khi đọc lời họp. Làm lại sau.')).toBeInTheDocument();
  });
});

describe('the draft', () => {
  it('shows each finding with the place it stands on', async () => {
    open();
    const tasks = await screen.findByRole('region', { name: 'Việc cần làm' });
    expect(tasks).toHaveTextContent('2 việc được chọn');
    expect(screen.getByRole('region', { name: 'Tóm tắt' })).toHaveTextContent('Nguồn điện chưa xong.');
    expect(screen.getByRole('region', { name: 'Còn để ngỏ' })).toHaveTextContent('Không còn điều gì để ngỏ.');
    const first = await row('Gọi bên điện');
    expect(first).toHaveTextContent('Mai em gọi bên điện.');
    await userEvent.click(within(first).getByRole('button', { name: 'Nghe từ 00:19' }));
    expect((document.querySelector('audio') as HTMLAudioElement).currentTime).toBe(19);
    expect(await row('Hỏi nhà mạng')).toHaveTextContent('Cuộc họp nói: “tuần sau”');
  });

  it('gives nothing out before every chosen task has a person', async () => {
    open();
    const second = await row('Hỏi nhà mạng');
    expect(approve()).toBeDisabled();
    await userEvent.click(screen.getByRole('button', { name: /1 việc chưa có người làm/ }));
    const person = within(second).getByRole('combobox', { name: 'Người làm' });
    expect(person).toHaveFocus();
    await userEvent.selectOptions(person, await within(person).findByRole('option', { name: 'Trần Bình' }));
    fireEvent.change(within(second).getByLabelText('Hạn'), { target: { value: '2026-12-30' } });
    expect(second).toHaveTextContent('30/12/2026');
    expect(screen.getByText('2 việc sẽ vào Nhiệm vụ')).toBeInTheDocument();
    await userEvent.click(approve());
    expect(await screen.findByText('Đã duyệt, 2 việc đã vào Nhiệm vụ')).toBeInTheDocument();
    expect(sent(`PATCH ${REVIEW}/tasks/2`)).toEqual([{ member_id: 'm2' }, { due: '2026-12-30' }]);
    expect(await screen.findByRole('link', { name: 'Gọi bên điện' })).toHaveAttribute('href', '/tasks?card=k1');
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  });

  it('leaves a task out by its tick or takes it away, and brings it back', async () => {
    open();
    const second = await row('Hỏi nhà mạng');
    await userEvent.click(within(second).getByRole('checkbox'));
    expect(screen.getByText('1 việc sẽ vào Nhiệm vụ')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Bỏ việc: Gọi bên điện' }));
    expect(screen.getByText('Đã bỏ “Gọi bên điện”')).toBeInTheDocument();
    expect(screen.getByText('Không giao việc nào')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Duyệt' })).toBeEnabled();
    await userEvent.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    expect(await row('Gọi bên điện')).toBeInTheDocument();
    await waitFor(() => expect(sent(`PATCH ${REVIEW}/tasks/1`)).toEqual([{ dropped: true }, { dropped: false }]));
    expect(sent(`PATCH ${REVIEW}/tasks/2`)).toEqual([{ chosen: false }]);
  });

  it('offers the dates that contradict each other', async () => {
    review.tasks = [task(1, 'Gọi bên điện', { due: null, due_other: ['2026-12-28', '2026-12-30'] })];
    open();
    await userEvent.click(within(await row('Gọi bên điện')).getByRole('button', { name: '30/12/2026' }));
    expect(screen.queryByText(/Cuộc họp nêu nhiều hạn/)).not.toBeInTheDocument();
    await waitFor(() => expect(sent(`PATCH ${REVIEW}/tasks/1`)).toEqual([{ due: '2026-12-30' }]));
  });

  it('says that one of several times is no date', async () => {
    review.tasks = [task(1, 'Gọi bên điện', { due: null, due_said: 'mai; tuần sau', due_other: ['2026-12-28'] })];
    open();
    const one = await row('Gọi bên điện');
    expect(within(one).getByText(/Cuộc họp nêu nhiều hạn: “mai; tuần sau”/)).toBeInTheDocument();
    await userEvent.click(within(one).getByRole('button', { name: '28/12/2026' }));
    await waitFor(() => expect(sent(`PATCH ${REVIEW}/tasks/1`)).toEqual([{ due: '2026-12-28' }]));
  });

  it('asks before it is approved with a task typed and not added', async () => {
    review.tasks = [task(1, 'Gọi bên điện')];
    open();
    await userEvent.type(await screen.findByRole('textbox', { name: 'Thêm việc' }), 'Mua cáp');
    const no = answerConfirm(false);
    await press('Duyệt, giao việc');
    await waitFor(() => expect(no).toHaveBeenCalledOnce());
    expect(no.mock.calls[0]?.[0].body).toContain('còn chữ chưa thêm vào danh sách');
    expect(sent(`POST ${REVIEW}/approve`)).toEqual([]);
    await userEvent.clear(screen.getByRole('textbox', { name: 'Thêm việc' }));
    await press('Duyệt, giao việc');
    await waitFor(() => expect(sent(`POST ${REVIEW}/approve`)).toHaveLength(1));
    expect(no).toHaveBeenCalledOnce();
  });

  it('does not approve over a change that was refused on the way', async () => {
    review.tasks = [task(1, 'Gọi bên điện')];
    let answer: (response: Response) => void = () => undefined;
    routes[`PATCH ${REVIEW}/tasks/1`] = () => new Promise<Response>((resolve) => (answer = resolve)) as never;
    open();
    const text = within(await row('Gọi bên điện')).getByRole('textbox', { name: 'Nội dung việc' });
    await userEvent.type(text, ' sớm');
    await userEvent.click(approve());
    await waitFor(() => expect(sent(`PATCH ${REVIEW}/tasks/1`)).toEqual([{ text: 'Gọi bên điện sớm' }]));
    answer(refuse());
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    // Back to what the server holds, for another look.
    expect(within(await row('Gọi bên điện')).getByRole('textbox', { name: 'Nội dung việc' })).toHaveValue('Gọi bên điện');
    expect(sent(`POST ${REVIEW}/approve`)).toEqual([]);
    await waitFor(() => expect(approve()).toBeEnabled());
    await userEvent.click(approve());
    expect(await screen.findByText(/Đã duyệt/, { selector: 'p' })).toBeInTheDocument();
  });

  it('changes a block as one text and keeps it when it is refused', async () => {
    open();
    await userEvent.click(await screen.findByRole('button', { name: 'Sửa: Quyết định' }));
    const block = screen.getByRole('region', { name: 'Quyết định' });
    const box = within(block).getByRole('textbox');
    expect(box).toHaveValue('Dùng tạm đường cũ.');
    await userEvent.type(box, '{Enter}Họp lại thứ Hai.');
    const good = routes[`PUT ${REVIEW}/notes/decision`];
    routes[`PUT ${REVIEW}/notes/decision`] = refuse;
    await userEvent.click(within(block).getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(within(block).getByRole('textbox')).toHaveValue('Dùng tạm đường cũ.\nHọp lại thứ Hai.');
    routes[`PUT ${REVIEW}/notes/decision`] = good as never;
    await waitFor(() => expect(within(block).getByRole('button', { name: 'Lưu' })).toBeEnabled());
    await userEvent.click(within(block).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(within(block).queryByRole('textbox')).not.toBeInTheDocument());
    expect(within(block).getAllByRole('listitem')).toHaveLength(2);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('asks before it writes over what another page wrote, and keeps the text without a yes', async () => {
    open();
    await userEvent.click(await screen.findByRole('button', { name: 'Sửa: Quyết định' }));
    const block = screen.getByRole('region', { name: 'Quyết định' });
    await userEvent.type(within(block).getByRole('textbox'), ' Đến thứ Hai.');
    review = { ...review, notes: [...review.notes.filter((n) => n.kind !== 'decision'), note(7, 'decision', 'Đổi sang đường mới.')] };
    routes[`PUT ${REVIEW}/notes/decision`] = (init) => {
      const { texts, before } = JSON.parse(init?.body as string) as { texts: string[]; before: string[] };
      return before[0] === 'Đổi sang đường mới.' ? jsonResponse(200, texts.map((text) => note(30, 'decision', text))) : meanwhile();
    };
    const ask = answerConfirm(false, true);
    await userEvent.click(within(block).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(1));
    expect(ask.mock.calls[0]?.[0].body).toContain('Đổi sang đường mới.');
    await waitFor(() => expect(within(block).getByRole('button', { name: 'Lưu' })).toBeEnabled());
    expect(within(block).getByRole('textbox')).toHaveValue('Dùng tạm đường cũ. Đến thứ Hai.');
    await userEvent.click(within(block).getByRole('button', { name: 'Lưu' }));
    expect(await within(block).findByText('Dùng tạm đường cũ. Đến thứ Hai.')).toBeInTheDocument();
    expect(within(block).queryByRole('textbox')).not.toBeInTheDocument();
  });

  it('approves what is on show, and shows the draft again when another page changed it', async () => {
    review.tasks = [task(1, 'Gọi bên điện')];
    const good = routes[`POST ${REVIEW}/approve`];
    routes[`POST ${REVIEW}/approve`] = meanwhile;
    open();
    await row('Gọi bên điện');
    review = { ...review, tasks: [task(1, 'Gọi bên nước')] };
    await userEvent.click(approve());
    expect(await screen.findByRole('alert')).toHaveTextContent('Bản nháp vừa được sửa ở một trang khác');
    await row('Gọi bên nước');
    routes[`POST ${REVIEW}/approve`] = good as never;
    await waitFor(() => expect(approve()).toBeEnabled());
    await userEvent.click(approve());
    expect(await screen.findByText(/Đã duyệt/, { selector: 'p' })).toBeInTheDocument();
    const seen = (text: string) => ({
      notes: { summary: ['Nguồn điện chưa xong.'], decision: ['Dùng tạm đường cũ.'], open: [] },
      tasks: [{ id: 1, text, member_id: 'm1', due: '2026-12-25', chosen: true }],
    });
    expect(sent(`POST ${REVIEW}/approve`)).toEqual([seen('Gọi bên điện'), seen('Gọi bên nước')]);
  });

  it('goes where the meeting is when it was approved on another page', async () => {
    review.tasks = [task(1, 'Gọi bên điện')];
    open();
    await row('Gọi bên điện');
    meeting = { ...meeting, status: 'approved', given: 1 };
    routes[`PATCH ${REVIEW}/tasks/1`] = () => jsonResponse(409, { error: { code: 'conflict', message: 'no open draft', details: { status: 'approved' } } });
    await userEvent.click(screen.getByRole('checkbox', { name: 'Giao việc: Gọi bên điện' }));
    expect(await screen.findByText('Đã duyệt, 1 việc đã vào Nhiệm vụ')).toBeInTheDocument();
    expect(screen.queryByText(/no open draft/)).not.toBeInTheDocument();
  });

  it('tells two people of one name apart by what they do', async () => {
    routes['GET /api/meeting-members'] = () => jsonResponse(200, [AN, BINH, { ...BINH, id: 'm4', role: 'Kho' }]);
    open();
    const person = within(await row('Hỏi nhà mạng')).getByRole('combobox', { name: 'Người làm' });
    expect(await within(person).findByRole('option', { name: `Trần Bình (${BINH.role})` })).toBeInTheDocument();
    expect(within(person).getByRole('option', { name: 'Trần Bình (Kho)' })).toBeInTheDocument();
    expect(within(person).getByRole('option', { name: 'Lê An' })).toBeInTheDocument();
  });

  it('names what was not heard, and asks before it is approved like that', async () => {
    review = { ...review, tasks: [task(1, 'Gọi bên điện')], unheard: [[60_000, 125_000]] };
    open();
    expect(await screen.findByText(/Không nghe được ghi âm từ 01:00 đến 02:05/)).toBeInTheDocument();
    const no = answerConfirm(false);
    await press('Duyệt, giao việc');
    await waitFor(() => expect(no).toHaveBeenCalledOnce());
    expect(no.mock.calls[0]?.[0].body).toContain('từ 01:00 đến 02:05');
    expect(sent(`POST ${REVIEW}/approve`)).toHaveLength(0);
    answerConfirm(true);
    await press('Duyệt, giao việc');
    await waitFor(() => expect(sent(`POST ${REVIEW}/approve`)).toHaveLength(1));
  });

  it('says after the approval that dates stay as they were', async () => {
    meeting = { ...meeting, status: 'approved', given: 1 };
    review = { ...review, stale: true };
    open();
    expect(await screen.findByText(/Hạn của việc, thẻ trong Nhiệm vụ, số biên bản vẫn như lúc duyệt/)).toBeInTheDocument();
  });

  it('keeps a block that is being changed when the page is left', async () => {
    open();
    await press('Sửa: Quyết định');
    await userEvent.type(screen.getByRole('textbox', { name: 'Quyết định' }), ' Thêm ý.');
    cleanup();
    open();
    expect(await screen.findByRole('textbox', { name: 'Quyết định' })).toHaveValue('Dùng tạm đường cũ. Thêm ý.');
  });

  it('adds a task, and someone new for it', async () => {
    review.tasks = [];
    routes[`PATCH ${REVIEW}/tasks/9`] = () => jsonResponse(200, task(9, 'Mua cáp', { member_id: 'm3', name: 'Vũ Quang' }));
    open();
    await userEvent.type(await screen.findByRole('textbox', { name: 'Thêm việc' }), 'Mua cáp{Enter}');
    const added = await row('Mua cáp');
    await userEvent.selectOptions(within(added).getByRole('combobox', { name: 'Người làm' }), '+');
    await userEvent.type(await screen.findByLabelText('Họ tên'), 'Vũ Quang');
    await userEvent.click(screen.getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(sent(`PATCH ${REVIEW}/tasks/9`)).toEqual([{ member_id: 'm3' }]));
    expect(within(added).getByRole('combobox', { name: 'Người làm' })).toHaveDisplayValue('Vũ Quang');
  });

  it('suggests the project the meeting looks like', async () => {
    review.place = { project_id: PID, people: 2, terms: 1 };
    open();
    expect(await screen.findByText('Cuộc họp này giống dự án Mạng văn phòng')).toBeInTheDocument();
    expect(screen.getByText(/Trùng 2 thành viên, Trùng 1 thuật ngữ/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Chuyển vào dự án' }));
    await waitFor(() => expect(screen.queryByText(/giống dự án/)).not.toBeInTheDocument());
    expect(sent(`PATCH ${ONE}`)).toEqual([{ project_id: PID }]);
  });

  it('asks before it is written anew', async () => {
    review.stale = true;
    review.missing = [[60_000, 90_000]];
    open();
    expect(await screen.findByText(/Tên người nói hoặc ngày họp đã đổi/)).toHaveTextContent('Eve chưa đọc được lời họp từ 01:00 đến 01:30.');
    const again = within(screen.getByText(/Tên người nói hoặc ngày họp đã đổi/).closest('.note-warn') as HTMLElement).getByRole('button', { name: 'Viết lại bản nháp' });
    const no = answerConfirm(false);
    await userEvent.click(again);
    expect(no).toHaveBeenCalled();
    expect(sent(`POST ${REVIEW}`)).toEqual([]);
    answerConfirm(true);
    await userEvent.click(again);
    expect(await screen.findByText('Eve đang đọc lời họp')).toBeInTheDocument();
  });
});

describe('the draft on a phone', () => {
  it('has the words and the facts one tab away and one time in each task', async () => {
    asPhone();
    review.tasks = [task(1, 'Gọi bên điện', { lines: [2, 1] })];
    open(true);
    const first = await row('Gọi bên điện');
    expect(within(first).getAllByRole('button', { name: /Nghe từ/ })).toHaveLength(1);
    expect(first).toHaveTextContent('25/12');
    expect(first).not.toHaveTextContent('25/12/2026');
    await userEvent.click(screen.getByRole('tab', { name: 'Lời họp' }));
    expect(screen.getByText('Chào cả nhóm.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Duyệt, giao việc' })).not.toBeInTheDocument();
  });

  it('keeps what is being typed when it is turned', async () => {
    const turn = asTurningPhone();
    review.tasks = [task(1, 'Gọi bên điện')];
    open(true);
    await userEvent.click(await screen.findByRole('button', { name: 'Sửa: Quyết định' }));
    await userEvent.type(within(screen.getByRole('region', { name: 'Quyết định' })).getByRole('textbox'), ' Rồi báo lại.');
    turn(false);
    turn(true);
    expect(within(screen.getByRole('region', { name: 'Quyết định' })).getByRole('textbox')).toHaveValue('Dùng tạm đường cũ. Rồi báo lại.');
    const text = within(await row('Gọi bên điện')).getByRole('textbox', { name: 'Nội dung việc' });
    await userEvent.type(text, ' sớm');
    turn(false);
    turn(true);
    expect(within(screen.getByRole('region', { name: 'Việc cần làm' })).getByRole('textbox', { name: 'Nội dung việc' })).toHaveValue('Gọi bên điện sớm');
  });
});
