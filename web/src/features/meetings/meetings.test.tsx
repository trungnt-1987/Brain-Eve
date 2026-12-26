// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, asTurningPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import { LoginPage } from '../../pages/LoginPage';
import { fromField, toField } from '../../ui/datetime';
import type { Meeting } from './api';
import { clock, shortClock } from './common';
import { addMark, currentLive, drop, finishLive, goOn, pauseLive, resumeLive, startLive } from './live';
import { MeetingsPage } from './MeetingsPage';
import { ProjectMeetings } from './ProjectMeetings';

const MID = 'a'.repeat(32);
const PID = 'b'.repeat(32);

const MEETING: Meeting = {
  id: MID,
  title: 'Họp tiến độ',
  kind: 'project',
  project_id: PID,
  source: 'record',
  status: 'saved',
  error: null,
  consent_at: '2026-12-24T03:00:00Z',
  marks: [{ at_ms: 65_000, kind: 'decision' }],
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
const LIMITS = { max_minutes: 180, max_upload_bytes: 10 * 1024 * 1024, max_part_bytes: 32 * 1024 * 1024, audio_days: 30 };
const MEMBER = { id: 'm1', name: 'Lê An', role: 'Kỹ thuật', email: 'an@example.com', project_ids: [PID], zalo: null };

let fetchApi: ReturnType<typeof routedFetch>;
/** What the server answers; a test puts its own answer in place of one. */
let routes: Parameters<typeof routedFetch>[0] & object;
let meetings: Meeting[];
/** Bodies of the pieces that arrived, by "take/seq". */
let parts: Map<string, number>;

const urlOf = (input: unknown) => String(input);

function setMeetings(...rows: Meeting[]) {
  meetings = rows;
}

/** The recorder of the browser: ``hear`` hands over a slice as the real one does every few seconds. */
class FakeRecorder extends EventTarget {
  static last: FakeRecorder;
  static isTypeSupported = (type: string) => type.startsWith('audio/webm');
  state: RecordingState = 'inactive';
  ondataavailable: ((event: { data: Blob }) => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(readonly stream: MediaStream) {
    super();
    FakeRecorder.last = this;
  }
  start() {
    this.state = 'recording';
  }
  pause() {
    this.state = 'paused';
  }
  resume() {
    this.state = 'recording';
  }
  requestData() {
    this.hear('phần dở');
  }
  hear(text: string) {
    this.ondataavailable?.({ data: new Blob([text]) });
  }
  stop() {
    this.state = 'inactive';
    this.hear('cuối');
    this.dispatchEvent(new Event('stop'));
  }
}

class FakeTrack extends EventTarget {
  label = 'Micro bàn';
  stop = vi.fn();
}
let track: FakeTrack;
const stream = () => ({ getTracks: () => [track], getAudioTracks: () => [track] }) as unknown as MediaStream;
let getUserMedia: ReturnType<typeof vi.fn>;

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  setCsrfToken('t');
  setMeetings(MEETING);
  parts = new Map();
  track = new FakeTrack();
  getUserMedia = vi.fn(() => Promise.resolve(stream()));
  vi.stubGlobal('MediaRecorder', FakeRecorder);
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia } });
  const one = () => jsonResponse(200, meetings.find((m) => m.id === MID));
  routes = {
    'GET /api/meetings': () => jsonResponse(200, { meetings, limits: LIMITS }),
    'GET /api/meetings?deleted=true': () =>
      jsonResponse(200, { meetings: [{ ...MEETING, title: 'Họp cũ', deleted_at: '2026-12-24T04:00:00Z', purge_at: '2027-01-23T04:00:00Z' }], limits: LIMITS }),
    [`GET /api/meetings/${MID}`]: one,
    [`PATCH /api/meetings/${MID}`]: (init) => {
      setMeetings({ ...MEETING, ...(JSON.parse(init?.body as string) as Partial<Meeting>) });
      return one();
    },
    [`DELETE /api/meetings/${MID}`]: () => jsonResponse(204, null),
    [`POST /api/meetings/${MID}/restore`]: one,
    [`DELETE /api/meetings/${MID}/trash`]: () => jsonResponse(204, null),
    [`POST /api/meetings/${MID}/retry`]: () => {
      setMeetings({ ...MEETING, status: 'processing' });
      return one();
    },
    [`POST /api/meetings/${MID}/takes`]: () => jsonResponse(201, { take: 1 }),
    [`PUT /api/meetings/${MID}/marks`]: () => jsonResponse(204, null),
    [`POST /api/meetings/${MID}/finish`]: () => {
      setMeetings({ ...MEETING, status: 'processing' });
      return one();
    },
    'POST /api/meetings': (init) => {
      const body = JSON.parse(init?.body as string) as { title: string; upload?: { size: number; name: string } };
      setMeetings({
        ...MEETING,
        title: body.title,
        status: body.upload ? 'uploading' : 'recording',
        source: body.upload ? 'upload' : 'record',
        file_name: body.upload?.name ?? null,
        file_bytes: body.upload?.size ?? 0,
        duration_ms: 0,
        marks: [],
      });
      return jsonResponse(201, meetings[0]);
    },
    'GET /api/meeting-members': () => jsonResponse(200, [MEMBER]),
    'POST /api/meeting-members': (init) => jsonResponse(201, { ...MEMBER, ...(JSON.parse(init?.body as string) as object), id: 'm2' }),
    'GET /api/projects': () => jsonResponse(200, [{ id: PID, name: 'Mạng văn phòng' }]),
  };
  for (const seq of [0, 1, 2, 3, 4])
    routes[`PUT /api/meetings/${MID}/takes/1/parts/${seq}`] = (init) => {
      parts.set(`1/${seq}`, (init?.body as Blob).size);
      return jsonResponse(204, null);
    };
  fetchApi = routedFetch(routes);
  vi.stubGlobal('fetch', fetchApi.fn);
});

