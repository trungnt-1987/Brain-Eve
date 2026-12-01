// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// PR 2b-2 on "Quản lý bộ não": delete to the trash, export, import, open a folder, the trash.
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { ApiError, setCsrfToken } from '../api';
import i18n from '../i18n';
import { BRAIN, jsonResponse, routedFetch } from '../test-utils';
import { type BrainInfo, type ImportJob, polling, sendFile } from './api';
import { BrainsValueProvider } from './BrainsContext';
import { BrainsPage } from './BrainsPage';

const WORK: BrainInfo = { ...BRAIN, id: 'work0002', label: 'Công ty', position: 1, is_default: false };
const TIES = {
  reminders: 3,
  webhooks: 1,
  channels: ['telegram'],
  mcp_servers: 0,
  plugins: 0,
  projects: 2,
  conversations: 12,
  learning: true,
};
const TRASHED = {
  id: 'old00003',
  label: 'Cũ',
  external_folder: false,
  trashed_at: '2026-11-20T08:00:00Z',
  purge_at: '2026-12-20T08:00:00Z',
};
const EMPTY_TRASH = { brains: [], days: 30 };
const FOLDERS_OFF = { enabled: false, roots: [], root: 0, path: '', folders: [], notes: 0 };

function job(over: Partial<ImportJob> = {}): ImportJob {
  return {
    id: 'a'.repeat(32),
    state: 'uploading',
    size: 10,
    received: 0,
    chunk: 4,
    kind: null,
    brain_id: null,
    label: null,
    disabled: [],
    skipped: 0,
    error: null,
    tries_left: 5,
    ...over,
  };
}

let api: ReturnType<typeof routedFetch>;
const reload = vi.fn(() => Promise.resolve());

function bodies(key: string): unknown[] {
  return api.fn.mock.calls
    .filter((c) => `${c[1]?.method ?? 'GET'} ${String(c[0])}` === key)
    .map((c) => (typeof c[1]?.body === 'string' ? JSON.parse(c[1].body) : c[1]?.body));
}

function renderPage(current: BrainInfo = BRAIN, brains: BrainInfo[] = [BRAIN, WORK], maxBrains = 10) {
  return render(
    <BrainsValueProvider value={{ current, brains, maxBrains, reload }}>
      <MemoryRouter>
        <BrainsPage />
      </MemoryRouter>
    </BrainsValueProvider>,
  );
}

function row(name: string): HTMLElement {
  const li = screen.getAllByText(name, { selector: 'b' })[0]?.closest('li');
  if (!li) throw new Error(`no row ${name}`);
  return li;
}

