// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The words of a meeting (v0.1.30, part 2): the listening, the voices, the lines and the dictionary.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, asTurningPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import type { Meeting, Term, Voice, Words } from './api';
import { MeetingsPage } from './MeetingsPage';

const MID = 'a'.repeat(32);
const PID = 'b'.repeat(32);
const ONE = `/api/meetings/${MID}`;

const MEETING: Meeting = {
  id: MID,
  title: 'Họp tiến độ',
  kind: 'project',
  project_id: null,
  source: 'record',
  status: 'voices',
  error: null,
  consent_at: '2026-12-24T03:00:00Z',
  marks: [{ at_ms: 12_500, kind: 'decision' }],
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
const voice = (number: number, more: Partial<Voice> = {}): Voice => ({
  number,
  state: '',
  member_id: null,
  name: '',
  guess_member_id: null,
  guess_answered: 0,
  guess_introduced: false,
  alike: null,
  turns: 1,
  talk_ms: 60_000 / number,
  sample: number,
  ...more,
});
const line = (id: number, start: number, by: number | null, text: string) => ({ id, start_ms: start, end_ms: start + 4000, voice: by, text, edited: false });

let fetchApi: ReturnType<typeof routedFetch>;
let routes: Parameters<typeof routedFetch>[0] & object;
let meeting: Meeting;
let words: Words;
let terms: Term[];
let play: ReturnType<typeof vi.spyOn>;

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  setCsrfToken('t');
  meeting = MEETING;
  words = {
    voices: [
      voice(1, { guess_member_id: 'm1', guess_answered: 3 }),
      voice(2),
      voice(3, { alike: 1 }),
      voice(4, { talk_ms: 1500, state: 'unknown' }),
    ],
    lines: [line(1, 0, 1, 'Chào cả nhóm.'), line(2, 12_000, 2, 'Em báo tiến độ.'), line(3, 70_000, 3, 'Chiều nay xong.'), line(4, 90_000, 4, 'Vâng.')],
    missing: [],
  };
  terms = [];
  const one = () => jsonResponse(200, meeting);
  routes = {
    'GET /api/meetings': () => jsonResponse(200, { meetings: [meeting], limits: { max_minutes: 180, max_upload_bytes: 1, max_part_bytes: 1, audio_days: 30 } }),
    [`GET ${ONE}`]: one,
    [`GET ${ONE}/words`]: () => jsonResponse(200, words),
    [`POST ${ONE}/voices/confirm`]: () => {
      meeting = { ...meeting, status: 'text' };
      return one();
    },
    [`POST ${ONE}/listen`]: () => {
      meeting = { ...meeting, status: 'listening', progress: { done: 0, total: 3, checking: false } };
      return one();
    },
    [`PUT ${ONE}/lines/2`]: () => jsonResponse(204, null),
    'GET /api/meeting-members': () => jsonResponse(200, [BINH, AN]),
    'POST /api/meeting-members': (init) => jsonResponse(201, { ...BINH, ...(JSON.parse(init?.body as string) as object), id: 'm3' }),
    'GET /api/projects': () => jsonResponse(200, [{ id: PID, name: 'Mạng văn phòng' }]),
    'GET /api/meeting-terms': () => jsonResponse(200, terms),
    'POST /api/meeting-terms': (init) => {
      const term = { ...(JSON.parse(init?.body as string) as Omit<Term, 'id'>), id: 7 };
      terms = [term];
      return jsonResponse(201, term);
    },
    'DELETE /api/meeting-terms/7': () => {
      terms = [];
      return jsonResponse(204, null);
    },
  };
  for (const n of [1, 2, 3, 4]) routes[`PUT ${ONE}/voices/${n}`] = () => jsonResponse(204, null);
  fetchApi = routedFetch(routes);
  vi.stubGlobal('fetch', fetchApi.fn);
  play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined);
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  window.dispatchEvent(new Event('eve:sign-out')); // forgets what was typed
  setCsrfToken(null);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const sent = (route: string): unknown => {
  const [method, path] = route.split(' ');
  const call = [...fetchApi.fn.mock.calls].reverse().find(([input, init]) => String(input).endsWith(path ?? '') && (init?.method ?? 'GET') === method);
  return call && JSON.parse((call[1]?.body as string | undefined) ?? 'null');
};

