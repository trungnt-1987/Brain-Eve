// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, asTurningPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import { setConfirmHandler } from '../../ui/confirm';
import { countText, formatSize, openKind } from './api';
import { FilesPage } from './FilesPage';

const ROOT = {
  path: '',
  upload_max_bytes: 100 * 1024 * 1024,
  entries: [
    { name: 'notes', path: 'notes', kind: 'dir', size: null, modified_at: null },
    { name: 'ghi-chu.txt', path: 'ghi-chu.txt', kind: 'file', size: 12, modified_at: '2026-12-05T09:00:00Z' },
  ],
};
const NOTES = { path: 'notes', upload_max_bytes: ROOT.upload_max_bytes, entries: [] };
const TEXT = { path: 'ghi-chu.txt', text: 'Xin chào', content_hash: 'h1', size: 9, modified_at: '2026-12-05T09:00:00Z' };

let fetchApi: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  fetchApi = routedFetch({
    'GET /api/files/list': () => jsonResponse(200, ROOT),
    'GET /api/files/text': () => jsonResponse(200, TEXT),
    'PUT /api/files/text': () => jsonResponse(200, { path: 'ghi-chu.txt', commit: 'abc1234' }),
    'POST /api/files/create': () => jsonResponse(201, { path: 'notes', commit: 'c0ffee1' }),
    'POST /api/files/delete': () => jsonResponse(200, { path: 'ghi-chu.txt', commit: 'dead123' }),
    'GET /api/files/delete/check': () => jsonResponse(200, { unrecoverable: 0 }),
    'POST /api/brain/revert': () => jsonResponse(200, { commit: 'beef456' }),
    'GET /api/files/search': () =>
      jsonResponse(200, [
        { name: 'ghi-chu.txt', path: 'notes/ghi-chu.txt', kind: 'file', size: 9, modified_at: null, match: 'content', line: 3, snippet: 'Xin chào' },
      ]),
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

const callsTo = (method: string, path: string) =>
  fetchApi.fn.mock.calls.filter(([url, init]) => String(url).includes(path) && (init?.method ?? 'GET') === method);

const bodyOf = (method: string, path: string) =>
  callsTo(method, path).map(([, init]) => JSON.parse(String(init?.body ?? 'null')) as unknown);

function renderPage(at = '/files') {
  return render(
    <MemoryRouter initialEntries={[at]}>
      <FilesPage />
    </MemoryRouter>,
  );
}

describe('Tệp tin', () => {
  it('lists the folder, opens a text file and saves it against the hash it read', async () => {
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'ghi-chu.txt' }));
    const editor = await screen.findByRole('textbox', { name: 'Nội dung của ghi-chu.txt' });
    expect(editor).toHaveValue('Xin chào');
    await user.type(editor, ' anh');
    expect(screen.getByText('Chưa lưu')).toBeInTheDocument();
    await user.keyboard('{Control>}s{/Control}');
    await waitFor(() =>
      expect(bodyOf('PUT', '/api/files/text')).toEqual([{ path: 'ghi-chu.txt', text: 'Xin chào anh', base_hash: 'h1' }]),
    );
  });

  it('on a phone, a name being typed is not asked for over another folder', async () => {
    const turn = asTurningPhone();
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/files']}>
        <PhoneScreen title="Tệp tin">
          <FilesPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const start = async () => {
      await user.click(await screen.findByRole('button', { name: 'Thao tác khác: ghi-chu.txt' }));
      await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Đổi tên' }));
      await user.type(within(screen.getByRole('dialog', { name: 'Đổi tên' })).getByRole('textbox'), 'gia');
    };
    await start();
    turn(false);
    turn(true);
    expect(within(screen.getByRole('dialog', { name: 'Đổi tên' })).getByRole('textbox')).toHaveValue('ghi-chu.txtgia');
    turn(false);
    fetchApi.queue('GET /api/files/list', jsonResponse(200, NOTES));
    await user.click(screen.getByRole('button', { name: 'notes' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'ghi-chu.txt' })).toBeNull());
    turn(true);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('says the file changed elsewhere when the save is refused', async () => {
    fetchApi.queue('PUT /api/files/text', jsonResponse(409, { error: { code: 'conflict', message: 'changed' } }));
    renderPage('/files?file=ghi-chu.txt');
    const user = userEvent.setup();
    const editor = await screen.findByRole('textbox', { name: 'Nội dung của ghi-chu.txt' });
    await user.type(editor, '!');
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByText(/Tệp đã đổi ở nơi khác/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tải lại tệp' })).toBeInTheDocument();
  });

  it('creates a folder, deletes a file and offers Hoàn tác', async () => {
    answerConfirm(true);
    renderPage();
    const user = userEvent.setup();
    await screen.findByRole('button', { name: 'ghi-chu.txt' });
    await user.click(screen.getByRole('button', { name: /Thư mục/ }));
    await user.type(screen.getByRole('textbox', { name: 'Tên thư mục mới' }), 'notes');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    await waitFor(() => expect(bodyOf('POST', '/api/files/create')).toEqual([{ folder: '', name: 'notes', kind: 'dir' }]));
    await user.click(screen.getByRole('button', { name: 'Xoá ghi-chu.txt' }));
    await waitFor(() => expect(bodyOf('POST', '/api/files/delete')).toEqual([{ path: 'ghi-chu.txt' }]));
    await user.click(await screen.findByRole('button', { name: 'Hoàn tác' }));
    await waitFor(() => expect(bodyOf('POST', '/api/brain/revert')).toEqual([{ sha: 'dead123' }]));
  });

  it('warns before deleting a file that is not in the history (QA3-009)', async () => {
    const asked: string[] = [];
    setConfirmHandler((options) => {
      asked.push(options.body);
      return Promise.resolve(false);
    });
    try {
      fetchApi.queue('GET /api/files/delete/check', jsonResponse(200, { unrecoverable: 1 }));
      fetchApi.queue('GET /api/files/delete/check', jsonResponse(200, { unrecoverable: 3 }));
      renderPage();
      const user = userEvent.setup();
      await user.click(await screen.findByRole('button', { name: 'Xoá ghi-chu.txt' }));
      await waitFor(() => expect(asked).toHaveLength(1));
      expect(asked[0]).toContain('xoá là mất hẳn, không Hoàn tác được');
      expect(asked[0]).toContain('25 MB');
      await user.click(screen.getByRole('button', { name: 'Xoá notes' }));
      await waitFor(() => expect(asked).toHaveLength(2));
      expect(asked[1]).toContain('có 3 tệp không nằm trong lịch sử bộ não');
      // "Huỷ" both times: nothing was deleted.
      expect(callsTo('POST', '/api/files/delete')).toHaveLength(0);
    } finally {
      setConfirmHandler(null);
    }
  });

  it('says a refusal in the language of the page (QA3-010)', async () => {
    fetchApi.queue(
      'POST /api/files/create',
      jsonResponse(409, { error: { code: 'conflict', message: 'a file or folder with this name already exists', details: { reason: 'name_exists' } } }),
    );
    renderPage();
    const user = userEvent.setup();
    await screen.findByRole('button', { name: 'ghi-chu.txt' });
    await user.click(screen.getByRole('button', { name: /Thư mục/ }));
    await user.type(screen.getByRole('textbox', { name: 'Tên thư mục mới' }), 'notes');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Đã có tệp hoặc thư mục mang tên này. Hãy chọn tên khác.');
  });

  it('says a linked file is gone, without a download link (QA7-006)', async () => {
    fetchApi.queue('GET /api/files/text', jsonResponse(404, { error: { code: 'not_found', message: 'file not found' } }));
    renderPage('/files?file=khong-co-that.txt');
    expect(await screen.findByText('Tệp này không còn (đã xoá hoặc đổi tên).')).toBeInTheDocument();
    expect(screen.queryByText(/không phải tệp chữ/)).toBeNull();
    expect(screen.queryByRole('link', { name: 'Tải' })).toBeNull();
  });

  it('brings the viewer into view on a narrow screen (QA7-005)', async () => {
    const scrolled = vi.fn();
    Element.prototype.scrollIntoView = scrolled;
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('max-width: 1199px'), addEventListener: () => undefined, removeEventListener: () => undefined }));
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'ghi-chu.txt' }));
    await screen.findByRole('textbox', { name: 'Nội dung của ghi-chu.txt' });
    // When the file opens, and again when its text has come.
    expect(scrolled).toHaveBeenCalledTimes(2);
    expect(document.activeElement).toBe(screen.getByRole('article', { name: 'ghi-chu.txt' }));
  });

  it('searches inside files and jumps to the folder of a result', async () => {
    fetchApi.queue('GET /api/files/list', jsonResponse(200, ROOT));
    renderPage();
    const user = userEvent.setup();
    await screen.findByRole('button', { name: 'ghi-chu.txt' });
    await user.click(screen.getByRole('button', { name: 'Nội dung' }));
    await user.type(screen.getByRole('searchbox', { name: /Tìm tệp/ }), 'chào');
    expect(await screen.findByText(/dòng 3/)).toBeInTheDocument();
    expect(String(callsTo('GET', '/api/files/search')[0]?.[0])).toContain('scope=content');
    fetchApi.queue('GET /api/files/list', jsonResponse(200, NOTES));
    await user.click(screen.getByRole('button', { name: 'Vị trí' }));
    await waitFor(() => expect(String(callsTo('GET', '/api/files/list').at(-1)?.[0])).toContain('path=notes'));
  });

  it('knows how each file opens and counts words', () => {
    expect(openKind('a.md')).toBe('note');
    expect(openKind('a.PNG')).toBe('image');
    expect(openKind('a.pdf')).toBe('pdf');
    expect(openKind('a.zip')).toBe('other');
    expect(countText('# Tiêu đề\n[[Trang|nhãn]] hai', true).words).toBe(4);
    expect(formatSize(1536, 'en')).toBe('1.5 KB');
    // A crafted text must not freeze the tab (the link patterns are bounded).
    const started = performance.now();
    countText('[[a'.repeat(20000), true);
    expect(performance.now() - started).toBeLessThan(1500);
  });
});

