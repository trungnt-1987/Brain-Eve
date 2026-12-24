// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The minutes of a meeting (v0.1.30, part 4): the paper, its files, the note and sending it.
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, asTurningPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import { setConfirmHandler } from '../../ui/confirm';
import { fromField } from '../../ui/datetime';
import type { Delivery, Meeting, Member, Minutes, PaperBlock, SendInput, SendState } from './api';
import { MeetingsPage } from './MeetingsPage';

const MID = 'a'.repeat(32);
const ONE = `/api/meetings/${MID}`;

const MEETING: Meeting = {
  id: MID,
  title: 'Họp tiến độ',
  kind: 'project',
  project_id: null,
  source: 'record',
  status: 'approved',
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
  given: 1,
  progress: null,
  attendees: [
    { member_id: 'm1', name: 'Lê An', role: 'Kỹ thuật' },
    { member_id: 'm2', name: 'Trần Bình', role: 'Kế toán' },
  ],
  received: [],
};
const AN: Member = { id: 'm1', name: 'Lê An', role: 'Kỹ thuật', email: 'an@example.com', project_ids: [], zalo: { account: 'a1', id: '11', name: 'An Lê' } };
const BINH: Member = { id: 'm2', name: 'Trần Bình', role: 'Kế toán', email: 'binh@example.com', project_ids: [], zalo: null };

const block = (kind: PaperBlock['kind'], more: Partial<PaperBlock>): PaperBlock => ({ kind, text: '', label: '', left: [], right: [], items: [], rows: [], ...more });
const MINUTES: Minutes = {
  template: 'business',
  info: { org: '', unit: '', number: '', place: '', chair: '', secretary: '' },
  auto: 'BB-2026-12-24-01',
  file_name: 'Bien-ban-hop-2026-12-24.docx',
  blocks: [
    block('pair', { left: ['*Công ty Mẫu'], right: ['BB-2026-12-24-01'] }),
    block('title', { items: ['Biên bản họp', 'Họp tiến độ'] }),
    block('fact', { label: 'Chủ trì', text: 'Lê An' }),
    block('head', { text: '1. Tóm tắt' }),
    block('items', { items: ['Nguồn điện chưa xong.'] }),
    block('table', { rows: [['STT', 'Nội dung'], ['1', 'Gọi bên điện']] }),
    block('text', { text: 'Cuộc họp có ghi âm.' }),
    block('sign', { left: ['*THƯ KÝ'], right: ['*CHỦ TRÌ'] }),
  ],
  note: null,
  board: 0,
  pdf_gaps: false,
};

const delivery = (id: number, who: Member, channel: Delivery['channel'], more: Partial<Delivery> = {}): Delivery => ({
  id,
  member_id: who.id,
  name: who.name,
  channel,
  state: 'sent',
  error: null,
  at: '2026-12-24T05:00:00Z',
  ...more,
});

let fetchApi: ReturnType<typeof routedFetch>;
let routes: Parameters<typeof routedFetch>[0] & object;
let meeting: Meeting;
let minutes: Minutes;
let post: SendState;

