// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { GitHubStatus } from './api';
import { GitHubCard } from './GitHubCard';
import { RepoDialog } from './RepoDialog';

const OFF: GitHubStatus = { connected: false, state: 'none', login: null, kind: null, backup_uses_it: false };
const ON: GitHubStatus = { connected: true, state: 'ok', login: 'trung', kind: 'fine-grained', backup_uses_it: true };
const TOKEN = 'github_pat_' + 'a'.repeat(30);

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

const bodyOf = (key: string) => {
  const [url, init] = api.fn.mock.calls.find(([u, i]) => `${i?.method ?? 'GET'} ${String(u).split('?')[0]}` === key) ?? [];
  return url ? (JSON.parse(String(init?.body)) as Record<string, unknown>) : null;
};

describe('GitHub card', () => {
  it('asks for the password before saving, and never shows the token again', async () => {
    api.queue('GET /api/github', jsonResponse(200, OFF));
    api.queue('PUT /api/github/token', jsonResponse(200, ON));
    const user = userEvent.setup();
    render(<GitHubCard />);
    expect(await screen.findByText('Chưa kết nối.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Kết nối' }));
    await user.type(screen.getByLabelText('Token GitHub'), TOKEN);
    await user.click(screen.getByRole('button', { name: 'Tiếp tục' }));
    expect(screen.queryByLabelText('Token GitHub')).toBeNull();
    await user.type(screen.getByLabelText(/Mật khẩu hoặc mã PIN/), 'mat-khau');
    await user.click(screen.getByRole('button', { name: 'Kết nối' }));
    expect(await screen.findByText('Đã kết nối với tài khoản trung.')).toBeInTheDocument();
    expect(bodyOf('PUT /api/github/token')).toEqual({ token: TOKEN, code: 'mat-khau' });
    expect(document.body.textContent).not.toContain(TOKEN);
    expect(screen.getByText('Sao lưu lên GitHub đang dùng chung token này.')).toBeInTheDocument();
  });

  it('tells apart "cannot check" from "not connected" and from "rejected"', async () => {
    api.queue('GET /api/github', jsonResponse(200, { ...ON, state: 'unknown', login: null }));
    render(<GitHubCard />);
    expect(await screen.findByText(/chưa kiểm tra được lúc này/)).toBeInTheDocument();
    expect(screen.queryByText('Chưa kết nối.')).toBeNull();
  });

  it('disconnects after the password', async () => {
    api.queue('GET /api/github', jsonResponse(200, ON));
    api.queue('POST /api/github/disconnect', jsonResponse(200, OFF));
    const user = userEvent.setup();
    render(<GitHubCard />);
    await user.click(await screen.findByRole('button', { name: 'Ngắt kết nối' }));
    await user.type(screen.getByLabelText(/Mật khẩu hoặc mã PIN/), 'mat-khau');
    await user.click(screen.getByRole('button', { name: 'Ngắt kết nối' }));
    expect(await screen.findByText('Chưa kết nối.')).toBeInTheDocument();
    expect(bodyOf('POST /api/github/disconnect')).toEqual({ code: 'mat-khau' });
  });

  it('shows an error when GitHub rejects the new token', async () => {
    api.queue('GET /api/github', jsonResponse(200, OFF));
    api.queue('PUT /api/github/token', jsonResponse(400, { error: { code: 'github_token', message: 'x' } }));
    const user = userEvent.setup();
    render(<GitHubCard />);
    await user.click(await screen.findByRole('button', { name: 'Kết nối' }));
    await user.type(screen.getByLabelText('Token GitHub'), TOKEN);
    await user.click(screen.getByRole('button', { name: 'Tiếp tục' }));
    await user.type(screen.getByLabelText(/Mật khẩu hoặc mã PIN/), 'mat-khau');
    await user.click(screen.getByRole('button', { name: 'Kết nối' }));
    expect(await screen.findByText('GitHub không chấp nhận token này.')).toBeInTheDocument();
  });
});

describe('repository dialog', () => {
  const REPOS = [
    { full_name: 'trung/demo', private: true, default_branch: 'main', pushed_at: '', size_kb: 1, archived: false },
    { full_name: 'trung/khac', private: false, default_branch: 'dev', pushed_at: '', size_kb: 1, archived: false },
  ];

  it('points to Kết nối when GitHub is not connected', async () => {
    api.queue('GET /api/github', jsonResponse(200, OFF));
    render(
      <MemoryRouter>
        <RepoDialog busy={false} failed={false} onClose={() => undefined} onPick={() => undefined} />
      </MemoryRouter>,
    );
    const dialog = within(await screen.findByRole('dialog', { name: 'Repository GitHub' }));
    expect(await dialog.findByText(/Chưa kết nối GitHub/)).toBeInTheDocument();
    expect(dialog.queryByRole('searchbox')).toBeNull();
  });

  it('lists repositories and hands the chosen one and the branch back', async () => {
    api.queue('GET /api/github', jsonResponse(200, ON));
    api.queue('GET /api/github/repos', jsonResponse(200, { repos: REPOS }));
    const onPick = vi.fn();
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <RepoDialog busy={false} failed={false} onClose={() => undefined} onPick={onPick} />
      </MemoryRouter>,
    );
    const dialog = within(await screen.findByRole('dialog', { name: 'Repository GitHub' }));
    await user.type(await dialog.findByLabelText('Nhánh, thẻ hoặc mã commit'), 'dev');
    await user.click(await dialog.findByRole('button', { name: /trung\/demo/ }));
    await waitFor(() => expect(onPick).toHaveBeenCalledTimes(1));
    expect(onPick.mock.calls[0]).toEqual([REPOS[0], 'dev']);
    expect(dialog.getByText(/gửi tới Model bạn đang dùng/)).toBeInTheDocument();
  });

  it('says so when the copy cannot be read', async () => {
    api.queue('GET /api/github', jsonResponse(200, ON));
    api.queue('GET /api/github/repos', jsonResponse(200, { repos: [] }));
    render(
      <MemoryRouter>
        <RepoDialog busy={false} failed onClose={() => undefined} onPick={() => undefined} />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Không đọc được repository này/)).toBeInTheDocument();
  });
});