beforeEach(async () => {
  api = routedFetch({
    'GET /api/brains/trash': () => jsonResponse(200, EMPTY_TRASH),
    'GET /api/brains/folders': () => jsonResponse(200, FOLDERS_OFF),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  reload.mockClear();
  polling.ms = 1;
  polling.retryMs = 1;
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('delete to the trash', () => {
  it('refuses the default Brain without asking for a code', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(within(row('Brain chính')).getByRole('button', { name: 'Xoá' }));
    expect(screen.getByText(/là bộ não mặc định nên chưa xoá được/)).toBeInTheDocument();
    expect(screen.queryByLabelText(/Mã TOTP/)).toBeNull();
    expect(bodies('GET /api/brains/main0001/ties')).toEqual([]);
  });

  it('lists what stops, then moves the Brain with a TOTP code', async () => {
    api.queue('GET /api/brains/work0002/ties', jsonResponse(200, TIES));
    api.queue('POST /api/brains/work0002/trash', jsonResponse(200, { ...TRASHED, id: 'work0002', label: 'Công ty' }));
    api.queue('GET /api/brains/trash', jsonResponse(200, EMPTY_TRASH));
    api.queue('GET /api/brains/trash', jsonResponse(200, { brains: [{ ...TRASHED, id: 'work0002', label: 'Công ty' }], days: 30 }));
    const user = userEvent.setup();
    renderPage();
    await user.click(within(row('Công ty')).getByRole('button', { name: 'Xoá' }));
    expect(await screen.findByText('Nhắc hẹn và việc định kỳ: 3')).toBeInTheDocument();
    expect(screen.getByText('Kênh nhắn tin ngừng trả lời: telegram')).toBeInTheDocument();
    expect(screen.getByText('Tự học dừng')).toBeInTheDocument();
    expect(screen.getByText(/2 dự án và 12 hội thoại/)).toBeInTheDocument();
    const confirm = screen.getByRole('button', { name: 'Chuyển vào Thùng rác' });
    expect(confirm).toBeDisabled();
    await user.type(screen.getByLabelText(/Mã TOTP/), '123456');
    await user.click(confirm);
    expect(await screen.findByText('Đã chuyển "Công ty" vào Thùng rác.')).toBeInTheDocument();
    expect(bodies('POST /api/brains/work0002/trash')).toEqual([{ code: '123456' }]);
    expect(reload).toHaveBeenCalledOnce();
    expect(await screen.findByText(/Xoá ngày/)).toBeInTheDocument();
  });

  it('goes to the default Brain when the open one is deleted', async () => {
    const assign = vi.fn();
    vi.stubGlobal('location', { ...window.location, assign });
    api.queue('GET /api/brains/work0002/ties', jsonResponse(200, { ...TIES, reminders: 0, webhooks: 0, channels: [], learning: false }));
    api.queue('POST /api/brains/work0002/trash', jsonResponse(200, { ...TRASHED, id: 'work0002' }));
    const user = userEvent.setup();
    renderPage(WORK);
    await user.click(within(row('Công ty')).getByRole('button', { name: 'Xoá' }));
    expect(await screen.findByText(/Không có việc nền nào đang chạy/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Mã TOTP/), '123456');
    await user.click(screen.getByRole('button', { name: 'Chuyển vào Thùng rác' }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith('/b/main0001/overview'));
  });
});

describe('export', () => {
  it('packs "Chỉ tri thức" and offers the download', async () => {
    const working = { id: 'b'.repeat(32), kind: 'knowledge', state: 'working', name: '', size: 0, error: null };
    const ready = { ...working, state: 'ready', name: 'brain-chinh-tri-thuc-20261127-1100.zip', size: 2048 };
    api.queue('POST /api/brains/main0001/export', jsonResponse(202, working));
    api.queue(`GET /api/brains/exports/${working.id}`, jsonResponse(200, ready));
    const user = userEvent.setup();
    renderPage();
    await user.click(within(row('Brain chính')).getByRole('button', { name: 'Xuất' }));
    expect(screen.getByLabelText(/Chỉ tri thức/)).toBeChecked();
    await user.click(screen.getByRole('button', { name: 'Tạo tệp' }));
    const link = await screen.findByRole('link', { name: /Tải về brain-chinh-tri-thuc/ });
    expect(link).toHaveAttribute('href', `/api/brains/exports/${working.id}/file`);
    expect(link).toHaveTextContent('2 KB');
    expect(bodies('POST /api/brains/main0001/export')).toEqual([{ kind: 'knowledge', code: '', password: '' }]);
  });

  it('asks for a long, repeated password and a code for "Toàn bộ"', async () => {
    const failed = { id: 'c'.repeat(32), kind: 'full', state: 'failed', name: '', size: 0, error: 'disk_full' };
    api.queue('POST /api/brains/main0001/export', jsonResponse(202, { ...failed, state: 'working', error: null }));
    api.queue(`GET /api/brains/exports/${failed.id}`, jsonResponse(200, failed));
    const user = userEvent.setup();
    renderPage();
    await user.click(within(row('Brain chính')).getByRole('button', { name: 'Xuất' }));
    await user.click(screen.getByLabelText(/Toàn bộ/));
    expect(screen.getByText(/Quên mật khẩu này/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Mã TOTP/), '654321');
    const make = screen.getByRole('button', { name: 'Tạo tệp' });
    await user.type(screen.getByLabelText('Mật khẩu tệp'), 'ngan');
    expect(make).toBeDisabled();
    expect(screen.getByText('Mật khẩu cần ít nhất 12 ký tự.')).toBeInTheDocument();
    await user.clear(screen.getByLabelText('Mật khẩu tệp'));
    await user.type(screen.getByLabelText('Mật khẩu tệp'), 'mat-khau-rat-dai');
    await user.type(screen.getByLabelText('Nhập lại mật khẩu'), 'mat-khau-rat-dax');
    expect(screen.getByText('Hai mật khẩu chưa khớp.')).toBeInTheDocument();
    await user.clear(screen.getByLabelText('Nhập lại mật khẩu'));
    await user.type(screen.getByLabelText('Nhập lại mật khẩu'), 'mat-khau-rat-dai');
    await user.click(make);
    expect(await screen.findByRole('alert')).toHaveTextContent('Ổ đĩa sắp đầy');
    expect(bodies('POST /api/brains/main0001/export')).toEqual([
      { kind: 'full', code: '654321', password: 'mat-khau-rat-dai' },
    ]);
  });
});

describe('import', () => {
  it('sends the file in pieces and lists what was switched off, with links', async () => {
    const id = 'a'.repeat(32);
    api.queue('POST /api/brains/imports', jsonResponse(201, job()));
    api.queue(`PUT /api/brains/imports/${id}`, jsonResponse(200, job({ received: 4 })));
    api.queue(`PUT /api/brains/imports/${id}`, jsonResponse(200, job({ received: 8 })));
    api.queue(`PUT /api/brains/imports/${id}`, jsonResponse(200, job({ received: 10 })));
    api.queue(`POST /api/brains/imports/${id}/finish`, jsonResponse(202, job({ state: 'working', received: 10 })));
    const done = job({
      state: 'done',
      received: 10,
      kind: 'full',
      brain_id: 'new00004',
      label: 'Bản sao',
      skipped: 2,
      disabled: [
        { key: 'plugins', label: 'Plugin', count: 2, screen: 'Công cụ', path: '/b/new00004/settings/tools' },
        { key: 'channels', label: 'Kênh', count: 1, screen: 'Kênh', path: 'javascript:alert(1)' },
      ],
    });
    api.queue(`GET /api/brains/imports/${id}`, jsonResponse(200, done));
    const user = userEvent.setup();
    renderPage();
    const file = new File(['PK-0123456'], 'brain.zip', { type: 'application/zip' });
    await user.upload(screen.getByLabelText('Tệp'), file);
    expect(await screen.findByText(/Tệp \.zip/)).toBeInTheDocument();
    await user.type(screen.getByLabelText('Tên bộ não mới'), 'Bản sao');
    await user.click(screen.getByRole('button', { name: 'Nhập' }));
    expect(await screen.findByText('Đã tạo bộ não "Bản sao".')).toBeInTheDocument();
    const puts = api.fn.mock.calls.filter((c) => c[1]?.method === 'PUT').map((c) => String(c[0]));
    expect(puts).toEqual([0, 4, 8].map((o) => `/api/brains/imports/${id}?offset=${o}`));
    expect(bodies('POST /api/brains/imports')).toEqual([{ size: 10, name: 'brain.zip' }]);
    expect(bodies(`POST /api/brains/imports/${id}/finish`)).toEqual([{ label: 'Bản sao', password: '' }]);
    const off = screen.getByText('Các mục đã tắt sau khi nhập.').closest('div') as HTMLElement;
    expect(within(off).getByRole('link', { name: 'bật lại ở Công cụ' })).toHaveAttribute('href', '/b/new00004/settings/tools');
    // A link the server should never send is not made a link.
    expect(within(off).getAllByRole('link')).toHaveLength(1);
    expect(within(off).getByText(/Kênh nhắn tin \(nhập token, ghép đôi lại\): 1/)).toBeInTheDocument();
    expect(screen.getByText(/Đã bỏ qua 2 tệp/)).toBeInTheDocument();
    expect(reload).toHaveBeenCalledOnce();
  });

  it('asks again for the password of a sealed file without sending it again', async () => {
    const id = 'a'.repeat(32);
    api.queue('POST /api/brains/imports', jsonResponse(201, job()));
    api.queue(`PUT /api/brains/imports/${id}`, jsonResponse(200, job({ received: 10 })));
    api.queue(`POST /api/brains/imports/${id}/finish`, jsonResponse(202, job({ state: 'working', received: 10 })));
    api.queue(
      `GET /api/brains/imports/${id}`,
      jsonResponse(200, job({ received: 10, error: 'wrong_password', tries_left: 4 })),
    );
    api.queue(`POST /api/brains/imports/${id}/finish`, jsonResponse(202, job({ state: 'working', received: 10 })));
    api.queue(
      `GET /api/brains/imports/${id}`,
      jsonResponse(200, job({ state: 'done', received: 10, brain_id: 'new00004', label: 'Toàn bộ' })),
    );
    const user = userEvent.setup();
    renderPage();
    await user.upload(screen.getByLabelText('Tệp'), new File(['EVEBRAIN\x01x'], 'b.eve-brain'));
    expect(await screen.findByText(/cần mật khẩu tệp/)).toBeInTheDocument();
    await user.type(screen.getByLabelText('Mật khẩu tệp'), 'sai-mat-khau-roi');
    await user.click(screen.getByRole('button', { name: 'Nhập' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Sai mật khẩu tệp');
    expect(screen.getByText(/Còn 4 lần thử/)).toBeInTheDocument();
    await user.type(screen.getByLabelText('Mật khẩu tệp'), 'mat-khau-dung-roi');
    await user.click(screen.getByRole('button', { name: 'Nhập' }));
    expect(await screen.findByText('Đã tạo bộ não "Toàn bộ".')).toBeInTheDocument();
    expect(bodies(`POST /api/brains/imports/${id}/finish`)).toEqual([
      { label: null, password: 'sai-mat-khau-roi' },
      { label: null, password: 'mat-khau-dung-roi' },
    ]);
    expect(api.fn.mock.calls.filter((c) => c[1]?.method === 'PUT')).toHaveLength(1);
  });
});

describe('sendFile', () => {
  const blob = new Blob(['0123456789']);

  it('resumes where the server stands and retries a lost piece', async () => {
    const id = 'a'.repeat(32);
    const fn = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse(409, { error: { code: 'upload_offset', message: 'x', details: { received: 4 } } }),
      )
      .mockRejectedValueOnce(new TypeError('network'))
      .mockResolvedValueOnce(jsonResponse(200, job({ received: 8 })))
      .mockResolvedValueOnce(jsonResponse(200, job({ received: 10 })));
    vi.stubGlobal('fetch', fn);
    const seen: number[] = [];
    const wait = vi.fn(() => Promise.resolve());
    const result = await sendFile(job(), blob, (n) => seen.push(n), undefined, wait);
    expect(result.received).toBe(10);
    expect(fn.mock.calls.map((c) => String(c[0]))).toEqual(
      [0, 4, 4, 8].map((o) => `/api/brains/imports/${id}?offset=${o}`),
    );
    expect(seen).toEqual([8, 10]);
    expect(wait).toHaveBeenCalledOnce();
  });

  it('stops on an answer a retry will not change', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>().mockResolvedValue(jsonResponse(413, { error: { code: 'file_too_large', message: 'x' } })),
    );
    await expect(sendFile(job(), blob, () => undefined)).rejects.toBeInstanceOf(ApiError);
  });

  it('waits while the server still reads a piece whose connection dropped', async () => {
    const fn = vi
      .fn<typeof fetch>()
      .mockRejectedValueOnce(new TypeError('network'))
      .mockResolvedValueOnce(jsonResponse(409, { error: { code: 'transfer_busy', message: 'x' } }))
      .mockResolvedValueOnce(jsonResponse(200, job({ received: 10, chunk: 10 })));
    vi.stubGlobal('fetch', fn);
    const wait = vi.fn(() => Promise.resolve());
    const result = await sendFile(job({ chunk: 10 }), blob, () => undefined, undefined, wait);
    expect(result.received).toBe(10);
    expect(wait).toHaveBeenCalledTimes(2);
  });

  it('gives up after three lost tries', async () => {
    const fn = vi.fn<typeof fetch>().mockRejectedValue(new TypeError('network'));
    vi.stubGlobal('fetch', fn);
    await expect(sendFile(job(), blob, () => undefined, undefined, () => Promise.resolve())).rejects.toThrow('network');
    expect(fn).toHaveBeenCalledTimes(4);
  });
});

describe('open a folder', () => {
  it('says how to switch it on when the server has no roots', async () => {
    renderPage();
    expect(await screen.findByText(/Người quản trị máy chủ đặt EVE_BRAIN_OPEN_ROOTS/)).toBeInTheDocument();
  });

  it('browses subfolders and opens one as a new Brain', async () => {
    const top = { enabled: true, roots: ['ghi-chu'], root: 0, path: '', notes: 3, folders: [{ name: 'obsidian', notes: 3, more: false }] };
    const inside = { ...top, path: 'obsidian', folders: [] };
    api.queue('GET /api/brains/folders?root=0&path=', jsonResponse(200, top));
    api.queue('GET /api/brains/folders?root=0&path=obsidian', jsonResponse(200, inside));
    api.queue('POST /api/brains/folders/open', jsonResponse(201, { ...WORK, id: 'ext00005', label: 'Obsidian', external_folder: true }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: /obsidian/ }));
    expect(await screen.findByText('Chọn ghi-chu/obsidian (3 ghi chú)')).toBeInTheDocument();
    const section = screen.getByRole('region', { name: 'Mở thư mục có sẵn trên máy chủ' });
    await user.type(within(section).getByLabelText('Tên bộ não'), 'Obsidian');
    await user.click(within(section).getByRole('button', { name: 'Mở làm bộ não mới' }));
    expect(await screen.findByText('Đã tạo bộ não "Obsidian".')).toBeInTheDocument();
    expect(bodies('POST /api/brains/folders/open')).toEqual([{ root: 0, path: 'obsidian', label: 'Obsidian' }]);
  });
});

describe('trash', () => {
  it('restores without a code and deletes for good with one', async () => {
    const other = { ...TRASHED, id: 'old00004', label: 'Rất cũ' };
    api.queue('GET /api/brains/trash', jsonResponse(200, { brains: [TRASHED, other], days: 30 }));
    api.queue('POST /api/brains/trash/old00003/restore', jsonResponse(200, { ...WORK, id: 'old00003', label: 'Cũ', paused: true }));
    api.queue('GET /api/brains/trash', jsonResponse(200, { brains: [other], days: 30 }));
    api.queue('POST /api/brains/trash/old00004/purge', jsonResponse(204, null));
    api.queue('GET /api/brains/trash', jsonResponse(200, EMPTY_TRASH));
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findAllByText(/Xoá ngày 20\/11\/2026, xoá vĩnh viễn ngày 20\/12\/2026/)).toHaveLength(2);
    await user.click(within(row('Cũ')).getByRole('button', { name: 'Khôi phục' }));
    expect(await screen.findByText('Đã khôi phục "Cũ" (đang tạm dừng).')).toBeInTheDocument();
    expect(reload).toHaveBeenCalledOnce();
    await user.click(within(row('Rất cũ')).getByRole('button', { name: 'Xoá vĩnh viễn ngay' }));
    await user.type(screen.getByLabelText(/Mã TOTP/), '111222');
    await user.click(screen.getByRole('button', { name: 'Xoá vĩnh viễn' }));
    expect(await screen.findByText('Đã xoá vĩnh viễn "Rất cũ".')).toBeInTheDocument();
    expect(bodies('POST /api/brains/trash/old00004/purge')).toEqual([{ code: '111222' }]);
    expect(await screen.findByText('Thùng rác trống.')).toBeInTheDocument();
  });

  it('asks to wait when a backup is running before deleting for good (EVE-106)', async () => {
    api.queue('GET /api/brains/trash', jsonResponse(200, { brains: [TRASHED], days: 30 }));
    api.queue(
      'POST /api/brains/trash/old00003/purge',
      jsonResponse(409, { error: { code: 'backup_busy', message: 'another backup job is running' } }),
    );
    const user = userEvent.setup();
    renderPage();
    await screen.findAllByText(/Xoá ngày 20\/11\/2026/);
    await user.click(within(row('Cũ')).getByRole('button', { name: 'Xoá vĩnh viễn ngay' }));
    await user.type(screen.getByLabelText(/Mã TOTP/), '111222');
    await user.click(screen.getByRole('button', { name: 'Xoá vĩnh viễn' }));
    expect(await screen.findByText(/Đang sao lưu, bộ não này nằm trong bản sao lưu/)).toBeInTheDocument();
  });

  it('says the list did not load instead of an empty trash, and loads again', async () => {
    api.queue('GET /api/brains/trash', jsonResponse(500, { error: { code: 'internal_error', message: 'x' } }));
    api.queue('GET /api/brains/trash', jsonResponse(200, { brains: [TRASHED], days: 30 }));
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText(/Chưa tải được Thùng rác/)).toBeInTheDocument();
    expect(screen.queryByText('Thùng rác trống.')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Thử lại' }));
    expect(await screen.findByText('Cũ', { selector: 'b' })).toBeInTheDocument();
    expect(screen.queryByText(/Chưa tải được Thùng rác/)).not.toBeInTheDocument();
  });

  it('keeps restore off while the Brains are full', async () => {
    api.queue('GET /api/brains/trash', jsonResponse(200, { brains: [TRASHED], days: 30 }));
    renderPage(BRAIN, [BRAIN, WORK], 2);
    expect(await screen.findByText(/Đã đủ 2 bộ não nên chưa khôi phục được/)).toBeInTheDocument();
    expect(within(row('Cũ')).getByRole('button', { name: 'Khôi phục' })).toBeDisabled();
  });
});
