// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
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
    expect(await screen.findByText('Chưa kết nối')).toBeInTheDocument();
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

  it('on a phone, a token that was dropped is not there when the sheet opens again', async () => {
    asPhone();
    api.queue('GET /api/github', jsonResponse(200, OFF));
    const user = userEvent.setup();
    render(<GitHubCard />);
    const row = await screen.findByRole('button', { name: /^GitHub/ });
    await user.click(row);
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Kết nối' }));
    await user.type(screen.getByLabelText('Token GitHub'), TOKEN);
    answerConfirm(true);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await user.click(row);
    expect(screen.queryByLabelText('Token GitHub')).toBeNull();
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Kết nối' }));
    expect(screen.getByLabelText('Token GitHub')).toHaveValue('');
  });

  it('on a phone, asks before a token that waits for the password is dropped', async () => {
    asPhone();
    api.queue('GET /api/github', jsonResponse(200, OFF));
    const user = userEvent.setup();
    render(<GitHubCard />);
    await user.click(await screen.findByRole('button', { name: /^GitHub/ }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Kết nối' }));
    await user.type(screen.getByLabelText('Token GitHub'), TOKEN);
    await user.keyboard('{Enter}');
    await waitFor(() => expect(screen.queryByLabelText('Token GitHub')).toBeNull());
    const ask = answerConfirm(false, true);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(ask).toHaveBeenCalledOnce());
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('tells apart "cannot check" from "not connected" and from "rejected"', async () => {
    api.queue('GET /api/github', jsonResponse(200, { ...ON, state: 'unknown', login: null }));
    render(<GitHubCard />);
    expect(await screen.findByText(/chưa kiểm tra được lúc này/)).toBeInTheDocument();
    expect(screen.queryByText('Chưa kết nối')).toBeNull();
  });

  it('disconnects after the password', async () => {
    api.queue('GET /api/github', jsonResponse(200, ON));
    api.queue('POST /api/github/disconnect', jsonResponse(200, OFF));
    const user = userEvent.setup();
    render(<GitHubCard />);
    await user.click(await screen.findByRole('button', { name: 'Ngắt kết nối' }));
    await user.type(screen.getByLabelText(/Mật khẩu hoặc mã PIN/), 'mat-khau');
    await user.click(screen.getByRole('button', { name: 'Ngắt kết nối' }));
    expect(await screen.findByText('Chưa kết nối')).toBeInTheDocument();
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

describe('GitHub sign-in with a code', () => {
  const SIGNIN = { enabled: true, install_url: 'https://github.com/apps/eve-brain/installations/new' };
  const START = {
    status: 'pending',
    user_code: 'WDJB-MJHT',
    verification_uri: 'https://github.com/login/device',
    interval: 1,
    expires_in: 900,
    install_url: SIGNIN.install_url,
  };

  it('offers a quiet sign-in-again button once connected', async () => {
    api.queue('GET /api/github', jsonResponse(200, { ...ON, kind: 'app', signin: SIGNIN }));
    render(<GitHubCard />);
    const again = await screen.findByRole('button', { name: 'Đăng nhập lại bằng mã' });
    expect(again).toHaveClass('secondary');
    expect(again).not.toHaveClass('btn-primary');
    expect(screen.queryByRole('button', { name: 'Đăng nhập GitHub bằng mã' })).toBeNull();
  });

  it('has no button when the server has no client id', async () => {
    api.queue('GET /api/github', jsonResponse(200, { ...OFF, signin: { enabled: false, install_url: null } }));
    render(<GitHubCard />);
    expect(await screen.findByText('Chưa kết nối')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Đăng nhập GitHub bằng mã/ })).toBeNull();
    expect(screen.getByRole('button', { name: 'Kết nối' })).toBeInTheDocument(); // pasting a token stays
  });

  it('asks for the password, shows the code, waits for GitHub and offers the repository page', async () => {
    api.queue('GET /api/github', jsonResponse(200, { ...OFF, signin: SIGNIN }));
    api.queue('POST /api/github/oauth/start', jsonResponse(200, START));
    api.queue('POST /api/github/oauth/poll', jsonResponse(200, { status: 'pending' }));
    api.queue(
      'POST /api/github/oauth/poll',
      jsonResponse(200, { ...ON, kind: 'app', backup_uses_it: false, status: 'connected' }),
    );
    api.queue('GET /api/github', jsonResponse(200, { ...ON, kind: 'app', signin: SIGNIN }));
    const user = userEvent.setup();
    render(<GitHubCard />);
    await user.click(await screen.findByRole('button', { name: 'Đăng nhập GitHub bằng mã' }));
    await user.type(screen.getByLabelText(/Mật khẩu hoặc mã PIN/), 'mat-khau');
    await user.click(screen.getByRole('button', { name: 'Lấy mã' }));
    expect(await screen.findByText('WDJB-MJHT')).toBeInTheDocument();
    expect(bodyOf('POST /api/github/oauth/start')).toEqual({ code: 'mat-khau' });
    expect(screen.getByRole('link', { name: 'https://github.com/login/device' })).toHaveAttribute(
      'href',
      'https://github.com/login/device',
    );
    expect(await screen.findByText('Đã kết nối với tài khoản trung.', {}, { timeout: 6000 })).toBeInTheDocument();
    expect(screen.queryByText('WDJB-MJHT')).toBeNull();
    expect(screen.getByRole('link', { name: 'Chọn repository cho Eve Brain' })).toHaveAttribute(
      'href',
      SIGNIN.install_url,
    );
  }, 15000);

  async function askForCode(user: ReturnType<typeof userEvent.setup>) {
    await user.click(await screen.findByRole('button', { name: 'Đăng nhập GitHub bằng mã' }));
    await user.type(screen.getByLabelText(/Mật khẩu hoặc mã PIN/), 'mat-khau');
    await user.click(screen.getByRole('button', { name: 'Lấy mã' }));
    await screen.findByText('WDJB-MJHT');
  }

  it('on a phone, the row says that a sign-in waits while its sheet is closed', async () => {
    asPhone();
    api.queue('GET /api/github', jsonResponse(200, { ...OFF, signin: SIGNIN }));
    api.queue('POST /api/github/oauth/start', jsonResponse(200, START));
    api.queue('POST /api/github/oauth/poll', jsonResponse(200, { status: 'pending' }));
    const user = userEvent.setup();
    render(<GitHubCard />);
    const row = await screen.findByRole('button', { name: /^GitHub/ });
    expect(row).toHaveTextContent('Chưa kết nối');
    await user.click(row);
    await askForCode(user);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByRole('button', { name: /^GitHub/ })).toHaveTextContent('Đang chờ cho phép trên GitHub');
  });

  it('can be cancelled, which tells the server', async () => {
    api.queue('GET /api/github', jsonResponse(200, { ...OFF, signin: SIGNIN }));
    api.queue('POST /api/github/oauth/start', jsonResponse(200, START));
    api.queue('POST /api/github/oauth/cancel', new Response(null, { status: 204 }));
    const user = userEvent.setup();
    render(<GitHubCard />);
    await askForCode(user);
    await user.click(screen.getByRole('button', { name: 'Huỷ' }));
    await waitFor(() => expect(screen.queryByText('WDJB-MJHT')).toBeNull());
    expect(api.fn.mock.calls.some(([u]) => String(u).endsWith('/api/github/oauth/cancel'))).toBe(true);
  });

  it('says why when GitHub refuses', async () => {
    api.queue('GET /api/github', jsonResponse(200, { ...OFF, signin: SIGNIN }));
    api.queue('POST /api/github/oauth/start', jsonResponse(200, START));
    api.queue('POST /api/github/oauth/poll', jsonResponse(200, { status: 'error', reason: 'denied' }));
    const user = userEvent.setup();
    render(<GitHubCard />);
    await askForCode(user);
    expect(await screen.findByText(/Bạn đã từ chối trên GitHub/, {}, { timeout: 6000 })).toBeInTheDocument();
    expect(screen.queryByText('WDJB-MJHT')).toBeNull();
  }, 15000);

  it('stops asking after several failed polls and says GitHub cannot be reached', async () => {
    api.queue('GET /api/github', jsonResponse(200, { ...OFF, signin: SIGNIN }));
    api.queue('POST /api/github/oauth/start', jsonResponse(200, START));
    for (let i = 0; i < 5; i += 1) api.queue('POST /api/github/oauth/poll', jsonResponse(500, { detail: 'x' }));
    const user = userEvent.setup();
    render(<GitHubCard />);
    await askForCode(user);
    expect(await screen.findByText(/Không liên lạc được với GitHub/, {}, { timeout: 9000 })).toBeInTheDocument();
    expect(screen.queryByText('WDJB-MJHT')).toBeNull();
  }, 20000);
});