describe('Tệp tin on a phone (v0.1.29)', () => {
  beforeEach(() => asPhone());

  function open(at = '/files') {
    render(
      <MemoryRouter initialEntries={[at]}>
        <PhoneScreen title="Tệp tin">
          <FilesPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    return userEvent.setup();
  }

  it('one row per file with its actions behind "⋯", deleting last', async () => {
    const ask = answerConfirm(true);
    const user = open();
    await user.click(await screen.findByRole('button', { name: 'Thao tác khác: ghi-chu.txt' }));
    const rows = within(screen.getByRole('dialog', { name: 'ghi-chu.txt' })).getAllByRole('button');
    expect(rows.at(-1)).toHaveTextContent(/^Xoá/);
    await user.click(rows.at(-1) as HTMLElement);
    await waitFor(() => expect(callsTo('POST', '/api/files/delete')).toHaveLength(1));
    expect(ask).toHaveBeenCalledTimes(1);
  });

  it('opens a text file over the list and goes back from the top bar', async () => {
    const user = open();
    await user.click(await screen.findByRole('button', { name: /^ghi-chu\.txt/ }));
    expect(await screen.findByDisplayValue('Xin chào')).toBeInTheDocument();
    const banner = within(screen.getByRole('banner'));
    expect(banner.getByRole('heading', { level: 2, name: 'ghi-chu.txt' })).toBeInTheDocument();
    await user.click(banner.getAllByRole('button')[0] as HTMLElement);
    expect(await screen.findByRole('button', { name: 'Thao tác khác: ghi-chu.txt' })).toBeInTheDocument();
  });
});
