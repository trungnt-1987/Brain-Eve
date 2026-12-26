// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Link, MemoryRouter, Route, Routes, useLocation, useNavigate } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { setCsrfToken } from '../api';
import { BrainsValueProvider } from '../brains/BrainsContext';
import type { HistoryEntry } from '../brainApi';
import i18n from '../i18n';
import { deletionOf } from '../notes/DeletedNote';
import { asPhone, PhoneScreen } from '../test-phone';
import { answerConfirm, BRAIN, jsonResponse, routedFetch } from '../test-utils';
import { loadDisplay, resetDisplay } from '../ui/display';
import { BrainPage } from './BrainPage';

const HASH = 'a'.repeat(64);

function note(path: string, title: string, body: string, extra: Record<string, unknown> = {}) {
  return {
    path,
    title,
    folder: path.split('/')[0],
    tags: [],
    frontmatter: { title },
    body,
    links: [],
    backlinks: [],
    content_hash: HASH,
    ...extra,
  };
}

const A = note('notes/mang/nguong.md', 'Ngưỡng cảnh báo', 'Xem [[kiem-tra]] và [[Chưa viết]].', {
  tags: ['giam-sat'],
  frontmatter: { title: 'Ngưỡng cảnh báo', tags: ['giam-sat'] },
  links: ['kiem-tra', 'Chưa viết'],
  backlinks: ['notes/kiem-tra.md'],
});
const B = note('notes/kiem-tra.md', 'Kiểm tra hằng tuần', 'Ngưỡng ở [[nguong]].');
const SKILL = note('skills/email.md', 'Viết email', 'x');

const SUMMARIES = [
  { path: A.path, title: A.title, folder: 'notes', tags: ['giam-sat'], modified_at: '2026-11-20T03:00:00Z' },
  { path: B.path, title: B.title, folder: 'notes', tags: [], modified_at: '2026-11-25T03:00:00Z' },
  { path: SKILL.path, title: SKILL.title, folder: 'skills', tags: [], modified_at: '2026-11-21T03:00:00Z' },
];

const GRAPH = {
  nodes: [
    { id: A.path, title: A.title, folder: 'notes', tags: ['giam-sat'], missing: false },
    { id: B.path, title: B.title, folder: 'notes', tags: [], missing: false },
    { id: SKILL.path, title: SKILL.title, folder: 'skills', tags: [], missing: false },
    { id: 'missing:chưa viết', title: 'Chưa viết', folder: '', tags: [], missing: true },
  ],
  edges: [
    { source: A.path, target: B.path },
    { source: B.path, target: A.path },
    { source: A.path, target: 'missing:chưa viết' },
  ],
};

let api: ReturnType<typeof routedFetch>;

function bodyOf(call: Parameters<typeof fetch> | undefined): Record<string, unknown> {
  return JSON.parse(String(call?.[1]?.body ?? '{}')) as Record<string, unknown>;
}

function calls(method: string, prefix: string) {
  return api.fn.mock.calls.filter(
    (c) => (c[1]?.method ?? 'GET') === method && String(c[0]).replace(/^\/api\/b\/[a-z0-9]{8}/, '/api').startsWith(prefix),
  );
}

function Where() {
  const location = useLocation();
  return <p data-testid="where">{location.pathname + location.search}</p>;
}

function renderPage(path = '/brain') {
  return render(
    <BrainsValueProvider value={{ current: BRAIN, brains: [BRAIN], maxBrains: 10, reload: vi.fn() }}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/brain" element={<BrainPage />} />
          <Route path="/chat" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </BrainsValueProvider>,
  );
}