const parse = (init?: RequestInit) => JSON.parse(init?.body as string) as object;
const refuse = (status: number, details = {}) => jsonResponse(status, { error: { code: 'x', message: 'hỏng', details } });

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  setCsrfToken('t');
  meeting = MEETING;
  minutes = MINUTES;
  post = {
    recipients: [
      { member_id: 'm1', name: 'Lê An', role: 'Kỹ thuật', zalo: true, email: true },
      { member_id: 'm2', name: 'Trần Bình', role: 'Kế toán', zalo: false, email: true },
    ],
    zalo: [{ id: 'a1', name: 'Zalo công ty', ready: true }],
    zalo_error: false,
    mail: ['toi@example.com'],
    sent: [],
  };
  const one = () => jsonResponse(200, meeting);
  const paper = () => jsonResponse(200, minutes);
  routes = {
    'GET /api/meetings': () => jsonResponse(200, { meetings: [meeting], limits: { max_minutes: 180, max_upload_bytes: 1, max_part_bytes: 1, audio_days: 30 } }),
    [`GET ${ONE}`]: one,
    [`PATCH ${ONE}`]: (init) => {
      meeting = { ...meeting, ...parse(init) };
      return one();
    },
    [`GET ${ONE}/words`]: () => jsonResponse(200, { voices: [], lines: [{ id: 1, start_ms: 0, end_ms: 4000, voice: null, text: 'Chào cả nhóm.', edited: false }], missing: [] }),
    [`GET ${ONE}/review`]: () => jsonResponse(200, { notes: [], tasks: [], missing: [], unheard: [], stale: false, place: null, approved_at: '2026-12-24T04:00:00Z' }),
    [`GET ${ONE}/minutes`]: paper,
    [`PATCH ${ONE}/minutes`]: (init) => {
      const { template = minutes.template, ...info } = parse(init) as Partial<Minutes['info']> & { template?: Minutes['template'] };
      minutes = { ...minutes, template, info: { ...minutes.info, ...info } };
      return paper();
    },
    [`POST ${ONE}/minutes/note`]: () => {
      minutes = { ...minutes, note: { path: 'Cuộc họp/Họp tiến độ.md', changed: false, stale: false } };
      return paper();
    },
    [`POST ${ONE}/minutes/board`]: () => {
      minutes = { ...minutes, board: 0 };
      return paper();
    },
    [`GET ${ONE}/send`]: () => jsonResponse(200, post),
    [`POST ${ONE}/send`]: () => {
      post = { ...post, sent: [delivery(1, AN, 'zalo'), delivery(2, AN, 'email'), delivery(3, BINH, 'email')] };
      return jsonResponse(202, post);
    },
    [`POST ${ONE}/send/retry`]: () => {
      post = { ...post, sent: post.sent.map((d) => ({ ...d, state: 'sent', error: null })) };
      return jsonResponse(202, post);
    },
    'GET /api/meeting-members': () => jsonResponse(200, [AN, BINH]),
    'GET /api/projects': () => jsonResponse(200, []),
  };
  fetchApi = routedFetch(routes);
  vi.stubGlobal('fetch', fetchApi.fn);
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

function open(query = '?tab=minutes', phone = false) {
  const page = (
    <Routes>
      <Route path="meetings/*" element={<MeetingsPage />} />
      <Route path="brain" element={<p>Trang Second Brain</p>} />
    </Routes>
  );
  render(<MemoryRouter initialEntries={[`/meetings/${MID}${query}`]}>{phone ? <PhoneScreen title="Cuộc họp">{page}</PhoneScreen> : page}</MemoryRouter>);
}
const button = (name: string | RegExp) => screen.getByRole('button', { name });
const press = async (name: string | RegExp) => userEvent.click(await screen.findByRole('button', { name }));

