// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../api';
import i18n from '../i18n';
import { jsonResponse, routedFetch } from '../test-utils';
import { ChangesDialog, WorkFolderDialog } from './WorkDialogs';

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  api = routedFetch({});
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

const TOP = { enabled: true, roots: ['work'], root: 0, path: '', folders: ['du-an', 'khac'], writable: true };

describe('WorkFolderDialog', () => {
  it('walks into folders and hands back the root and the relative path', async () => {
    api.queue('GET /api/chat/work-folders', jsonResponse(200, TOP));
    api.queue('GET /api/chat/work-folders', jsonResponse(200, { ...TOP, path: 'du-an', folders: ['ghi-chu'] }));
    const onPick = vi.fn();
    const user = userEvent.setup();
    render(<WorkFolderDialog current={null} onClose={() => undefined} onPick={onPick} onUnpin={() => undefined} />);
    const dialog = within(await screen.findByRole('dialog', { name: 'Ghim thư mục làm việc' }));
    // Nothing is chosen at the top: the root itself cannot be pinned.
    expect(await dialog.findByRole('button', { name: 'Mở một thư mục rồi bấm để dùng' })).toBeDisabled();
    await user.click(dialog.getByRole('button', { name: /du-an/ }));
    await user.click(await dialog.findByRole('button', { name: 'Dùng thư mục «du-an»' }));
    expect(onPick).toHaveBeenCalledWith(0, 'du-an');
    expect(String(api.fn.mock.calls[1]?.[0])).toContain('path=du-an');
  });

  it('says so when the server has no working folders, without a way to nag', async () => {
    api.queue('GET /api/chat/work-folders', jsonResponse(200, { enabled: false, roots: [], root: 0, path: '', folders: [], writable: false }));
    render(<WorkFolderDialog current={null} onClose={() => undefined} onPick={() => undefined} onUnpin={() => undefined} />);
    expect(await screen.findByText(/chưa có thư mục làm việc/)).toBeInTheDocument();
  });

  it('makes a new folder and goes into it', async () => {
    api.queue('GET /api/chat/work-folders', jsonResponse(200, TOP));
    api.queue('POST /api/chat/work-folders', jsonResponse(201, { path: 'Dự án mới' }));
    api.queue('GET /api/chat/work-folders', jsonResponse(200, { ...TOP, path: 'Dự án mới', folders: [] }));
    const user = userEvent.setup();
    render(<WorkFolderDialog current={null} onClose={() => undefined} onPick={() => undefined} onUnpin={() => undefined} />);
    const dialog = within(await screen.findByRole('dialog', { name: 'Ghim thư mục làm việc' }));
    await user.type(await dialog.findByRole('textbox', { name: 'Tên thư mục mới' }), 'Dự án mới');
    await user.click(dialog.getByRole('button', { name: 'Tạo thư mục' }));
    expect(await dialog.findByRole('button', { name: 'Dùng thư mục «Dự án mới»' })).toBeEnabled();
    const post = api.fn.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ root: 0, path: '', name: 'Dự án mới' });
  });

  it('warns when Eve cannot write into the folder', async () => {
    api.queue('GET /api/chat/work-folders', jsonResponse(200, { ...TOP, writable: false }));
    render(<WorkFolderDialog current={null} onClose={() => undefined} onPick={() => undefined} onUnpin={() => undefined} />);
    expect(await screen.findByText(/chưa ghi được vào thư mục làm việc/)).toBeInTheDocument();
    expect(screen.queryByRole('textbox', { name: 'Tên thư mục mới' })).toBeNull();
  });

  it('shows the current folder and lets it go', async () => {
    api.queue('GET /api/chat/work-folders', jsonResponse(200, TOP));
    const onUnpin = vi.fn();
    const user = userEvent.setup();
    render(
      <WorkFolderDialog current={{ name: 'du-an', exists: true }} onClose={() => undefined} onPick={() => undefined} onUnpin={onUnpin} />,
    );
    expect(await screen.findByText('Đang dùng: du-an')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Bỏ ghim thư mục' }));
    expect(onUnpin).toHaveBeenCalled();
  });
});

describe('ChangesDialog', () => {
  const rows = [
    { id: 2, path: 'readme.md', kind: 'modify', at: '2026-12-11T08:00:00Z', undone: false },
    { id: 1, path: 'moi.md', kind: 'create', at: '2026-12-11T07:00:00Z', undone: true },
  ];

  it('lists the files and undoes one', async () => {
    api.queue('GET /api/chat/conversations/c1/changes', jsonResponse(200, { changes: rows }));
    api.queue('POST /api/chat/conversations/c1/changes/2/undo', new Response(null, { status: 204 }));
    api.queue(
      'GET /api/chat/conversations/c1/changes',
      jsonResponse(200, { changes: [{ ...rows[0], undone: true }, rows[1]] }),
    );
    const user = userEvent.setup();
    render(<ChangesDialog chatId="c1" onClose={() => undefined} />);
    expect(await screen.findByText('readme.md')).toBeInTheDocument();
    expect(screen.getByText('Đã hoàn tác')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    expect(await screen.findByText('Đã trả lại «readme.md».')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Hoàn tác' })).toBeNull());
  });

  it('tells the owner when the file changed afterwards and was left alone', async () => {
    api.queue('GET /api/chat/conversations/c1/changes', jsonResponse(200, { changes: [rows[0]] }));
    api.queue(
      'POST /api/chat/conversations/c1/changes/2/undo',
      jsonResponse(409, { error: { code: 'conflict', message: 'the file changed after this' } }),
    );
    api.queue('GET /api/chat/conversations/c1/changes', jsonResponse(200, { changes: [rows[0]] }));
    const user = userEvent.setup();
    render(<ChangesDialog chatId="c1" onClose={() => undefined} />);
    await user.click(await screen.findByRole('button', { name: 'Hoàn tác' }));
    expect(await screen.findByText(/đã được sửa sau đó nên được giữ nguyên/)).toBeInTheDocument();
  });

  it('shows an empty state', async () => {
    api.queue('GET /api/chat/conversations/c1/changes', jsonResponse(200, { changes: [] }));
    render(<ChangesDialog chatId="c1" onClose={() => undefined} />);
    expect(await screen.findByText('Eve chưa sửa tệp nào trong cuộc trò chuyện này.')).toBeInTheDocument();
  });
});