afterEach(() => {
  drop();
  window.dispatchEvent(new Event('eve:sign-out')); // forgets what was typed
  localStorage.clear();
  Reflect.deleteProperty(navigator, 'locks');
  setCsrfToken(null);
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const bodyOf = (route: string) => {
  const [method, path] = route.split(' ');
  const call = [...fetchApi.fn.mock.calls].reverse().find(([input, init]) => urlOf(input).split('?')[0]?.endsWith(path ?? '') && (init?.method ?? 'GET') === method);
  return JSON.parse((call?.[1]?.body as string | undefined) ?? 'null') as unknown;
};

function open(path = '/meetings', phone = false) {
  const page = (
    <Routes>
      <Route path="meetings/*" element={<MeetingsPage />} />
    </Routes>
  );
  render(<MemoryRouter initialEntries={[path]}>{phone ? <PhoneScreen title="Cuộc họp">{page}</PhoneScreen> : page}</MemoryRouter>);
}

const locks = (...held: string[]) =>
  Object.defineProperty(navigator, 'locks', { configurable: true, value: { request: () => Promise.resolve(), query: () => Promise.resolve({ held: held.map((name) => ({ name })) }) } });

describe('the list', () => {
  it('shows name, length, place and state, and filters by place', async () => {
    setMeetings(MEETING, { ...MEETING, id: 'c'.repeat(32), title: 'Giao ban tuần', project_id: null, status: 'failed' });
    open();
    const row = await screen.findByRole('link', { name: /Họp tiến độ/ });
    expect(row).toHaveAttribute('href', `/meetings/${MID}`);
    expect(row).toHaveTextContent('10:00');
    expect(row).toHaveTextContent('Đã lưu ghi âm');
    await waitFor(() => expect(row).toHaveTextContent('Mạng văn phòng'));
    expect(screen.getByRole('link', { name: /Giao ban tuần/ })).toHaveTextContent('Chưa đọc được');
    await userEvent.click(screen.getByRole('button', { name: 'Họp chung' }));
    expect(screen.queryByText('Họp tiến độ')).not.toBeInTheDocument();
    expect(screen.getByText('Giao ban tuần')).toBeInTheDocument();
  });

  it('restores from the trash', async () => {
    open();
    await userEvent.click(await screen.findByRole('button', { name: 'Thùng rác' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Khôi phục: Họp cũ' }));
    await waitFor(() => expect(fetchApi.fn.mock.calls.some(([u]) => urlOf(u).endsWith('/restore'))).toBe(true));
  });

  it('deletes for good from the trash, after asking', async () => {
    open();
    const ask = answerConfirm(false, true);
    const purged = () => fetchApi.fn.mock.calls.some(([u, init]) => urlOf(u).endsWith(`/${MID}/trash`) && init?.method === 'DELETE');
    await userEvent.click(await screen.findByRole('button', { name: 'Thùng rác' }));
    const button = await screen.findByRole('button', { name: 'Xoá hẳn: Họp cũ' });
    await userEvent.click(button);
    expect(ask.mock.calls[0]?.[0]).toMatchObject({ title: 'Xoá hẳn “Họp cũ”?', tone: 'danger' });
    expect(purged()).toBe(false);
    await userEvent.click(button);
    await waitFor(() => expect(purged()).toBe(true));
  });

  it('keeps people without accounts', async () => {
    open('/meetings?tab=members');
    expect(await screen.findByText('an@example.com')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Thêm thành viên' }));
    const box = screen.getByRole('dialog', { name: 'Thêm thành viên' });
    await userEvent.type(within(box).getByLabelText('Họ tên'), 'Trần Bình');
    await userEvent.click(within(box).getByRole('button', { name: 'Mạng văn phòng' }));
    await userEvent.click(within(box).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(bodyOf('POST /api/meeting-members')).toEqual({ name: 'Trần Bình', role: '', email: '', project_ids: [PID], zalo: null });
  });

  it('shows a project its own meetings only', async () => {
    setMeetings(MEETING, { ...MEETING, id: 'c'.repeat(32), title: 'Giao ban tuần', project_id: null });
    render(
      <MemoryRouter>
        <ProjectMeetings project={{ id: PID, name: 'Mạng văn phòng', archived: false }} />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Họp tiến độ')).toBeInTheDocument();
    expect(screen.queryByText('Giao ban tuần')).not.toBeInTheDocument();
  });
});

describe('a new meeting', () => {
  it('keeps its name when the page is left, but not the agreement', async () => {
    open('/meetings/new');
    const name = await screen.findByLabelText('Tên cuộc họp');
    await userEvent.clear(name);
    await userEvent.type(name, 'Họp khách hàng');
    await userEvent.click(screen.getByRole('checkbox'));
    cleanup();
    open('/meetings/new');
    expect(await screen.findByLabelText('Tên cuộc họp')).toHaveValue('Họp khách hàng');
    expect(screen.getByRole('checkbox')).not.toBeChecked();
  });

  it('keeps place, kind and people too, for each project its own', async () => {
    open(`/meetings/new?project=${PID}`);
    await userEvent.click(await screen.findByRole('button', { name: /Lê An/ }));
    cleanup();
    open('/meetings/new');
    expect(await screen.findByRole('button', { name: /Lê An/ })).toHaveAttribute('aria-pressed', 'false');
    cleanup();
    open(`/meetings/new?project=${PID}`);
    expect(await screen.findByRole('button', { name: /Lê An/ })).toHaveAttribute('aria-pressed', 'true');
  });

  it('has another project chosen when the one it had is gone', async () => {
    open('/meetings/new');
    await userEvent.click(await screen.findByRole('button', { name: 'Một dự án' }));
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Chọn dự án' })).toHaveDisplayValue('Mạng văn phòng'));
    cleanup();
    routes['GET /api/projects'] = () => jsonResponse(200, [{ id: 'e'.repeat(32), name: 'Dự án khác' }]);
    open('/meetings/new');
    await userEvent.click(await screen.findByRole('checkbox'));
    const choice = await screen.findByRole('combobox', { name: 'Chọn dự án' });
    await within(choice).findByRole('option', { name: 'Dự án khác' });
    expect(choice).toHaveDisplayValue('Chọn dự án');
    expect(screen.getByRole('button', { name: 'Bắt đầu ghi' })).toBeDisabled();
    await userEvent.selectOptions(choice, 'Dự án khác');
    expect(screen.getByRole('button', { name: 'Bắt đầu ghi' })).toBeEnabled();
  });

  it('forgets someone who was removed from the directory since', async () => {
    open('/meetings/new');
    await userEvent.click(await screen.findByRole('button', { name: /Lê An/ }));
    cleanup();
    routes['GET /api/meeting-members'] = () => jsonResponse(200, [{ ...MEMBER, id: 'm7', name: 'Vũ Quang' }]);
    open('/meetings/new');
    await screen.findByRole('button', { name: /Vũ Quang/ });
    await userEvent.click(screen.getByRole('checkbox'));
    await userEvent.click(screen.getByRole('button', { name: 'Bắt đầu ghi' }));
    await waitFor(() => expect(bodyOf('POST /api/meetings')).toMatchObject({ member_ids: [] }));
  });

  it('starts only after everyone agreed, in the chosen project', async () => {
    open(`/meetings/new?project=${PID}`);
    const start = await screen.findByRole('button', { name: 'Bắt đầu ghi' });
    expect(start).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Tải tệp ghi âm lên' })).toBeDisabled();
    await userEvent.click(await screen.findByRole('button', { name: 'Lê An' }));
    await userEvent.click(screen.getByRole('checkbox'));
    await userEvent.click(start);
    expect(await screen.findByText('Đang ghi')).toBeInTheDocument();
    expect(bodyOf('POST /api/meetings')).toMatchObject({ project_id: PID, member_ids: ['m1'], consent: true, kind: 'project' });
    expect(screen.getByText(/Micro bàn/)).toBeInTheDocument();
  });

  it('makes no meeting when the microphone is refused', async () => {
    getUserMedia.mockRejectedValue(new DOMException('no', 'NotAllowedError'));
    open('/meetings/new');
    await userEvent.click(await screen.findByRole('checkbox'));
    await userEvent.click(screen.getByRole('button', { name: 'Bắt đầu ghi' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('chưa được phép dùng micro');
    expect(fetchApi.fn.mock.calls.some(([, init]) => init?.method === 'POST')).toBe(false);
  });

  it('refuses a file that is too large, or that is no recording, and keeps the form', async () => {
    open('/meetings/new');
    await userEvent.click(await screen.findByRole('checkbox'));
    const picker = screen.getByLabelText('Tải tệp ghi âm lên', { selector: 'input' });
    const big = new File(['x'], 'dai.mp3', { type: 'audio/mpeg' });
    Object.defineProperty(big, 'size', { value: 20_000_000 });
    await userEvent.upload(picker, big);
    expect(await screen.findByRole('alert')).toHaveTextContent('lớn hơn mức tối đa 10 MB');
    routes['POST /api/meetings'] = () =>
      jsonResponse(422, { error: { code: 'invalid_meeting', message: 'no', request_id: 'r', details: { field: 'format' } } });
    await userEvent.upload(picker, new File(['chữ'], 'sai.mp3', { type: 'audio/mpeg' }));
    await userEvent.click(await screen.findByRole('button', { name: 'Tải lên' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Eve không đọc được loại tệp này'));
    expect(screen.getByRole('checkbox')).toBeChecked();
  });

  it('asks before a corrected time of the file is lost, and only then', async () => {
    open('/meetings/new');
    const picker = await screen.findByLabelText('Tải tệp ghi âm lên', { selector: 'input' });
    await userEvent.click(screen.getByRole('checkbox'));
    const ask = answerConfirm(true);
    const file = new File(['x'], 'hop.mp3', { type: 'audio/mpeg' });
    await userEvent.upload(picker, file);
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(ask).not.toHaveBeenCalled();
    await userEvent.upload(picker, file);
    fireEvent.change(await screen.findByLabelText('Họp lúc'), { target: { value: '2026-12-19T14:00' } });
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(ask).toHaveBeenCalledOnce());
  });

  it('sends a file in pieces and finishes', async () => {
    open('/meetings/new');
    await userEvent.click(await screen.findByRole('checkbox'));
    const file = new File([new Uint8Array(9 * 1024 * 1024)], 'hop.mp3', { type: 'audio/mpeg', lastModified: Date.parse('2026-12-20T07:30:00Z') });
    await userEvent.upload(screen.getByLabelText('Tải tệp ghi âm lên', { selector: 'input' }), file);
    const box = await screen.findByRole('dialog', { name: 'Tải tệp ghi âm lên' });
    expect(box).toHaveTextContent('hop.mp39 MB');
    const held = within(box).getByLabelText('Họp lúc');
    expect(held).toHaveValue(toField('2026-12-20T07:30:00Z'));
    fireEvent.change(held, { target: { value: '2026-12-19T14:00' } });
    await userEvent.click(within(box).getByRole('button', { name: 'Tải lên' }));
    await waitFor(() => expect(bodyOf(`POST /api/meetings/${MID}/finish`)).toEqual({ takes: [{ take: 1, parts: 3 }], accept_missing: false }));
    expect([...parts.values()].reduce((a, b) => a + b, 0)).toBe(file.size);
    expect(await screen.findByText('Eve đang xử lý ghi âm')).toBeInTheDocument();
    expect(bodyOf('POST /api/meetings')).toMatchObject({ title: 'Cuộc họp 19/12/2026 14:00', upload: { name: 'hop.mp3', held_at: fromField('2026-12-19T14:00') } });
  });
});

describe('a file that was not sent to the end', () => {
  const size = 9 * 1024 * 1024;
  const open9 = async (name: string) => {
    setMeetings({ ...MEETING, status: 'uploading', source: 'upload', file_name: 'hop.mp3', file_bytes: size, duration_ms: 0, received: [0] });
    open(`/meetings/${MID}`);
    await screen.findByText('Tệp chưa tải lên xong');
    await userEvent.upload(screen.getByLabelText('Chọn lại tệp', { selector: 'input' }), new File([new Uint8Array(size)], name, { type: 'audio/mpeg' }));
  };

  it('goes on with the same file', async () => {
    await open9('hop.mp3');
    expect(await screen.findByText('Eve đang xử lý ghi âm')).toBeInTheDocument();
    // The first piece once more, to be compared, then what was missing.
    expect([...parts.keys()]).toEqual(['1/0', '1/1', '1/2']);
  });

  it('takes no other file of the same size', async () => {
    routes[`PUT /api/meetings/${MID}/takes/1/parts/0`] = () =>
      jsonResponse(409, { error: { code: 'conflict', message: 'another piece', request_id: 'r', details: { take: 1, seq: 0 } } });
    await open9('khac.mp3');
    expect(await screen.findByRole('alert')).toHaveTextContent('Đây không phải tệp ban đầu. Chọn đúng tệp hop.mp3.');
    expect(parts.size).toBe(0);
  });

  it('says that the disk of the server is full', async () => {
    let full = true;
    routes[`PUT /api/meetings/${MID}/takes/1/parts/1`] = () =>
      full ? jsonResponse(507, { error: { code: 'disk_full', message: 'full', request_id: 'r', details: {} } }) : jsonResponse(204, null);
    await open9('hop.mp3');
    expect(await screen.findByText(/Máy chủ sắp hết dung lượng. Tự gửi tiếp/)).toBeInTheDocument();
    full = false;
    window.dispatchEvent(new Event('online')); // no need to wait for the next try
    expect(await screen.findByText('Eve đang xử lý ghi âm')).toBeInTheDocument();
  });
});

describe('the recording', () => {
  const fresh = () => ({ ...MEETING, status: 'recording' as const, duration_ms: 0, marks: [] });

  it('sends each slice in order, marks moments and ends with the last one', async () => {
    setMeetings(fresh());
    await startLive(fresh(), stream(), 180);
    FakeRecorder.last.hear('một');
    FakeRecorder.last.hear('hai');
    addMark('important');
    await waitFor(() => expect(currentLive()?.waiting).toBe(0));
    pauseLive();
    expect(currentLive()?.phase).toBe('paused');
    resumeLive();
    const done = await finishLive();
    expect(done?.status).toBe('processing');
    expect([...parts.keys()]).toEqual(['1/0', '1/1', '1/2']);
    expect(bodyOf(`POST /api/meetings/${MID}/finish`)).toEqual({ takes: [{ take: 1, parts: 3 }], accept_missing: false });
    expect((bodyOf(`PUT /api/meetings/${MID}/marks`) as { marks: unknown[] }).marks).toHaveLength(1);
    expect(track.stop).toHaveBeenCalled();
    expect(currentLive()).toBeNull();
  });

  it('goes on without a network and sends what waited when it is back', async () => {
    let online = false;
    routes[`PUT /api/meetings/${MID}/takes/1/parts/0`] = (init) => {
      if (!online) throw new TypeError('offline');
      parts.set('1/0', (init?.body as Blob).size);
      return jsonResponse(204, null);
    };
    await startLive(fresh(), stream(), 180);
    FakeRecorder.last.hear('một');
    FakeRecorder.last.hear('hai');
    await waitFor(() => expect(currentLive()).toMatchObject({ phase: 'recording', offline: true, waiting: 2 }));
    online = true;
    window.dispatchEvent(new Event('online'));
    await waitFor(() => expect(currentLive()).toMatchObject({ offline: false, waiting: 0 }));
    expect([...parts.keys()]).toEqual(['1/0', '1/1']);
  });

  it.each([404, 409, 413])('keeps a piece that something else than Eve answered with %i, and sends it again', async (status) => {
    let up = false;
    routes[`PUT /api/meetings/${MID}/takes/1/parts/0`] = (init) => {
      if (!up) return new Response('<h1>nginx</h1>', { status });
      parts.set('1/0', (init?.body as Blob).size);
      return jsonResponse(204, null);
    };
    await startLive(fresh(), stream(), 180);
    FakeRecorder.last.hear('một');
    await waitFor(() => expect(currentLive()).toMatchObject({ phase: 'recording', waiting: 1 }));
    expect(currentLive()?.over).toBe(false);
    expect(track.stop).not.toHaveBeenCalled();
    up = true;
    window.dispatchEvent(new Event('online'));
    await waitFor(() => expect(currentLive()?.waiting).toBe(0));
    expect([...parts.keys()]).toEqual(['1/0']);
  });

  it('says that the disk of the server is full and keeps recording', async () => {
    routes[`PUT /api/meetings/${MID}/takes/1/parts/0`] = () =>
      jsonResponse(507, { error: { code: 'disk_full', message: 'full', request_id: 'r', details: {} } });
    await startLive(fresh(), stream(), 180);
    FakeRecorder.last.hear('một');
    await waitFor(() => expect(currentLive()).toMatchObject({ phase: 'recording', problem: 'full', waiting: 1 }));
  });

  it('stops when the meeting was ended elsewhere and hands over what was not sent', async () => {
    const closed = () => jsonResponse(409, { error: { code: 'conflict', message: 'closed', request_id: 'r', details: { status: 'processing' } } });
    let over = false;
    const works = routes[`PUT /api/meetings/${MID}/takes/1/parts/0`];
    routes[`PUT /api/meetings/${MID}/takes/1/parts/0`] = (init) => (over ? closed() : works?.(init) ?? closed());
    for (const seq of [1, 2, 3]) routes[`PUT /api/meetings/${MID}/takes/1/parts/${seq}`] = closed;
    setMeetings(fresh());
    await startLive(fresh(), stream(), 180);
    open(`/meetings/${MID}`);
    FakeRecorder.last.hear('đầu.');
    await waitFor(() => expect(parts.size).toBe(1));
    over = true;
    FakeRecorder.last.hear('hai.');
    await waitFor(() => expect(currentLive()?.unsent).not.toBeNull());
    expect(track.stop).toHaveBeenCalled();
    // The first piece tells a player how to read the others, so it goes with them.
    const file = currentLive()?.unsent?.files[0];
    expect(await file?.text()).toBe('đầu.hai.cuối');
    expect(await screen.findByText(/chỉ có trên trình duyệt này/)).toBeInTheDocument();
    const no = answerConfirm(false);
    await userEvent.click(screen.getByRole('button', { name: 'Quay lại danh sách' }));
    await waitFor(() => expect(no).toHaveBeenCalledOnce());
    expect(currentLive()).not.toBeNull();
    answerConfirm(true);
    await userEvent.click(screen.getByRole('button', { name: 'Bỏ phần này' }));
    await waitFor(() => expect(screen.queryByText(/chỉ có trên trình duyệt này/)).not.toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: 'Quay lại danh sách' }));
    await waitFor(() => expect(currentLive()).toBeNull());
  });

  it('says when the microphone went away and goes on with it later', async () => {
    setMeetings(fresh());
    await startLive(fresh(), stream(), 180);
    open(`/meetings/${MID}`);
    expect(await screen.findByText('Đang ghi')).toBeInTheDocument();
    act(() => void track.dispatchEvent(new Event('ended')));
    expect(screen.getByText(/Micro không còn tiếng/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Ghi tiếp' }));
    expect(await screen.findByText('Đang ghi')).toBeInTheDocument();
  });

  it('opens one microphone however often it is asked to go on', async () => {
    const mics: FakeTrack[] = [];
    getUserMedia.mockImplementation(() => {
      track = new FakeTrack();
      mics.push(track);
      return Promise.resolve(stream());
    });
    setMeetings(fresh());
    await startLive(fresh(), stream(), 180);
    act(() => void track.dispatchEvent(new Event('ended')));
    await Promise.all([goOn(), goOn()]);
    expect(mics).toHaveLength(1);
    window.dispatchEvent(new Event('eve:sign-out'));
    expect(mics[0]?.stop).toHaveBeenCalled();
  });

  it('closes the microphone when the meeting is left before it could go on', async () => {
    let answer: (response: Response) => void = () => undefined;
    routes[`POST /api/meetings/${MID}/takes`] = () => new Promise<Response>((resolve) => (answer = resolve)) as never;
    const before = FakeRecorder.last;
    const started = startLive(fresh(), stream(), 180);
    await waitFor(() => expect(fetchApi.fn.mock.calls.some(([u]) => urlOf(u).endsWith('/takes'))).toBe(true));
    expect(currentLive()?.phase).toBe('starting');
    render(<LoginPage onSignedIn={() => undefined} />);
    await userEvent.click(screen.getByRole('button', { name: 'Dừng ghi' }));
    expect(track.stop).toHaveBeenCalled();
    answer(jsonResponse(201, { take: 1 }));
    await started;
    expect(currentLive()).toBeNull();
    expect(FakeRecorder.last).toBe(before);
  });

  it('stops while it is paused when the meeting was deleted elsewhere', async () => {
    setMeetings(fresh());
    await startLive(fresh(), stream(), 180);
    pauseLive();
    routes[`GET /api/meetings/${MID}`] = () => jsonResponse(404, { error: { code: 'not_found', message: 'x', details: {} } });
    open(`/meetings/${MID}`); // reading it finds that it is gone
    // The last sound was not sent, and without a database in the browser only this page has it.
    answerConfirm(true);
    await userEvent.click(await screen.findByRole('button', { name: 'Bỏ phần này' }));
    expect(track.stop).toHaveBeenCalled();
    expect(currentLive()).toBeNull();
  });

  it('asks by itself now and then while nothing is sent', async () => {
    setMeetings(fresh());
    await startLive(fresh(), stream(), 180);
    pauseLive();
    setMeetings({ ...MEETING, status: 'processing' });
    const later = performance.now() + 11_000;
    vi.spyOn(performance, 'now').mockReturnValue(later);
    await waitFor(() => expect(currentLive()?.problem).toBe('gone'), { timeout: 2000 });
    vi.mocked(performance.now).mockRestore();
    expect(track.stop).toHaveBeenCalled();
  });

  it('stays the one that records when going on did not work', async () => {
    locks();
    routes[`POST /api/meetings/${MID}/takes`] = () => {
      throw new TypeError('Failed to fetch');
    };
    await expect(startLive(fresh(), stream(), 180)).rejects.toThrow();
    expect(track.stop).toHaveBeenCalled();
    setMeetings({ ...MEETING, status: 'recording', duration_ms: 90_000 });
    open(`/meetings/${MID}`);
    expect(await screen.findByText(/Trang ghi âm đã đóng giữa chừng/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Ghi tiếp' }));
    expect(await screen.findByText(/Chưa liên lạc được với Eve/)).toBeInTheDocument();
    expect(await screen.findByRole('button', { name: 'Ghi tiếp' })).toBeEnabled();
    cleanup();
    // Pressed again while the browser still asked: the first one goes on.
    routes[`POST /api/meetings/${MID}/takes`] = () => jsonResponse(201, { take: 1 });
    await Promise.all([startLive(fresh(), stream(), 180), startLive(fresh(), stream(), 180)]);
    expect(currentLive()?.phase).toBe('recording');
  });

  it('ends after a question', async () => {
    setMeetings(fresh());
    await startLive(fresh(), stream(), 180);
    open(`/meetings/${MID}`);
    answerConfirm(true);
    await userEvent.click(await screen.findByRole('button', { name: 'Kết thúc họp' }));
    expect(await screen.findByText('Eve đang xử lý ghi âm')).toBeInTheDocument();
  });

  it('lets go of everything on sign-out', async () => {
    await startLive(fresh(), stream(), 180);
    window.dispatchEvent(new Event('eve:sign-out'));
    expect(currentLive()).toBeNull();
    expect(track.stop).toHaveBeenCalled();
  });

  it('knows its own recording again after signing out and in', async () => {
    locks();
    await startLive(fresh(), stream(), 180);
    window.dispatchEvent(new Event('eve:sign-out'));
    setMeetings({ ...MEETING, status: 'recording', duration_ms: 90_000 });
    open(`/meetings/${MID}`);
    expect(await screen.findByText(/Trang ghi âm đã đóng giữa chừng/)).toBeInTheDocument();
  });

  it('goes on when the session runs out, and the sign-in page can stop it', async () => {
    await startLive(fresh(), stream(), 180);
    render(<LoginPage onSignedIn={() => undefined} />);
    window.dispatchEvent(new Event('eve:session-ended'));
    expect(currentLive()?.phase).toBe('recording');
    expect(screen.getByText(/Thẻ này vẫn đang mở micro/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Dừng ghi' }));
    expect(track.stop).toHaveBeenCalled();
    expect(currentLive()).toBeNull();
    expect(screen.queryByRole('button', { name: 'Dừng ghi' })).not.toBeInTheDocument();
  });
});

describe('a kept meeting', () => {
  it('plays, jumps to a mark and is kept longer', async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue();
    open(`/meetings/${MID}`);
    await userEvent.click(await screen.findByRole('button', { name: 'Nghe từ 01:05, Quyết định' }));
    expect(play).toHaveBeenCalled();
    expect(document.querySelector('audio')?.currentTime).toBe(65);
    expect(screen.getByText('Ghi âm tự xoá ngày 23/01/2027.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Giữ lại' }));
    expect(await screen.findByText('Ghi âm được giữ lại, không tự xoá.')).toBeInTheDocument();
  });

  it('warns before a project meeting becomes common', async () => {
    open(`/meetings/${MID}`);
    await userEvent.click(await screen.findByRole('button', { name: 'Chuyển nơi lưu' }));
    const box = screen.getByRole('dialog', { name: 'Chuyển nơi lưu' });
    expect(within(box).getByRole('button', { name: 'Chuyển' })).toBeDisabled();
    await userEvent.click(within(box).getByRole('button', { name: 'Họp chung' }));
    expect(within(box).getByText(/trợ lý của mọi dự án đều đọc được/)).toBeInTheDocument();
    await userEvent.click(within(box).getByRole('button', { name: 'Chuyển' }));
    await waitFor(() => expect(bodyOf(`PATCH /api/meetings/${MID}`)).toEqual({ project_id: null }));
  });

  it('says why a file could not be read and tries again', async () => {
    setMeetings({ ...MEETING, status: 'failed', error: 'no_memory' });
    open(`/meetings/${MID}`);
    expect(await screen.findByText(/không đủ bộ nhớ trống/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Thử lại' }));
    expect(await screen.findByText('Eve đang xử lý ghi âm')).toBeInTheDocument();
  });

  it.each(['no_audio', 'too_long', 'unreadable'])('offers no second try that finds the same (%s)', async (error) => {
    setMeetings({ ...MEETING, status: 'failed', error });
    open(`/meetings/${MID}`);
    expect(await screen.findByRole('heading', { name: 'Chưa đọc được ghi âm' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Thử lại' })).not.toBeInTheDocument();
  });

  it('offers to go on or to end what a closed page left', async () => {
    locks();
    localStorage.setItem('eve.meeting.recording', MID);
    const ask = answerConfirm(true);
    setMeetings({ ...MEETING, status: 'recording', duration_ms: 90_000 });
    open(`/meetings/${MID}`);
    expect(await screen.findByText(/Trang ghi âm đã đóng giữa chừng. Đã giữ được 00:01:30/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Kết thúc họp' }));
    expect(await screen.findByText('Eve đang xử lý ghi âm')).toBeInTheDocument();
    expect(ask).not.toHaveBeenCalled();
  });

  it('says why going on did not work, until the meeting was ended elsewhere', async () => {
    locks();
    localStorage.setItem('eve.meeting.recording', MID);
    getUserMedia.mockRejectedValue(new DOMException('no', 'NotAllowedError'));
    setMeetings({ ...MEETING, status: 'recording', duration_ms: 90_000 });
    open(`/meetings/${MID}`);
    await userEvent.click(await screen.findByRole('button', { name: 'Ghi tiếp' }));
    expect(await screen.findByText(/chưa được phép dùng micro/)).toBeInTheDocument();
    setMeetings({ ...MEETING, status: 'processing' });
    expect(await screen.findByText('Eve đang xử lý ghi âm', {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.queryByText(/chưa được phép dùng micro/)).not.toBeInTheDocument();
  });

  it('leaves a meeting alone that another tab records', async () => {
    locks(`eve-meeting-${MID}`);
    setMeetings({ ...MEETING, status: 'recording', duration_ms: 90_000 });
    open(`/meetings/${MID}`);
    expect(await screen.findByText(/ở một thẻ khác của trình duyệt này/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Kết thúc họp' })).not.toBeInTheDocument();
  });

  it('warns that the recording device may hold more before it is ended here', async () => {
    locks();
    setMeetings({ ...MEETING, status: 'recording', duration_ms: 90_000 });
    open(`/meetings/${MID}`);
    expect(await screen.findByText(/Đã giữ được 00:01:30. Đã một lúc không có tiếng mới/)).toBeInTheDocument();
    expect(screen.queryByText(/đã đóng giữa chừng/)).not.toBeInTheDocument();
    const no = answerConfirm(false);
    await userEvent.click(screen.getByRole('button', { name: 'Kết thúc họp' }));
    await waitFor(() => expect(no.mock.calls[0]?.[0].body).toContain('còn giữ phần chưa gửi'));
    expect(fetchApi.fn.mock.calls.some(([u]) => urlOf(u).endsWith('/finish'))).toBe(false);
    answerConfirm(true);
    await userEvent.click(screen.getByRole('button', { name: 'Kết thúc họp' }));
    expect(await screen.findByText('Eve đang xử lý ghi âm')).toBeInTheDocument();
    expect(bodyOf(`POST /api/meetings/${MID}/finish`)).toEqual({ takes: [], accept_missing: false });
  });
});

describe('on a phone', () => {
  it('has the record button under the list and the short words', async () => {
    asPhone();
    open('/meetings', true);
    expect(await screen.findByRole('link', { name: /Họp tiến độ/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Ghi cuộc họp' }));
    expect(await screen.findByLabelText('Mọi người đã đồng ý được ghi âm')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tải tệp lên' })).toBeDisabled();
  });

  it('keeps the form and the agreement when it is turned', async () => {
    const turn = asTurningPhone();
    open('/meetings/new', true);
    const name = await screen.findByLabelText('Tên cuộc họp');
    await userEvent.clear(name);
    await userEvent.type(name, 'Họp khách hàng');
    await userEvent.click(screen.getByRole('checkbox'));
    act(() => turn(false));
    expect(screen.getByLabelText('Tên cuộc họp')).toHaveValue('Họp khách hàng');
    expect(screen.getByRole('checkbox')).toBeChecked();
    act(() => turn(true));
    expect(screen.getByLabelText('Tên cuộc họp')).toHaveValue('Họp khách hàng');
  });
});

it('writes times', () => {
  expect(clock(3_725_000)).toBe('01:02:05');
  expect(shortClock(65_900)).toBe('01:05');
});