describe('the paper', () => {
  it('shows what will be written, piece by piece', async () => {
    open();
    const paper = await screen.findByRole('article', { name: 'Biên bản' });
    expect(within(paper).getByText('Công ty Mẫu').tagName).toBe('B');
    expect(within(paper).getByRole('heading', { level: 2 })).toHaveTextContent('Biên bản họpHọp tiến độ');
    expect(within(paper).getByText('Chủ trì:').closest('p')).toHaveTextContent('Chủ trì: Lê An');
    expect(within(paper).getByRole('columnheader', { name: 'Nội dung' })).toBeInTheDocument();
    expect(within(paper).getByRole('cell', { name: 'Gọi bên điện' })).toBeInTheDocument();
    expect(within(paper).getByText('THƯ KÝ')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Tải biên bản Word' })).toHaveAttribute('href', expect.stringContaining(`${ONE}/minutes/file?format=docx`));
    expect(screen.getByRole('link', { name: 'Tải biên bản PDF' })).toHaveAttribute('href', expect.stringContaining('format=pdf'));
  });

  it('is a draft until the content is approved: it can be read, not sent or kept', async () => {
    meeting = { ...MEETING, status: 'draft' };
    open();
    expect(await screen.findByText('Bản nháp. Duyệt nội dung xong mới gửi được.')).toBeInTheDocument();
    expect(button('Gửi qua Zalo, Email')).toBeDisabled();
    expect(button('Lưu vào Second Brain')).toBeDisabled();
    expect(screen.getByRole('link', { name: 'Tải biên bản Word' })).toBeInTheDocument();
  });

  it('is not there before there is a draft', async () => {
    meeting = { ...MEETING, status: 'text' };
    open();
    await screen.findByRole('tab', { name: 'Lời họp' });
    expect(screen.queryByRole('tab', { name: 'Biên bản' })).not.toBeInTheDocument();
    expect(sent(`GET ${ONE}/minutes`)).toHaveLength(0);
  });

  it('says that tasks changed on the board since, and takes them over', async () => {
    minutes = { ...MINUTES, board: 2 };
    open();
    expect(await screen.findByText(/2 việc đã đổi ở Nhiệm vụ sau khi duyệt/)).toBeInTheDocument();
    await press('Gửi qua Zalo, Email');
    expect(await screen.findByText(/2 việc đã đổi ở Nhiệm vụ sau khi duyệt/)).toBeInTheDocument();
    cleanup();
    open();
    await press('Lấy theo Nhiệm vụ');
    await waitFor(() => expect(screen.queryByText(/việc đã đổi ở Nhiệm vụ/)).not.toBeInTheDocument());
    expect(sent(`POST ${ONE}/minutes/board`)).toHaveLength(1);
  });

  it('is one press away after the approval', async () => {
    open('');
    await press('Mở biên bản');
    expect(await screen.findByRole('article', { name: 'Biên bản' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Biên bản' })).toHaveAttribute('aria-selected', 'true');
  });

  it('changes the template and takes what the words do not tell', async () => {
    open();
    await press('Hành chính');
    await waitFor(() => expect(button('Hành chính')).toHaveAttribute('aria-pressed', 'true'));
    expect(sent(`PATCH ${ONE}/minutes`)).toEqual([{ template: 'official' }]);
    await press('Doanh nghiệp');
    await press('Thông tin biên bản');
    const box = screen.getByRole('dialog', { name: 'Thông tin biên bản' });
    expect(within(box).getByLabelText('Số biên bản')).toHaveAttribute('placeholder', 'BB-2026-12-24-01');
    await userEvent.type(within(box).getByLabelText('Địa điểm họp'), 'Phòng 2');
    await userEvent.click(within(box).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(box).not.toBeInTheDocument());
    // Only what was typed: names shown there may belong to the place the meeting was in before.
    expect(sent(`PATCH ${ONE}/minutes`).at(-1)).toEqual({ place: 'Phòng 2' });
    await press('Thông tin biên bản');
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(sent(`PATCH ${ONE}/minutes`)).toHaveLength(3);
  });

  it('keeps the box open with its text when the server refuses', async () => {
    routes[`PATCH ${ONE}/minutes`] = () => refuse(500);
    open();
    await press('Thông tin biên bản');
    const box = screen.getByRole('dialog', { name: 'Thông tin biên bản' });
    await userEvent.type(within(box).getByLabelText('Chủ trì'), 'Lê An');
    await userEvent.click(within(box).getByRole('button', { name: 'Lưu' }));
    expect(await within(box).findByRole('alert')).toHaveTextContent('Chưa làm được: hỏng');
    expect(within(box).getByLabelText('Chủ trì')).toHaveValue('Lê An');
  });

  it('is kept as a note, which leads there', async () => {
    open();
    await press('Lưu vào Second Brain');
    expect(await screen.findByText(/Đã lưu vào Second Brain/)).toBeInTheDocument();
    expect(button('Lưu lại vào Second Brain')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Mở ghi chú' })).toHaveAttribute('href', `/brain?note=${encodeURIComponent('Cuộc họp/Họp tiến độ.md')}`);
  });

  it('asks before it writes over a note that was changed by hand', async () => {
    minutes = { ...MINUTES, note: { path: 'n.md', changed: true, stale: true } };
    const again = routes[`POST ${ONE}/minutes/note`];
    routes[`POST ${ONE}/minutes/note`] = (init) => ((parse(init) as { overwrite: boolean }).overwrite && again ? again(init) : refuse(409, { reason: 'note_changed' }));
    open();
    expect(await screen.findByText(/đã đổi sau lần lưu/)).toBeInTheDocument();
    const no = answerConfirm(false);
    await press('Lưu lại vào Second Brain');
    await waitFor(() => expect(no).toHaveBeenCalledOnce());
    await waitFor(() => expect(button('Lưu lại vào Second Brain')).toBeEnabled());
    expect(sent(`POST ${ONE}/minutes/note`)).toEqual([{ overwrite: false }]);
    answerConfirm(true);
    await press('Lưu lại vào Second Brain');
    expect(await screen.findByText(/Đã lưu vào Second Brain/)).toBeInTheDocument();
    expect(sent(`POST ${ONE}/minutes/note`).at(-1)).toEqual({ overwrite: true });
  });

  it('has its buttons under it on a phone, and keeping the note in the menu', async () => {
    asPhone();
    open('?tab=minutes', true);
    await screen.findByRole('article', { name: 'Biên bản' });
    expect(button('Gửi')).toBeEnabled();
    await press('Thao tác của trang');
    await press('Lưu vào Second Brain');
    expect(await screen.findByRole('link', { name: 'Mở ghi chú' })).toBeInTheDocument();
  });

  it('keeps what is being filled in when the phone is turned', async () => {
    const turn = asTurningPhone();
    open('?tab=minutes', true);
    await press('Thông tin');
    await userEvent.type(screen.getByLabelText('Địa điểm họp'), 'Phòng 2');
    turn(false);
    expect(await screen.findByLabelText('Địa điểm họp')).toHaveValue('Phòng 2');
    turn(true);
    expect(await screen.findByLabelText('Địa điểm họp')).toHaveValue('Phòng 2');
  });
});

describe('sending', () => {
  const tick = (name: RegExp) => screen.findByRole('checkbox', { name });

  it('sends by both ways to everybody who can be reached, after asking', async () => {
    open();
    await press('Gửi qua Zalo, Email');
    expect(await tick(/Lê An/)).toBeChecked();
    expect(await tick(/Trần Bình.*Email.*Thiếu Zalo/)).toBeChecked();
    expect(screen.getByLabelText('Tiêu đề email')).toHaveValue('Biên bản: Họp tiến độ');
    expect(screen.getByText('Bien-ban-hop-2026-12-24.docx')).toBeInTheDocument();
    const ask = answerConfirm(true);
    await press('Gửi cho 2 người');
    expect(await screen.findByRole('heading', { name: 'Đã gửi cho 2 người' })).toBeInTheDocument();
    expect(ask.mock.calls[0]?.[0].body).toContain('Zalo: Lê An\n\nEmail: Lê An, Trần Bình\n\nTệp Word gửi kèm');
    const [body] = sent(`POST ${ONE}/send`) as SendInput[];
    expect(body).toMatchObject({ to: [{ member_id: 'm1', channels: ['zalo', 'email'] }, { member_id: 'm2', channels: ['email'] }], subject: 'Biên bản: Họp tiến độ', sender: 'toi@example.com' });
    expect(body?.key).toMatch(/^[0-9a-f]{32}$/);
    // Nobody is chosen for a second time by itself.
    expect(await tick(/Lê An/)).not.toBeChecked();
    expect(button('Chọn người nhận')).toBeDisabled();
    // Someone who had it gets it again only knowingly.
    await userEvent.click(await tick(/Lê An/));
    await press('Gửi cho 1 người');
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(2));
    expect(ask.mock.calls[1]?.[0].body).toContain('sẽ gửi thêm lần nữa: Lê An');
  });

  it('sends nothing without the yes, and by one way only when chosen so', async () => {
    open('?view=send');
    await userEvent.click(await screen.findByRole('button', { name: 'Email' }));
    expect(screen.queryByLabelText('Tiêu đề email')).not.toBeInTheDocument();
    expect(await tick(/Trần Bình/)).toBeDisabled();
    const ask = answerConfirm(false);
    await press('Gửi cho 1 người');
    await waitFor(() => expect(ask).toHaveBeenCalledOnce());
    expect(sent(`POST ${ONE}/send`)).toHaveLength(0);
    answerConfirm(true);
    await press('Gửi cho 1 người');
    await screen.findByRole('region', { name: 'Kết quả gửi' });
    expect(sent(`POST ${ONE}/send`)).toMatchObject([{ to: [{ member_id: 'm1', channels: ['zalo'] }], sender: '' }]);
  });

  it('keeps the key of a press whose answer was lost, and takes a new one for another message', async () => {
    const works = routes[`POST ${ONE}/send`];
    routes[`POST ${ONE}/send`] = () => refuse(502);
    open('?view=send');
    answerConfirm(true);
    await press('Gửi cho 2 người');
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    await press('Gửi cho 2 người');
    await waitFor(() => expect(sent(`POST ${ONE}/send`)).toHaveLength(2));
    await waitFor(() => expect(button('Gửi cho 2 người')).toBeEnabled());
    if (works) routes[`POST ${ONE}/send`] = works;
    await userEvent.type(screen.getByLabelText('Lời nhắn'), ' Cảm ơn.');
    await press('Gửi cho 2 người');
    await screen.findByRole('region', { name: 'Kết quả gửi' });
    const keys = (sent(`POST ${ONE}/send`) as SendInput[]).map((b) => b.key);
    expect(keys[1]).toBe(keys[0]);
    expect(keys[2]).not.toBe(keys[0]);
  });

  it('says why a message did not arrive and sends that one again', async () => {
    post.sent = [delivery(1, AN, 'zalo'), delivery(2, BINH, 'zalo', { state: 'failed', error: 'not_friend' }), delivery(3, BINH, 'email', { state: 'unknown', error: 'interrupted' })];
    open('?view=send');
    const list = await screen.findByRole('region', { name: 'Kết quả gửi' });
    expect(within(list).getByRole('heading')).toHaveTextContent('Đã gửi cho 1 người');
    expect(list).toHaveTextContent('Zalo: chưa gửi được. Chưa là bạn bè Zalo hoặc người này chặn tin nhắn.');
    expect(list).toHaveTextContent('Email: chưa rõ đã tới hay chưa');
    const no = answerConfirm(false);
    await press('Gửi lại 2 tin');
    // One of them may have arrived already.
    await waitFor(() => expect(no.mock.calls[0]?.[0].body).toContain('có thể đã tới Trần Bình'));
    expect(sent(`POST ${ONE}/send/retry`)).toHaveLength(0);
    await press('Gửi lại cho Trần Bình qua Zalo');
    await waitFor(() => expect(sent(`POST ${ONE}/send/retry`)).toEqual([{ ids: [2] }]));
    expect(no).toHaveBeenCalledOnce();
  });

  it('tells two people of one name apart in the result', async () => {
    post = { ...post, recipients: [...post.recipients, { member_id: 'm3', name: 'Lê An', role: 'Kho', zalo: false, email: true }], sent: [delivery(1, AN, 'email'), delivery(2, { ...BINH, id: 'm3', name: 'Lê An' }, 'email')] };
    open();
    await press('Gửi qua Zalo, Email');
    const result = await screen.findByRole('region', { name: 'Kết quả gửi' });
    expect(within(result).getByText('Lê An (Kỹ thuật)')).toBeInTheDocument();
    expect(within(result).getByText('Lê An (Kho)')).toBeInTheDocument();
  });

  it('sends only the way that has not arrived', async () => {
    post.sent = [delivery(1, AN, 'zalo', { state: 'failed', error: 'zalo_off' }), delivery(2, AN, 'email'), delivery(3, BINH, 'email')];
    open('?view=send');
    expect(await tick(/Lê An/)).toBeChecked();
    const ask = answerConfirm(true);
    await press('Gửi cho 1 người');
    await waitFor(() => expect(sent(`POST ${ONE}/send`)).toMatchObject([{ to: [{ member_id: 'm1', channels: ['zalo'] }], sender: '' }]));
    expect(ask.mock.calls[0]?.[0].body).toContain('Zalo: Lê An\n\nEmail: không có ai');
    expect(ask.mock.calls[0]?.[0].body).not.toContain('lần nữa');
  });

  it('looks at what another page sent before it asks', async () => {
    open('?view=send');
    expect(await tick(/Lê An/)).toBeChecked();
    post = { ...post, sent: [delivery(1, AN, 'zalo'), delivery(2, AN, 'email'), delivery(3, BINH, 'email')] };
    const ask = answerConfirm(true);
    await press('Gửi cho 2 người');
    expect(await screen.findByRole('heading', { name: 'Đã gửi cho 2 người' })).toBeInTheDocument();
    expect(ask).not.toHaveBeenCalled();
    expect(sent(`POST ${ONE}/send`)).toHaveLength(0);
  });

  it('asks again when another page sent some while the question was open', async () => {
    open('?view=send');
    expect(await tick(/Lê An/)).toBeChecked();
    const bodies: string[] = [];
    setConfirmHandler((question) => {
      bodies.push(question.body ?? '');
      if (bodies.length > 1) return Promise.resolve(false);
      post = { ...post, sent: [delivery(1, AN, 'zalo'), delivery(2, AN, 'email')] };
      return Promise.resolve(true);
    });
    await press('Gửi cho 2 người');
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[0]).toContain('Email: Lê An, Trần Bình');
    expect(bodies[1]).toContain('Email: Trần Bình');
    expect(sent(`POST ${ONE}/send`)).toHaveLength(0);
  });

  it('sends nothing when another page was faster by a moment', async () => {
    routes[`POST ${ONE}/send`] = () => {
      post = { ...post, sent: [delivery(1, AN, 'zalo'), delivery(2, AN, 'email'), delivery(3, BINH, 'email')] };
      return refuse(409, { reason: 'sent_meanwhile' });
    };
    open('?view=send');
    expect(await tick(/Lê An/)).toBeChecked();
    answerConfirm(true);
    await press('Gửi cho 2 người');
    expect(await screen.findByText(/vừa được gửi từ một trang khác/)).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Đã gửi cho 2 người' })).toBeInTheDocument();
    expect(sent(`POST ${ONE}/send`)).toMatchObject([{ last: 0 }]);
  });

  it('keeps the message when the page is left', async () => {
    open('?view=send');
    await userEvent.type(await screen.findByLabelText('Lời nhắn'), ' Cảm ơn.');
    cleanup();
    open('?view=send');
    expect((await screen.findByLabelText<HTMLTextAreaElement>('Lời nhắn')).value).toMatch(/Cảm ơn\.$/);
  });

  it('keeps the way and the people when the paper is looked at in between', async () => {
    open('?view=send');
    await userEvent.click(await tick(/Trần Bình/));
    await press('Zalo');
    cleanup();
    open();
    await press('Gửi qua Zalo, Email');
    expect(await tick(/Trần Bình/)).not.toBeChecked();
    expect(await tick(/Lê An/)).toBeChecked();
    expect(button('Email')).toHaveAttribute('aria-pressed', 'true');
    expect(button('Zalo')).toHaveAttribute('aria-pressed', 'false');
  });

  it('sends nothing again that another page has sent since', async () => {
    post.sent = [delivery(1, AN, 'zalo', { state: 'failed', error: 'zalo_off' }), delivery(2, BINH, 'email')];
    open('?view=send');
    const again = await screen.findByRole('button', { name: /^Gửi lại/ });
    post = { ...post, sent: [...post.sent, delivery(3, AN, 'zalo')] };
    await userEvent.click(again);
    expect(await screen.findByRole('heading', { name: 'Đã gửi cho 2 người' })).toBeInTheDocument();
    expect(sent(`POST ${ONE}/send/retry`)).toHaveLength(0);
  });

  it('says that an address belongs to someone else too', async () => {
    open('?view=send');
    await press('Thêm địa chỉ cho Trần Bình');
    const email = await screen.findByLabelText('Email');
    await userEvent.clear(email);
    await userEvent.type(email, 'AN@example.com');
    expect(await screen.findByText(/Lê An trong danh bạ có cùng email/)).toBeInTheDocument();
  });

  it('follows the messages until the last one is through', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      post.sent = [delivery(1, AN, 'zalo'), delivery(2, BINH, 'email', { state: 'waiting' })];
      open('?view=send');
      expect(await screen.findByRole('heading', { name: 'Đang gửi, xong 1/2 tin' })).toBeInTheDocument();
      post = { ...post, sent: post.sent.map((d) => ({ ...d, state: 'sent' })) };
      await vi.advanceTimersByTimeAsync(2100);
      expect(await screen.findByRole('heading', { name: 'Đã gửi cho 2 người' })).toBeInTheDocument();
      const reads = sent(`GET ${ONE}/send`).length;
      await vi.advanceTimersByTimeAsync(6000);
      expect(sent(`GET ${ONE}/send`)).toHaveLength(reads);
    } finally {
      vi.useRealTimers();
    }
  });

  it('says what is not connected and leads there', async () => {
    post = { ...post, zalo: [{ id: 'a1', name: 'Zalo', ready: false }], mail: [] };
    open('?view=send');
    expect(await screen.findByRole('link', { name: 'Mở Kênh nhắn tin' })).toHaveAttribute('href', '/channels');
    expect(screen.getByRole('link', { name: 'Mở Kết nối MCP' })).toHaveAttribute('href', '/connections');
    expect(button('Zalo')).toBeDisabled();
    expect(button('Chọn cách gửi')).toBeDisabled();
  });

  it('cannot be opened for a draft', async () => {
    meeting = { ...MEETING, status: 'draft' };
    open('?view=send');
    expect(await screen.findByRole('tab', { name: 'Nội dung' })).toBeInTheDocument();
    expect(screen.queryByText('Người nhận')).not.toBeInTheDocument();
  });

  it('finds a missing person among the friends on Zalo', async () => {
    const found = { accounts: post.zalo, friends: [{ account: 'a1', id: '22', name: 'Bình Trần' }] };
    const base = fetchApi.fn.getMockImplementation();
    const asked: unknown[] = [];
    fetchApi.fn.mockImplementation((input, init) => {
      const url = String(input);
      if (!url.includes('/api/meeting-members/zalo')) return base?.(input, init) ?? Promise.reject(new Error(url));
      asked.push(parse(init));
      return Promise.resolve(jsonResponse(200, found));
    });
    routes['PATCH /api/meeting-members/m2'] = (init) => {
      post = { ...post, recipients: post.recipients.map((r) => ({ ...r, zalo: true })) };
      return jsonResponse(200, { ...BINH, ...parse(init) });
    };
    open('?view=send');
    await press('Thêm địa chỉ cho Trần Bình');
    const box = screen.getByRole('dialog', { name: 'Sửa thành viên' });
    expect(asked).toHaveLength(0);
    await userEvent.click(within(box).getByRole('button', { name: 'Chọn trong danh sách bạn bè Zalo' }));
    const friend = await within(box).findByRole('button', { name: 'Bình Trần' });
    // In the body: a name does not end up in the logs of a server.
    expect(asked[0]).toEqual({ account: '', query: 'Trần Bình' });
    await userEvent.type(within(box).getByLabelText('Tìm bạn bè Zalo'), '{Enter}');
    expect(sent('PATCH /api/meeting-members/m2')).toHaveLength(0);
    await userEvent.click(friend);
    await userEvent.click(within(box).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(sent('PATCH /api/meeting-members/m2')).toMatchObject([{ zalo: { account: 'a1', id: '22', name: 'Bình Trần' } }]));
    await waitFor(() => expect(screen.queryByText('Thiếu Zalo')).not.toBeInTheDocument());
  });

  it('keeps the message and the choice when a phone is turned', async () => {
    const turn = asTurningPhone();
    open('?view=send', true);
    fireEvent.click(await tick(/Lê An/));
    await userEvent.type(screen.getByLabelText('Lời nhắn'), ' Cảm ơn.');
    turn(false);
    turn(true);
    expect((screen.getByLabelText<HTMLTextAreaElement>('Lời nhắn')).value).toMatch(/Cảm ơn\.$/);
    expect(await tick(/Lê An/)).not.toBeChecked();
    expect(button('Gửi cho 1 người')).toBeEnabled();
  });
});

describe('a box on a computer', () => {
  it('asks before what was typed is lost, and only then', async () => {
    open();
    await press('Thông tin biên bản');
    await userEvent.type(await screen.findByLabelText('Địa điểm họp'), 'Phòng họp 2');
    const no = answerConfirm(false);
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(no).toHaveBeenCalledOnce());
    expect(screen.getByLabelText('Địa điểm họp')).toHaveValue('Phòng họp 2');
    answerConfirm(true);
    await press('Đóng');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    const ask = answerConfirm(true);
    await press('Thông tin biên bản');
    expect(await screen.findByLabelText('Địa điểm họp')).toHaveValue('');
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(ask).not.toHaveBeenCalled();
  });

  it('closes with Esc only the one on top', async () => {
    open('');
    await screen.findByRole('button', { name: 'Mở biên bản' });
    await press('Sửa thông tin');
    await press('Thêm người');
    expect(screen.getAllByRole('dialog')).toHaveLength(2);
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.getAllByRole('dialog')).toHaveLength(1));
    expect(screen.getByRole('dialog', { name: 'Sửa thông tin' })).toBeInTheDocument();
  });

  it('says that the PDF lacks letters', async () => {
    minutes = { ...MINUTES, pdf_gaps: true };
    open();
    expect(await screen.findByText(/Bản PDF không in được một số chữ/)).toBeInTheDocument();
  });
});

describe('the day of the meeting', () => {
  it('can be corrected, and is only sent when it was', async () => {
    open('');
    await screen.findByRole('button', { name: 'Mở biên bản' });
    await press('Sửa thông tin');
    const box = screen.getByRole('dialog', { name: 'Sửa thông tin' });
    await userEvent.click(within(box).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(sent(`PATCH ${ONE}`)).toHaveLength(1));
    expect(sent(`PATCH ${ONE}`)[0]).not.toHaveProperty('started_at');
    await press('Sửa thông tin');
    fireEvent.change(await screen.findByLabelText('Họp lúc'), { target: { value: '2026-12-20T09:15' } });
    await press('Lưu');
    await waitFor(() => expect(sent(`PATCH ${ONE}`)[1]).toMatchObject({ started_at: fromField('2026-12-20T09:15') }));
  });
});