beforeEach(async () => {
  localStorage.clear();
  api = routedFetch({
    'GET /api/brain/graph': () => jsonResponse(200, GRAPH),
    'GET /api/brain/notes': () => jsonResponse(200, SUMMARIES),
    [`GET /api/brain/notes/${A.path}`]: () => jsonResponse(200, A),
    [`GET /api/brain/notes/${B.path}`]: () => jsonResponse(200, B),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  resetDisplay();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

describe('BrainPage', () => {
  it('draws the graph with the default groups and opens a note from the search box', async () => {
    renderPage();
    // Notes and "Eve learned" are on by default; skills are a button away (round 9, G5).
    expect(await screen.findByRole('img', { name: /2 ghi chú, 3 liên kết/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Ghi chú\s*2/ })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: /Kỹ năng\s*1/ })).toHaveAttribute('aria-pressed', 'false');

    const user = userEvent.setup();
    const box = screen.getByRole('combobox', { name: 'Tìm trong Second Brain' });
    await user.type(box, 'nguong');
    const list = screen.getByRole('listbox', { name: 'Kết quả tìm' });
    expect(within(list).getByRole('option', { name: /Ngưỡng cảnh báo/ })).toBeInTheDocument();
    await user.keyboard('{Enter}');

    expect(await screen.findByRole('heading', { name: 'Ngưỡng cảnh báo' })).toBeInTheDocument();
    expect(screen.getByText('#giam-sat')).toBeInTheDocument();
    // [[links]] are buttons; one with no note yet looks different.
    expect(screen.getByRole('button', { name: 'kiem-tra' })).not.toHaveClass('missing');
    expect(screen.getByRole('button', { name: 'Chưa viết' })).toHaveClass('missing');
    expect(screen.getByRole('button', { name: 'Kiểm tra hằng tuần' })).toBeInTheDocument();
  });

  it('turns a group on and remembers it', async () => {
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Kỹ năng\s*1/ }));
    expect(await screen.findByRole('img', { name: /3 ghi chú/ })).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem('eve.brain.groups') ?? '[]')).toEqual(['notes', 'memory', 'skills']);
  });

  it('shows the flat graph when the browser has no WebGL and remembers the chosen style', async () => {
    renderPage();
    await screen.findByRole('img', { name: /2 ghi chú/ });
    // The test DOM has no WebGL: the 3D button says why it is off, the 2D graph shows.
    const sphere = screen.getByRole('button', { name: 'Quả cầu 3D' });
    expect(sphere).toBeDisabled();
    expect(sphere).toHaveAttribute('title', expect.stringContaining('WebGL'));
    const flat = screen.getByRole('button', { name: 'Phẳng 2D' });
    expect(flat).toHaveAttribute('aria-pressed', 'true');
    const user = userEvent.setup();
    await user.click(flat);
    expect(localStorage.getItem('eve.brain.graphMode')).toBe('"2d"');
  });

  it('lists the notes in a sortable table and opens one from the address', async () => {
    renderPage(`/brain?note=${encodeURIComponent(B.path)}`);
    expect(await screen.findByRole('heading', { name: 'Kiểm tra hằng tuần' })).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Danh sách' }));
    const table = screen.getByRole('table');
    const names = () => within(table).getAllByRole('button', { name: /Ngưỡng|Kiểm tra/ }).map((b) => b.textContent);
    // Newest first by default.
    expect(names()).toEqual(['Kiểm tra hằng tuần', 'Ngưỡng cảnh báo']);
    // Most links first: "Ngưỡng" has three (one to a note not written yet), "Kiểm tra" two.
    await user.click(within(table).getByRole('button', { name: 'Liên kết' }));
    expect(names()).toEqual(['Ngưỡng cảnh báo', 'Kiểm tra hằng tuần']);
    expect(within(table).getByRole('columnheader', { name: 'Liên kết' })).toHaveAttribute('aria-sort', 'descending');
    await user.click(within(table).getByRole('button', { name: 'Liên kết' }));
    expect(names()).toEqual(['Kiểm tra hằng tuần', 'Ngưỡng cảnh báo']);
    expect(localStorage.getItem('eve.brain.view')).toBe('"list"');
  });

  it('saves with Ctrl+S as part of an editing session and handles a conflict', async () => {
    let conflict = false;
    api = routedFetch({
      'GET /api/brain/graph': () => jsonResponse(200, GRAPH),
      'GET /api/brain/notes': () => jsonResponse(200, SUMMARIES),
      [`GET /api/brain/notes/${A.path}`]: () => jsonResponse(200, A),
      [`PUT /api/brain/notes/${A.path}`]: (init) =>
        conflict
          ? jsonResponse(409, { error: { code: 'conflict', message: 'x' } })
          : jsonResponse(200, {
              note: { ...A, body: String(JSON.parse(String(init?.body)).body), content_hash: 'b'.repeat(64) },
              commit: 'abc1234',
              merged: false,
            }),
    });
    vi.stubGlobal('fetch', api.fn);
    renderPage(`/brain?note=${encodeURIComponent(A.path)}`);
    const user = userEvent.setup();
    await screen.findByRole('heading', { name: 'Ngưỡng cảnh báo' });
    await user.click(screen.getByRole('button', { name: 'Soạn' }));
    const area = screen.getByLabelText('Nội dung Markdown');
    await user.type(area, ' Thêm.');
    await user.keyboard('{Control>}s{/Control}');
    await waitFor(() => expect(calls('PUT', '/api/brain/notes/')).toHaveLength(1));
    expect(bodyOf(calls('PUT', '/api/brain/notes/')[0])).toMatchObject({
      body: `${A.body} Thêm.`,
      base_hash: HASH,
      session: true,
      restored_from: null,
    });
    expect(await screen.findByText('Đã lưu')).toBeInTheDocument();
    // The next save goes from the copy the server returned.
    conflict = true;
    await user.type(area, '!');
    await user.keyboard('{Control>}s{/Control}');
    expect(await screen.findByText(/vừa được sửa ở nơi khác/)).toBeInTheDocument();
    expect(bodyOf(calls('PUT', '/api/brain/notes/')[1])).toMatchObject({ base_hash: 'b'.repeat(64) });
    expect(screen.getByRole('button', { name: 'Dùng bản mới trên máy chủ' })).toBeInTheDocument();
    // What was typed is kept in this browser until it is saved.
    expect(localStorage.getItem(`eve.brain.draft.${BRAIN.id}:${A.path}`)).toContain('Thêm.!');
  });

  it('saves on its own two seconds after typing stops', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.queue(`PUT /api/brain/notes/${A.path}`, jsonResponse(200, { note: { ...A, body: `${A.body}x` }, commit: null, merged: true }));
    renderPage(`/brain?note=${encodeURIComponent(A.path)}`);
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    await screen.findByRole('heading', { name: 'Ngưỡng cảnh báo' });
    await user.click(screen.getByRole('button', { name: 'Soạn' }));
    await user.type(screen.getByLabelText('Nội dung Markdown'), 'x');
    expect(screen.getByText('Đang chờ lưu…')).toBeInTheDocument();
    expect(calls('PUT', '/api/brain/notes/')).toHaveLength(0);
    await act(async () => {
      vi.advanceTimersByTime(2100);
    });
    await waitFor(() => expect(calls('PUT', '/api/brain/notes/')).toHaveLength(1));
    expect(await screen.findByText('Đã lưu')).toBeInTheDocument();
  });

  it('saves the last words when another screen is opened at once', async () => {
    api.queue(`PUT /api/brain/notes/${A.path}`, jsonResponse(200, { note: { ...A, body: `${A.body}x` }, commit: null, merged: true }));
    const page = renderPage(`/brain?note=${encodeURIComponent(A.path)}`);
    const user = userEvent.setup();
    await screen.findByRole('heading', { name: 'Ngưỡng cảnh báo' });
    await user.click(screen.getByRole('button', { name: 'Soạn' }));
    await user.type(screen.getByLabelText('Nội dung Markdown'), 'x');
    expect(calls('PUT', '/api/brain/notes/')).toHaveLength(0);
    page.unmount();
    expect(calls('PUT', '/api/brain/notes/')).toHaveLength(1);
    expect(bodyOf(calls('PUT', '/api/brain/notes/')[0])).toMatchObject({ body: `${A.body}x`, base_hash: HASH });
    await waitFor(() => expect(localStorage.getItem(`eve.brain.draft.${BRAIN.id}:${A.path}`)).toBeNull());
  });

  it('sends a draft kept in this browser to the server without another key', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const text = `${A.body} Nháp.`;
    localStorage.setItem(`eve.brain.draft.${BRAIN.id}:${A.path}`, JSON.stringify({ base: HASH, body: text, at: Date.now() }));
    api.queue(`PUT /api/brain/notes/${A.path}`, jsonResponse(200, { note: { ...A, body: text }, commit: null, merged: true }));
    renderPage(`/brain?note=${encodeURIComponent(A.path)}`);
    expect(await screen.findByText(/Đã khôi phục bản nháp/)).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(2100);
    });
    await waitFor(() => expect(calls('PUT', '/api/brain/notes/')).toHaveLength(1));
    expect(bodyOf(calls('PUT', '/api/brain/notes/')[0])).toMatchObject({ body: text });
  });

  it('adds a tag and saves it at once', async () => {
    api.queue(`PUT /api/brain/notes/${B.path}`, jsonResponse(200, { note: { ...B, tags: ['mang'] }, commit: 'c' }));
    renderPage(`/brain?note=${encodeURIComponent(B.path)}`);
    const user = userEvent.setup();
    await screen.findByRole('heading', { name: 'Kiểm tra hằng tuần' });
    await user.type(screen.getByRole('combobox', { name: 'Thêm thẻ' }), '#Mạng{Enter}');
    await waitFor(() => expect(calls('PUT', '/api/brain/notes/')).toHaveLength(1));
    expect(bodyOf(calls('PUT', '/api/brain/notes/')[0])).toMatchObject({
      frontmatter: { title: B.title, tags: ['Mạng'] },
    });
  });

  it('creates a note with an ASCII file name and the title kept', async () => {
    const made = note('notes/nguong-o-dia.md', 'Ngưỡng ổ đĩa', '');
    api.queue('PUT /api/brain/notes/notes/nguong-o-dia.md', jsonResponse(200, { note: made, commit: 'c' }));
    api.queue('GET /api/brain/notes/notes/nguong-o-dia.md', jsonResponse(200, made));
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Ghi chú mới' }));
    const dialog = screen.getByRole('dialog', { name: 'Ghi chú mới' });
    await user.type(within(dialog).getByLabelText('Tên ghi chú'), 'Ngưỡng ổ đĩa');
    expect(within(dialog).getByText('Tệp: notes/nguong-o-dia.md')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Tạo' }));
    expect(await screen.findByRole('heading', { name: 'Ngưỡng ổ đĩa' })).toBeInTheDocument();
    expect(bodyOf(calls('PUT', '/api/brain/notes/')[0])).toMatchObject({
      body: '',
      frontmatter: { title: 'Ngưỡng ổ đĩa' },
      base_hash: null,
      create: true,
    });
    // A new note opens in Edit.
    expect(screen.getByLabelText('Nội dung Markdown')).toBeInTheDocument();
  });

  it('never replaces a note made elsewhere a moment ago', async () => {
    api.queue(
      'PUT /api/brain/notes/notes/trung.md',
      jsonResponse(409, { error: { code: 'conflict', message: 'a note with this name already exists', details: {} } }),
    );
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Ghi chú mới' }));
    const dialog = screen.getByRole('dialog', { name: 'Ghi chú mới' });
    await user.type(within(dialog).getByLabelText('Tên ghi chú'), 'Trùng');
    await user.click(within(dialog).getByRole('button', { name: 'Tạo' }));
    expect(await within(dialog).findByText(/Vừa có ghi chú trùng tên này/)).toBeInTheDocument();
    // The list is read again, so the next try gets a free file name.
    await waitFor(() => expect(calls('GET', '/api/brain/notes').length).toBeGreaterThan(1));
  });

  it('offers to create the note of a missing link, named after the link', async () => {
    const made = note('notes/Chưa viết.md', 'Chưa viết', '');
    api.queue('PUT /api/brain/notes/notes/Ch%C6%B0a%20vi%E1%BA%BFt.md', jsonResponse(200, { note: made, commit: 'c' }));
    api.queue('GET /api/brain/notes/notes/Ch%C6%B0a%20vi%E1%BA%BFt.md', jsonResponse(200, made));
    renderPage(`/brain?note=${encodeURIComponent(A.path)}`);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Chưa viết' }));
    const dialog = await screen.findByRole('dialog', { name: 'Tạo ghi chú cho liên kết chưa có' });
    expect(within(dialog).getByLabelText('Tên ghi chú')).toHaveValue('Chưa viết');
    expect(within(dialog).getByText('Tệp: notes/Chưa viết.md')).toBeInTheDocument();
    // No journal button here: this dialog is about the link.
    expect(within(dialog).queryByRole('button', { name: 'Nhật ký hôm nay' })).not.toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it("opens today's journal, creating it the first time", async () => {
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Ghi chú mới' }));
    await user.click(screen.getByRole('button', { name: 'Nhật ký hôm nay' }));
    await waitFor(() => expect(calls('PUT', '/api/brain/notes/notes/nhat-ky/')).toHaveLength(1));
    expect(String(calls('PUT', '/api/brain/notes/notes/nhat-ky/')[0]?.[0])).toMatch(/nhat-ky\/\d{4}-\d{2}-\d{2}\.md$/);
  });

  it('searches the content on the last row and ignores an older answer', async () => {
    let release: (r: Response) => void = () => {};
    const base = api.fn.getMockImplementation() as typeof fetch;
    api.fn.mockImplementation((input, init) =>
      String(input).includes('/api/brain/search')
        ? String(input).includes('cu')
          ? new Promise<Response>((resolve) => {
              release = resolve;
            })
          : Promise.resolve(jsonResponse(200, [{ path: A.path, title: A.title, score: 3, snippet: '…ổ đĩa còn trống…' }]))
        : base(input, init),
    );
    renderPage();
    const user = userEvent.setup();
    const box = await screen.findByRole('combobox', { name: 'Tìm trong Second Brain' });
    await user.type(box, 'cu');
    await user.click(screen.getByRole('option', { name: /Tìm "cu" trong nội dung/ }));
    await user.clear(box);
    await user.type(box, 'o dia');
    await user.click(screen.getByRole('option', { name: /Tìm "o dia" trong nội dung/ }));
    expect(await screen.findByText('…ổ đĩa còn trống…')).toBeInTheDocument();
    release(jsonResponse(200, [{ path: 'notes/z.md', title: 'Kết quả cũ', score: 1, snippet: '…cũ…' }]));
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByText('Kết quả cũ')).not.toBeInTheDocument();
  });

  it('shows the history, a past version, and restores it as a new change', async () => {
    api.queue(
      `GET /api/brain/history?path=${A.path}`,
      jsonResponse(200, [
        { sha: 'c'.repeat(40), date: '2026-11-26T02:00:00Z', author: 'eve', message: `eve: edit ${A.path} (trung)` },
        { sha: 'd'.repeat(40), date: '2026-11-20T02:00:00Z', author: 'eve', message: `eve: save ${A.path} (trung)` },
      ]),
    );
    api.queue(
      `GET /api/brain/history/version?path=${A.path}`,
      jsonResponse(200, { ...A, body: 'Bản cũ.' }),
    );
    api.queue(`PUT /api/brain/notes/${A.path}`, jsonResponse(200, { note: { ...A, body: 'Bản cũ.' }, commit: 'e' }));
    api.queue(`GET /api/brain/history?path=${A.path}`, jsonResponse(200, []));
    renderPage(`/brain?note=${encodeURIComponent(A.path)}`);
    const user = userEvent.setup();
    await screen.findByRole('heading', { name: 'Ngưỡng cảnh báo' });
    await user.click(screen.getByRole('button', { name: 'Lịch sử ghi chú' }));
    const history = await screen.findByRole('region', { name: 'Lịch sử' });
    await user.click(within(history).getByRole('button', { name: /Tạo ghi chú/ }));
    expect(await screen.findByText('Bản cũ.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Khôi phục bản này' }));
    expect(await screen.findByText(/Đã khôi phục/)).toBeInTheDocument();
    expect(bodyOf(calls('PUT', '/api/brain/notes/')[0])).toMatchObject({
      body: 'Bản cũ.',
      restored_from: 'd'.repeat(40),
      session: false,
    });
  });

  it('asks Eve about the note in a new chat', async () => {
    renderPage(`/brain?note=${encodeURIComponent(A.path)}`);
    const user = userEvent.setup();
    await screen.findByRole('heading', { name: 'Ngưỡng cảnh báo' });
    await user.click(screen.getByRole('button', { name: 'Hỏi Eve về ghi chú này' }));
    expect(await screen.findByTestId('where')).toHaveTextContent(`/chat?note=${encodeURIComponent(A.path)}`);
  });

  it('deletes a note only after the owner confirms, and "Hoàn tác" brings it back (QA3-004)', async () => {
    api.queue(`DELETE /api/brain/notes/${A.path}`, jsonResponse(200, { commit: 'abc1234' }));
    api.queue('POST /api/brain/revert', jsonResponse(200, { commit: 'def5678' }));
    renderPage(`/brain?note=${encodeURIComponent(A.path)}`);
    const user = userEvent.setup();
    await screen.findByRole('heading', { name: 'Ngưỡng cảnh báo' });
    const confirm = answerConfirm(false, true);
    await user.click(screen.getByRole('button', { name: 'Xoá ghi chú' }));
    expect(calls('DELETE', '/api/brain/notes/')).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'Xoá ghi chú' }));
    expect(await screen.findByText(/Đã xoá ghi chú "Ngưỡng cảnh báo"\./)).toBeInTheDocument();
    expect(confirm).toHaveBeenCalledTimes(2);
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    await waitFor(() => expect(calls('POST', '/api/brain/revert')).toHaveLength(1));
    expect(JSON.parse(String(calls('POST', '/api/brain/revert')[0]?.[1]?.body))).toEqual({ sha: 'abc1234' });
    expect(await screen.findByText('Đã khôi phục ghi chú.')).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Ngưỡng cảnh báo' })).toBeInTheDocument();
  });

  it('shows the history of a note that is gone and brings it back (QA2-14)', async () => {
    const path = 'skills/viet-email/SKILL.md';
    const gone = () => jsonResponse(404, { error: { code: 'not_found', message: 'note not found' } });
    const rows = [
      { sha: 'del1234', date: '2026-12-26T08:00:00+07:00', message: 'eve: delete skills/viet-email/ (trung)' },
      { sha: 'old1234', date: '2026-12-20T08:00:00+07:00', message: 'eve: save skills/viet-email/SKILL.md (trung)' },
    ];
    const old = { ...A, path, title: 'Viết email', body: 'Bản cũ của kỹ năng.' };
    api.queue(`GET /api/brain/notes/${path}`, gone());
    api.queue('GET /api/brain/history', jsonResponse(200, rows));
    api.queue('GET /api/brain/history/version', jsonResponse(200, old));
    api.queue('POST /api/brain/revert', jsonResponse(200, { commit: 'def5678' }));
    api.queue(`GET /api/brain/notes/${path}`, jsonResponse(200, old));
    renderPage(`/brain?note=${encodeURIComponent(path)}`);
    const user = userEvent.setup();
    expect(await screen.findByText(/Ghi chú này không còn/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Xem lịch sử' }));
    const box = within(screen.getByRole('dialog', { name: 'Lịch sử của ghi chú đã xoá' }));
    // The deletion itself is no version to read; the one before it is.
    await user.click(await box.findByRole('button', { name: /Tạo ghi chú/ }));
    expect(await box.findByText('Bản cũ của kỹ năng.')).toBeInTheDocument();
    await user.click(box.getByRole('button', { name: 'Quay lại danh sách' }));
    expect(box.queryByRole('button', { name: /^Xoá/ })).not.toBeInTheDocument();
    await user.click(box.getByRole('button', { name: 'Khôi phục bản trước khi xoá' }));
    await waitFor(() => expect(calls('POST', '/api/brain/revert')).toHaveLength(1));
    expect(JSON.parse(String(calls('POST', '/api/brain/revert')[0]?.[1]?.body))).toEqual({ sha: 'del1234' });
    expect(await screen.findByText('Đã khôi phục ghi chú.')).toBeInTheDocument();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('undoes a deletion as a whole only when it took this note or its skill', () => {
    const entry = (target: string) => ({ sha: 'abc1234', date: '', message: `eve: delete ${target} (trung)` }) as HistoryEntry;
    expect(deletionOf('notes/a (1).md', entry('notes/a (1).md'))).toBe('abc1234');
    expect(deletionOf('skills/x/SKILL.md', entry('skills/x/'))).toBe('abc1234');
    expect(deletionOf('notes/du-an/a.md', entry('notes/du-an/'))).toBeNull();
    expect(deletionOf('notes/a.md', undefined)).toBeNull();
  });

  it('closes and opens the note panel and remembers it', async () => {
    renderPage();
    const user = userEvent.setup();
    const button = await screen.findByRole('button', { name: 'Đóng khung ghi chú' });
    expect(screen.getByText(/Chọn một ghi chú/)).toBeInTheDocument();
    await user.click(button);
    expect(screen.queryByText(/Chọn một ghi chú/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Mở khung ghi chú' })).toHaveAttribute('aria-pressed', 'false');
    expect(JSON.parse(localStorage.getItem('eve.brain.panel') ?? '{}')).toMatchObject({ open: false });
  });

  it('says when the Second Brain cannot be loaded and retries', async () => {
    api.queue('GET /api/brain/graph', jsonResponse(500, { error: { code: 'internal_error', message: 'x' } }));
    renderPage();
    expect(await screen.findByText('Không tải được Second Brain.')).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Thử lại' }));
    await waitFor(() => expect(screen.queryByText('Không tải được Second Brain.')).not.toBeInTheDocument());
  });
});

describe('BrainPage over the graph (v0.0.3 2D)', () => {
  it('labels the largest folders, lights one up, and opens the capability pages', async () => {
    api.queue('GET /api/agents', jsonResponse(200, { agents: [{ slug: 'a' }, { slug: 'b' }], tags: [], core: {} }));
    api.queue('GET /api/skills', jsonResponse(200, [{ slug: 's' }]));
    api.queue('GET /api/workflows', jsonResponse(200, []));
    renderPage();
    const cats = await screen.findByRole('list', { name: 'Thư mục lớn nhất' });
    const labels = within(cats).getAllByRole('button');
    expect(labels.map((b) => b.textContent)).toEqual(['notes1 · 50%', 'mang1 · 50%']);
    const user = userEvent.setup();
    await user.click(labels[1] as HTMLElement);
    expect(labels[1]).toHaveAttribute('aria-pressed', 'true');
    const caps = await screen.findByRole('navigation', { name: 'Năng lực của bộ não' });
    expect(within(caps).getByRole('button', { name: '2 Trợ lý' })).toBeInTheDocument();
    expect(within(caps).getByRole('button', { name: '1 Kỹ năng' })).toBeInTheDocument();
    expect(within(caps).getByRole('button', { name: '0 Quy trình' })).toBeInTheDocument();
  });

  it('labels each project and lights up the notes linked to it', async () => {
    api.queue(
      'GET /api/projects/graph',
      jsonResponse(200, [
        { id: 'p1', name: 'Mạng công ty', color: 'teal', folder: 'projects/mang-cong-ty/', notes: [B.path] },
        { id: 'p2', name: 'Trống', color: 'blue', folder: 'projects/trong/', notes: [] },
      ]),
    );
    renderPage();
    const list = await screen.findByRole('list', { name: 'Dự án' });
    const [label, ...rest] = within(list).getAllByRole('button');
    expect(rest).toEqual([]);
    expect(label).toHaveTextContent('Mạng công ty1');
    const user = userEvent.setup();
    await user.click(label as HTMLElement);
    expect(label).toHaveAttribute('aria-pressed', 'true');
    // The folder labels and the project labels share one focus.
    const folders = within(screen.getByRole('list', { name: 'Thư mục lớn nhất' })).getAllByRole('button');
    expect(folders.every((b) => b.getAttribute('aria-pressed') === 'false')).toBe(true);
    await user.click(label as HTMLElement);
    expect(label).toHaveAttribute('aria-pressed', 'false');
  });

  it('hides the overlay with the eye button and remembers it', async () => {
    renderPage();
    await screen.findByRole('list', { name: 'Thư mục lớn nhất' });
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Ẩn nhãn thư mục và dải năng lực' }));
    expect(screen.queryByRole('list', { name: 'Thư mục lớn nhất' })).toBeNull();
    expect(localStorage.getItem('eve.brain.overlay')).toBe('hidden');
    expect(screen.getByRole('button', { name: 'Hiện nhãn thư mục và dải năng lực' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('replays the brain growing in the order the notes were made', async () => {
    api.queue('GET /api/brain/graph/timeline', jsonResponse(200, { [A.path]: 200, [B.path]: 100 }));
    renderPage();
    await screen.findByRole('img', { name: /2 ghi chú/ });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime.bind(vi) });
    await user.click(screen.getByRole('button', { name: 'Chiếu lại quá trình bộ não lớn lên' }));
    expect(await screen.findByText('0 ghi chú · 0 liên kết')).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(170);
    });
    expect(screen.getByText('1 ghi chú · 0 liên kết')).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(170);
    });
    expect(screen.getByText('2 ghi chú · 2 liên kết')).toBeInTheDocument();
    await act(async () => {
      vi.advanceTimersByTime(400);
    });
    // Done: the full graph again, missing notes included.
    expect(screen.getByRole('button', { name: 'Chiếu lại quá trình bộ não lớn lên' })).toHaveAttribute('aria-pressed', 'false');
  });

  it('shows only the list when the graph is turned off in Settings', async () => {
    api.queue('GET /api/auth/display', jsonResponse(200, { version: 1, graph: false, server_timezone: 'Asia/Ho_Chi_Minh' }));
    await loadDisplay();
    renderPage();
    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Đồ thị' })).toBeNull();
    expect(screen.getByText('Đồ thị đang tắt trong Cài đặt > Hiển thị.')).toBeInTheDocument();
  });
});

describe('Second Brain on a phone (v0.1.29)', () => {
  it('starts with the list; a note opens over it', async () => {
    asPhone();
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/brain']}>
        <PhoneScreen title="Second Brain">
          <Routes>
            <Route path="/brain" element={<BrainPage />} />
          </Routes>
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: /^Kiểm tra hằng tuần/ }));
    expect(await screen.findByText(/Ngưỡng ở/)).toBeInTheDocument();
    expect(calls('GET', `/api/brain/notes/${B.path}`)).toHaveLength(1);
    expect(screen.queryByRole('button', { name: /^Ngưỡng cảnh báo.*notes/ })).not.toBeInTheDocument();
  });

  it('orders the list as picked in "⋯" and remembers it', async () => {
    asPhone();
    const week = (n: number, day: string) => ({ path: `notes/tuan-${n}.md`, title: `Tuần ${n}`, folder: 'notes', tags: [], modified_at: `2026-11-${day}T03:00:00Z` });
    const more = [week(9, '10'), week(10, '28')];
    const nodes = more.map((n) => ({ id: n.path, title: n.title, folder: 'notes', tags: [], missing: false }));
    for (let i = 0; i < 2; i += 1) {
      api.queue('GET /api/brain/notes', jsonResponse(200, [...SUMMARIES, ...more]));
      api.queue('GET /api/brain/graph', jsonResponse(200, { ...GRAPH, nodes: [...GRAPH.nodes, ...nodes] }));
    }
    const user = userEvent.setup();
    const show = () =>
      render(
        <MemoryRouter initialEntries={['/brain']}>
          <PhoneScreen title="Second Brain">
            <Routes>
              <Route path="/brain" element={<BrainPage />} />
            </Routes>
          </PhoneScreen>
        </MemoryRouter>,
      );
    const titles = () => [...document.querySelectorAll('.ph-list .ph-main b')].map((el) => el.textContent ?? '');
    const first = show();
    await screen.findByRole('button', { name: /^Kiểm tra hằng tuần/ });
    const pick = async (name: string) => {
      await user.click(screen.getByRole('button', { name: 'Thao tác của trang' }));
      const row = within(screen.getByRole('dialog')).getByRole('button', { name });
      const on = row.getAttribute('aria-pressed');
      await user.click(row);
      return on;
    };
    // As the server gives them, so that no order comes for free.
    expect(titles()).toEqual(['Tuần 10', 'Kiểm tra hằng tuần', 'Ngưỡng cảnh báo', 'Tuần 9']);
    expect(await pick('Nhiều liên kết trước')).toBe('false');
    expect(titles()).toEqual(['Ngưỡng cảnh báo', 'Kiểm tra hằng tuần', 'Tuần 9', 'Tuần 10']);
    expect(await pick('Theo tên')).toBe('false');
    const byName = ['Kiểm tra hằng tuần', 'Ngưỡng cảnh báo', 'Tuần 9', 'Tuần 10'];
    expect(titles()).toEqual(byName);
    first.unmount();
    show();
    await screen.findByRole('button', { name: /^Kiểm tra hằng tuần/ });
    expect(titles()).toEqual(byName);
    expect(await pick('Theo tên')).toBe('true');
    expect(await pick('Mới sửa trước')).toBe('false');
    expect(titles()[0]).toBe('Tuần 10');
  });

  it('a link to a note is one step back, also when it opens the note', async () => {
    asPhone();
    const user = userEvent.setup();
    function From() {
      return <Link to={`/brain?note=${encodeURIComponent(A.path)}`}>Mở ghi chú</Link>;
    }
    function Back() {
      const navigate = useNavigate();
      return <button onClick={() => void navigate(-1)}>Lùi</button>;
    }
    render(
      <MemoryRouter initialEntries={['/partners']}>
        <PhoneScreen title="Second Brain">
          <Back />
          <Routes>
            <Route path="/partners" element={<From />} />
            <Route path="/brain" element={<BrainPage />} />
          </Routes>
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(screen.getByRole('link', { name: 'Mở ghi chú' }));
    await waitFor(() => expect(calls('GET', `/api/brain/notes/${A.path}`)).toHaveLength(1));
    await screen.findByText(A.title, { selector: 'h1, h2, input, .pb-title, .pb-title *' });
    await user.click(screen.getByRole('button', { name: 'Lùi' }));
    expect(await screen.findByRole('link', { name: 'Mở ghi chú' })).toBeInTheDocument();
  });

  it('searches in the graph too and lists what Eve can do in "⋯"', async () => {
    asPhone();
    api.queue('GET /api/agents', jsonResponse(200, { agents: [{ slug: 'a' }, { slug: 'b' }], tags: [], core: {} }));
    api.queue('GET /api/skills', jsonResponse(200, [{ slug: 's' }]));
    api.queue('GET /api/workflows', jsonResponse(200, []));
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/brain']}>
        <PhoneScreen title="Second Brain">
          <Routes>
            <Route path="/brain" element={<BrainPage />} />
          </Routes>
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: 'Xem đồ thị' }));
    const bar = within(screen.getByRole('banner'));
    await user.click(bar.getByRole('button', { name: 'Thao tác của trang' }));
    const menu = within(await screen.findByRole('dialog'));
    expect(await menu.findByRole('button', { name: 'Trợ lý (2)' })).toBeInTheDocument();
    expect(menu.getByRole('button', { name: 'Kỹ năng (1)' })).toBeInTheDocument();
    expect(menu.getByRole('button', { name: 'Quy trình (0)' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await user.click(bar.getByRole('button', { name: 'Tìm trong Second Brain' }));
    await user.keyboard('nguong');
    await user.click(await screen.findByRole('button', { name: '1 ghi chú khớp. Xem trong danh sách' }));
    expect(await screen.findByRole('button', { name: /^Ngưỡng cảnh báo/ })).toBeInTheDocument();
  });

  it('keeps the note that was opened last when an older one answers later (DEV4-05)', async () => {
    let late: (r: Response) => void = () => undefined;
    api.queue(`GET /api/brain/notes/${A.path}`, new Promise<Response>((done) => (late = done)));
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Danh sách' }));
    const table = await screen.findByRole('table');
    await user.click(within(table).getByRole('button', { name: /Ngưỡng/ }));
    await user.click(within(table).getByRole('button', { name: /Kiểm tra/ }));
    expect(await screen.findByRole('heading', { name: 'Kiểm tra hằng tuần' })).toBeInTheDocument();
    await act(async () => {
      late(jsonResponse(200, A));
      await new Promise((done) => setTimeout(done, 20));
    });
    expect(screen.getByRole('heading', { name: 'Kiểm tra hằng tuần' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Ngưỡng cảnh báo' })).toBeNull();
  });
});
