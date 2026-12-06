// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { GitHubSyncStatus } from './api';
import { GitHubSync } from './GitHubSync';
import './i18n';

const EMPTY: GitHubSyncStatus = {
  repo_url: '',
  branch: 'main',
  enabled: false,
  interval_hours: 6,
  sync_images: false,
  token_set: false,
  has_git: true,
  running: false,
  last: null,
  next_run: null,
  brains: [
    { id: 'aaaa1111', label: 'Bộ não chính', folder: null, synced: true },
    { id: 'bbbb2222', label: 'Thư mục mở', folder: null, synced: false },
  ],
};

const READY: GitHubSyncStatus = {
  ...EMPTY,
  repo_url: 'https://github.com/me/eve-brain',
  token_set: true,
  brains: [{ id: 'aaaa1111', label: 'Bộ não chính', folder: 'main', synced: true }],
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({ 'GET /api/backup/github': () => jsonResponse(200, EMPTY) });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

function bodies(key: string): Record<string, unknown>[] {
  return api.fn.mock.calls
    .filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}` === key)
    .map(([, init]) => JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>);
}

describe('GitHubSync', () => {
  it('saves the repository and token, then never shows the token again', async () => {
    api.queue('PUT /api/backup/github', jsonResponse(200, READY));
    render(<GitHubSync />);
    const user = userEvent.setup();
    expect(await screen.findByText('Đồng bộ với GitHub (2 chiều)')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Đồng bộ ngay' })).toBeDisabled();
    expect(screen.getByRole('switch', { name: 'Tự động: tắt' })).toBeDisabled();
    await user.type(screen.getByLabelText('Địa chỉ repository (https)'), 'https://github.com/me/eve-brain');
    await user.type(screen.getByLabelText('Token GitHub (fine-grained, quyền Contents)'), 'github_pat_x');
    await user.click(screen.getByRole('button', { name: 'Lưu cấu hình' }));
    // A new repository and token: the TOTP code is asked first.
    expect(bodies('PUT /api/backup/github')).toHaveLength(0);
    expect(screen.getByText('Đổi repository, nhánh hoặc token')).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Mã xác thực/), '123456');
    await user.click(screen.getAllByRole('button', { name: 'Lưu cấu hình' }).at(-1) as HTMLElement);
    expect(await screen.findByText('Đã lưu cấu hình.')).toBeInTheDocument();
    expect(bodies('PUT /api/backup/github')[0]).toEqual({
      repo_url: 'https://github.com/me/eve-brain',
      branch: 'main',
      interval_hours: 6,
      token: 'github_pat_x',
      totp: '123456',
    });
    const token = screen.getByLabelText('Token GitHub (fine-grained, quyền Contents)');
    expect(token).toHaveValue('');
    expect(token).toHaveAttribute('placeholder', 'Đã lưu token. Dán token mới để thay.');
    expect(screen.getByRole('button', { name: 'Đồng bộ ngay' })).toBeEnabled();
    expect(screen.getByText('main/')).toBeInTheDocument();
  });

  it('runs a round and shows what it did, conflicts and skipped media included', async () => {
    api = routedFetch({ 'GET /api/backup/github': () => jsonResponse(200, READY) });
    vi.stubGlobal('fetch', api.fn);
    api.queue(
      'POST /api/backup/github/run',
      jsonResponse(200, {
        ...READY,
        last: {
          at: 1_765_000_000,
          summary: 'Đồng bộ 2 chiều xong: nhận 2 tệp, 1 xung đột (giữ cả 2 bản).',
          ok: true,
          pushed: true,
          applied: 2,
          deleted: 0,
          conflicts: [{ path: 'main/notes/a.md', winner: 'remote', saved: 'main/notes/a.conflict-local-1.md' }],
          restored: [],
          created: [],
          trashed: [],
          media_skipped: 3,
          media_bytes: 3_500_000,
          warnings: [],
          error: '',
        },
      }),
    );
    render(<GitHubSync />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Đồng bộ ngay' }));
    expect(
      await screen.findByText('Đồng bộ 2 chiều xong: nhận 2 tệp, 1 xung đột (giữ cả 2 bản).', { selector: 'p' }),
    ).toBeInTheDocument();
    expect(screen.getByText('1 xung đột, đã giữ cả hai bản')).toBeInTheDocument();
    expect(screen.getByText(/Bỏ qua 3 tệp không phải chữ \(3\.3 MB\)/)).toBeInTheDocument();
  });

  it('changes only the schedule without a code', async () => {
    api = routedFetch({ 'GET /api/backup/github': () => jsonResponse(200, READY) });
    vi.stubGlobal('fetch', api.fn);
    api.queue('PUT /api/backup/github', jsonResponse(200, { ...READY, interval_hours: 12 }));
    render(<GitHubSync />);
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText('Tự đồng bộ mỗi'), '12');
    await user.click(screen.getByRole('button', { name: 'Lưu cấu hình' }));
    expect(await screen.findByText('Đã lưu cấu hình.')).toBeInTheDocument();
    expect(bodies('PUT /api/backup/github')[0]).toEqual({
      repo_url: 'https://github.com/me/eve-brain',
      branch: 'main',
      interval_hours: 12,
    });
  });

  it('asks for the code before disconnecting and keeps the repository on GitHub', async () => {
    api = routedFetch({ 'GET /api/backup/github': () => jsonResponse(200, READY) });
    vi.stubGlobal('fetch', api.fn);
    api.queue('POST /api/backup/github/disconnect', jsonResponse(200, EMPTY));
    render(<GitHubSync />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Ngắt kết nối' }));
    expect(screen.getByText(/Repository trên GitHub giữ nguyên\./)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Mã xác thực/), '654321');
    await user.click(screen.getAllByRole('button', { name: 'Ngắt kết nối' }).at(-1) as HTMLElement);
    await waitFor(() => expect(screen.getByLabelText('Địa chỉ repository (https)')).toHaveValue(''));
    expect(bodies('POST /api/backup/github/disconnect')[0]).toEqual({ totp: '654321' });
    expect(screen.getByText('Đã ngắt kết nối. Repository trên GitHub giữ nguyên.')).toBeInTheDocument();
  });

  it('shows a busy round as a message', async () => {
    api = routedFetch({ 'GET /api/backup/github': () => jsonResponse(200, READY) });
    vi.stubGlobal('fetch', api.fn);
    api.queue(
      'POST /api/backup/github/run',
      jsonResponse(409, { error: { code: 'github_sync_busy', message: 'busy' } }),
    );
    render(<GitHubSync />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Đồng bộ ngay' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Đang có một lượt đồng bộ khác chạy');
  });
});