function open(path = `/meetings/${MID}`, phone = false) {
  const page = (
    <Routes>
      <Route path="meetings/*" element={<MeetingsPage />} />
      <Route path="settings/models" element={<p>Trang Models</p>} />
    </Routes>
  );
  render(<MemoryRouter initialEntries={[path]}>{phone ? <PhoneScreen title="Cuộc họp">{page}</PhoneScreen> : page}</MemoryRouter>);
}

describe('the listening', () => {
  it('shows how far it is', async () => {
    meeting = { ...MEETING, status: 'listening', progress: { done: 1, total: 4, checking: false } };
    open();
    expect(await screen.findByText('Chuyển lời nói thành văn bản, đoạn 2/4')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Đã nghe 1 / 4 đoạn' }).children).toHaveLength(4);
  });

  it('says until when it waits, and why', async () => {
    meeting = {
      ...MEETING,
      status: 'listening',
      progress: { done: 1, total: 4, checking: false },
      wait_until: '2026-12-25T08:05:00Z',
      wait_reason: 'quota',
    };
    open();
    expect(await screen.findByText(/hết lượt miễn phí của Gemini hôm nay/)).toHaveTextContent('25/12/2026');
    expect(screen.getByText('Đang chờ')).toBeInTheDocument();
  });

  it('does not call a busy minute the end of the day', async () => {
    meeting = { ...MEETING, status: 'listening', progress: { done: 1, total: 4, checking: false }, wait_until: '2026-12-25T08:05:00Z', wait_reason: 'busy' };
    open();
    expect(await screen.findByText(/giới hạn số lượt trong một phút/)).toBeInTheDocument();
    expect(screen.queryByText(/hôm nay/)).not.toBeInTheDocument();
  });

  it('starts from a kept recording', async () => {
    meeting = { ...MEETING, status: 'saved' };
    open();
    await userEvent.click(await screen.findByRole('button', { name: 'Chuyển thành văn bản' }));
    expect(await screen.findByText('Eve đang nghe cuộc họp')).toBeInTheDocument();
    expect(sent(`POST ${ONE}/listen`)).toEqual({ missing: false });
  });

  it('leads to the page Models without a key', async () => {
    meeting = { ...MEETING, status: 'saved' };
    routes[`POST ${ONE}/listen`] = () => jsonResponse(409, { error: { code: 'conflict', message: 'x', details: { reason: 'no_key' } } });
    open();
    await userEvent.click(await screen.findByRole('button', { name: 'Chuyển thành văn bản' }));
    expect(await screen.findByText(/Chưa có khoá Gemini/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('link', { name: 'Mở trang Models' }));
    expect(screen.getByText('Trang Models')).toBeInTheDocument();
  });

  it('gives a reason it does not know a plain text', async () => {
    meeting = { ...MEETING, status: 'saved', words_error: 'something_new' };
    open();
    expect(await screen.findByText(/Có lỗi khi chuyển lời nói/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Làm lại' })).toBeInTheDocument();
  });

  it('offers nothing when the sound is gone', async () => {
    meeting = { ...MEETING, status: 'saved', has_audio: false, words_error: 'sound_gone' };
    open();
    expect(await screen.findByText(/đã xoá theo thời hạn trước khi/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Làm lại' })).not.toBeInTheDocument();
  });
});

describe('the voices', () => {
  it('offers a name but fills none in, and confirms when all have one', async () => {
    open();
    const first = await screen.findByLabelText('Người của giọng 1');
    expect(first).toHaveValue('');
    const done = screen.getByRole('button', { name: 'Xác nhận, xem lời họp' });
    expect(done).toBeDisabled();
    expect(screen.getByText('Còn 3 giọng chưa có tên')).toBeInTheDocument();
    await userEvent.click(await screen.findByRole('button', { name: 'Đúng là Lê An' }));
    expect(first).toHaveValue('m1');
    expect(sent(`PUT ${ONE}/voices/1`)).toEqual({ state: 'member', member_id: 'm1' });
    // The voice that may be the same person can now be given the same name.
    await userEvent.click(screen.getByRole('button', { name: 'Gộp vào Lê An' }));
    expect(sent(`PUT ${ONE}/voices/3`)).toEqual({ state: 'member', member_id: 'm1' });
    await userEvent.selectOptions(screen.getByLabelText('Người của giọng 2'), 'guest');
    expect(screen.getByText('2 người, đã đủ tên')).toBeInTheDocument();
    await userEvent.click(done);
    expect(await screen.findByText('Chào cả nhóm.')).toBeInTheDocument();
    expect(screen.getAllByText('Lê An', { selector: 'b' })).toHaveLength(2);
    expect(screen.getByText('Khách', { selector: 'b' })).toBeInTheDocument();
  });

  it('waits for the last name before it confirms, and does not when it was refused', async () => {
    let answer: (response: Response) => void = () => undefined;
    open();
    await userEvent.click(await screen.findByRole('button', { name: 'Đúng là Lê An' }));
    await userEvent.click(screen.getByRole('button', { name: 'Gộp vào Lê An' }));
    const good = routes[`PUT ${ONE}/voices/2`];
    routes[`PUT ${ONE}/voices/2`] = () => new Promise<Response>((resolve) => (answer = resolve)) as never;
    const done = screen.getByRole('button', { name: 'Xác nhận, xem lời họp' });
    await userEvent.selectOptions(screen.getByLabelText('Người của giọng 2'), 'guest');
    await userEvent.click(done);
    expect(sent(`POST ${ONE}/voices/confirm`)).toBeUndefined();
    answer(jsonResponse(500, { error: { code: 'internal', message: 'hỏng', details: {} } }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByLabelText('Người của giọng 2')).toHaveValue('');
    expect(sent(`POST ${ONE}/voices/confirm`)).toBeUndefined();
    routes[`PUT ${ONE}/voices/2`] = good as never;
    await userEvent.selectOptions(screen.getByLabelText('Người của giọng 2'), 'guest');
    await waitFor(() => expect(done).toBeEnabled());
    await userEvent.click(done);
    expect(await screen.findByText('Chào cả nhóm.')).toBeInTheDocument();
  });

  it('takes a name back that the server refused', async () => {
    routes[`PUT ${ONE}/voices/2`] = () => jsonResponse(404, { error: { code: 'not_found', message: 'x', details: {} } });
    open();
    const select = await screen.findByLabelText('Người của giọng 2');
    await waitFor(() => expect(within(select).getByRole('option', { name: 'Trần Bình' })).toBeInTheDocument());
    await userEvent.selectOptions(select, 'm2');
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(select).toHaveValue('');
  });

  it('plays a sample and stops where the line ends', async () => {
    open();
    await userEvent.click(await screen.findByRole('button', { name: 'Nghe thử giọng 2' }));
    const audio = document.querySelector('audio') as HTMLAudioElement;
    expect(audio.currentTime).toBe(12);
    expect(play).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: 'Dừng nghe' })).toBeInTheDocument();
    audio.currentTime = 16.1;
    fireEvent.timeUpdate(audio);
    fireEvent.pause(audio);
    expect(screen.getByRole('button', { name: 'Nghe thử giọng 2' })).toBeInTheDocument();
  });

  it('is one row a voice with a sheet on a phone, and adds someone new', async () => {
    asPhone();
    open(undefined, true);
    await userEvent.click(await screen.findByRole('button', { name: /Giọng 1:.*Eve gợi ý: Lê An/ }));
    const sheet = screen.getByRole('dialog', { name: 'Giọng 1 là ai?' });
    await userEvent.click(within(sheet).getByRole('button', { name: /Lê An/ }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(sent(`PUT ${ONE}/voices/1`)).toEqual({ state: 'member', member_id: 'm1' });
    await userEvent.click(screen.getByRole('button', { name: /Giọng 2:/ }));
    await userEvent.click(screen.getByRole('button', { name: 'Thêm người vào danh bạ' }));
    await userEvent.type(screen.getByLabelText('Họ tên'), 'Vũ Quang');
    await userEvent.click(screen.getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(sent(`PUT ${ONE}/voices/2`)).toEqual({ state: 'member', member_id: 'm3' }));
    expect(await screen.findByRole('button', { name: /Giọng 2:.*Vũ Quang/ })).toBeInTheDocument();
  });

  it('changes a name later, never back to none', async () => {
    meeting = { ...MEETING, status: 'text' };
    words.voices = [voice(1, { state: 'member', member_id: 'gone', name: 'Người cũ' })];
    open();
    await screen.findByText('Chào cả nhóm.');
    await userEvent.click(screen.getByRole('button', { name: 'Sửa người nói' }));
    const select = await screen.findByLabelText('Người của giọng 1');
    expect(within(select).queryByRole('option', { name: 'Chọn người' })).not.toBeInTheDocument();
    // Removed from the directory since: the name the meeting kept is still there.
    expect(select).toHaveDisplayValue('Người cũ');
    await userEvent.click(screen.getByRole('button', { name: 'Xong' }));
    expect(await screen.findByText('Chào cả nhóm.')).toBeInTheDocument();
  });
});

describe('the words', () => {
  beforeEach(() => {
    meeting = { ...MEETING, status: 'text' };
    words.voices = [voice(1, { state: 'member', member_id: 'm1', name: 'Lê An' }), voice(2, { state: 'unknown' })];
  });

  /** On the tab of the words; without it the meeting opens at what Eve found in them. */
  const openWords = (phone = false) => open(`/meetings/${MID}?tab=words`, phone);

  it('plays from a line and lights the one being heard', async () => {
    openWords();
    await userEvent.click(await screen.findByRole('button', { name: 'Nghe từ 00:12' }));
    const audio = document.querySelector('audio') as HTMLAudioElement;
    expect(audio.currentTime).toBe(12);
    const row = screen.getByText('Em báo tiến độ.').closest('li') as HTMLElement;
    expect(row).toHaveAttribute('aria-current', 'true');
    expect(row).toHaveTextContent('Quyết định');
    expect(row).toHaveTextContent('Chưa rõ người nói');
    audio.currentTime = 71;
    fireEvent.timeUpdate(audio);
    expect(row).not.toHaveAttribute('aria-current');
    expect(screen.getByText('Chiều nay xong.').closest('li')).toHaveAttribute('aria-current', 'true');
  });

  it('corrects a line with Enter and leaves it with Esc', async () => {
    openWords();
    const edit = await screen.findByRole('button', { name: 'Sửa câu lúc 00:12' });
    await userEvent.click(edit);
    await userEvent.type(screen.getByLabelText('Nội dung câu nói'), ' thừa{Escape}');
    expect(screen.getByText('Em báo tiến độ.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Sửa câu lúc 00:12' }));
    const box = screen.getByLabelText('Nội dung câu nói');
    expect(box).toHaveValue('Em báo tiến độ.');
    await userEvent.clear(box);
    await userEvent.type(box, 'Em  báo cáo.{Enter}');
    expect(await screen.findByText('Em báo cáo.')).toBeInTheDocument();
    expect(sent(`PUT ${ONE}/lines/2`)).toEqual({ text: 'Em báo cáo.' });
    expect(screen.getByText('đã sửa')).toBeInTheDocument();
  });

  it('keeps what was typed when the line is refused, and when the phone is turned', async () => {
    const turn = asTurningPhone();
    routes[`PUT ${ONE}/lines/2`] = () => jsonResponse(500, { error: { code: 'internal', message: 'hỏng', details: {} } });
    openWords(true);
    await userEvent.click(await screen.findByRole('button', { name: 'Em báo tiến độ.' }));
    const box = screen.getByLabelText('Nội dung câu nói');
    await userEvent.clear(box);
    await userEvent.type(box, 'Câu mới');
    turn(false);
    expect(screen.getByLabelText('Nội dung câu nói')).toHaveValue('Câu mới');
    turn(true);
    await userEvent.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByText(/Chưa làm được/)).toBeInTheDocument();
    expect(screen.getByLabelText('Nội dung câu nói')).toHaveValue('Câu mới');
  });

  it('shows what was not heard in its place and hears only that again', async () => {
    words.missing = [[20_000, 60_000]];
    openWords();
    const gap = (await screen.findByText('Chưa nghe được từ 00:20 đến 01:00.')).closest('li') as HTMLElement;
    expect(gap.previousElementSibling).toHaveTextContent('Em báo tiến độ.');
    expect(gap.nextElementSibling).toHaveTextContent('Chiều nay xong.');
    await userEvent.click(within(gap).getByRole('button', { name: 'Nghe lại đoạn này' }));
    expect(await screen.findByText('Eve đang nghe cuộc họp')).toBeInTheDocument();
    expect(sent(`POST ${ONE}/listen`)).toEqual({ missing: true });
  });

  it('asks before a draft is written anew for it, and offers it no more once approved', async () => {
    words.missing = [[20_000, 60_000]];
    meeting = { ...meeting, status: 'draft' };
    openWords();
    const no = answerConfirm(false);
    await userEvent.click(await screen.findByRole('button', { name: 'Nghe lại đoạn này' }));
    await waitFor(() => expect(no.mock.calls[0]?.[0].body).toContain('được viết lại từ đầu'));
    expect(sent(`POST ${ONE}/listen`)).toBeUndefined();
    cleanup();
    meeting = { ...meeting, status: 'approved' };
    openWords();
    expect(await screen.findByText('Chưa nghe được từ 00:20 đến 01:00.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Nghe lại đoạn này' })).not.toBeInTheDocument();
  });

  it('asks before everything is heard again', async () => {
    const answer = answerConfirm(false);
    openWords();
    await screen.findByText('Chào cả nhóm.');
    await userEvent.click(screen.getByRole('button', { name: 'Nghe lại từ ghi âm' }));
    expect(answer).toHaveBeenCalled();
    expect(sent(`POST ${ONE}/listen`)).toBeUndefined();
  });

  it('can be read while voices have no name yet, and leads back to them', async () => {
    meeting = { ...MEETING, status: 'voices' };
    words.voices = [voice(1)];
    openWords();
    await screen.findByLabelText('Người của giọng 1');
    await userEvent.click(screen.getByRole('button', { name: 'Xem lời họp' }));
    expect(await screen.findByText('Giọng 1', { selector: 'b' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Xác nhận người nói' }));
    expect(await screen.findByLabelText('Người của giọng 1')).toBeInTheDocument();
  });

  it('has the player under the tabs on a phone, and the rest in "Thông tin"', async () => {
    asPhone();
    openWords(true);
    expect(await screen.findByRole('button', { name: 'Em báo tiến độ.' })).toBeVisible();
    await userEvent.click(screen.getByRole('tab', { name: 'Thông tin' }));
    expect(screen.getByText('Đã đánh dấu')).toBeInTheDocument();
    expect(screen.getByText('Em báo tiến độ.')).not.toBeVisible();
    expect(screen.getByRole('button', { name: 'Nghe ghi âm' })).toBeInTheDocument();
  });
});

describe('the dictionary', () => {
  it('adds a term of a project and removes it', async () => {
    answerConfirm(true);
    open('/meetings?tab=dict');
    expect(await screen.findByText('Chưa có từ nào.')).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole('button', { name: 'Thêm từ' })[0] as HTMLElement);
    await userEvent.type(screen.getByLabelText('Viết đúng'), 'FortiGate');
    await userEvent.type(screen.getByLabelText(/Hay nghe nhầm thành/), 'pho ti gết, x');
    await userEvent.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(screen.getByRole('alert')).toHaveTextContent('từ 2 đến 80 ký tự');
    await userEvent.type(screen.getByLabelText(/Hay nghe nhầm thành/), '{Backspace}phoóc ti');
    await userEvent.selectOptions(screen.getByLabelText('Dùng cho'), PID);
    await userEvent.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByText('Hay nghe nhầm: pho ti gết, phoóc ti')).toBeInTheDocument();
    expect(sent('POST /api/meeting-terms')).toEqual({ word: 'FortiGate', heard: ['pho ti gết', 'phoóc ti'], project_id: PID });
    await userEvent.click(screen.getByRole('button', { name: 'Xoá từ FortiGate' }));
    expect(await screen.findByText('Chưa có từ nào.')).toBeInTheDocument();
  });

  it('says that a term is there already', async () => {
    routes['POST /api/meeting-terms'] = () => jsonResponse(409, { error: { code: 'conflict', message: 'x', details: { reason: 'same_term' } } });
    asPhone();
    open('/meetings?tab=dict', true);
    await userEvent.click(await screen.findByRole('button', { name: 'Thêm từ' }));
    await userEvent.type(screen.getByLabelText('Viết đúng'), 'Eve');
    await userEvent.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Từ này đã có trong từ điển.');
  });
});
