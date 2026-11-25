// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import './i18n';
import i18n from './i18n';
import { App } from './App';
import { CHAT_DEFAULTS, FakeWebSocket, jsonResponse } from './test-utils';

const fetchMock = vi.fn<typeof fetch>();

// After sign-in the chat page also loads engines and conversations; answer those by URL.
function withChat(): void {
  fetchMock.mockImplementation((input, init) => {
    const key = `${init?.method ?? 'GET'} ${String(input)}`;
    if (key === 'POST /api/auth/logout') return Promise.resolve(jsonResponse(204, null));
    const handler = CHAT_DEFAULTS[key];
    return Promise.resolve(handler ? handler(init) : jsonResponse(404, {}));
  });
}

beforeEach(async () => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  vi.stubGlobal('WebSocket', FakeWebSocket);
  withChat();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function fillLogin(code = '123456') {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText('Tên đăng nhập'), 'trung');
  await user.type(screen.getByLabelText('Mật khẩu'), 'correct horse battery');
  await user.type(screen.getByLabelText('Mã xác thực 2 lớp (6 số)'), code);
  return user;
}

describe('App', () => {
  it('signs in, sends CSRF token on logout and returns to login', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, { error: { code: 'unauthenticated', message: 'x' } }))
      .mockResolvedValueOnce(jsonResponse(200, { username: 'trung', role: 'owner', csrf_token: 'tok' }));
    render(<App />);
    const user = await fillLogin();
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    expect(await screen.findByText('Xin chào, trung')).toBeInTheDocument();

    const loginCall = fetchMock.mock.calls[1];
    expect(loginCall?.[0]).toBe('/api/auth/login');
    expect(JSON.parse(String(loginCall?.[1]?.body))).toEqual({
      username: 'trung',
      password: 'correct horse battery',
      totp: '123456',
    });

    await user.click(screen.getByRole('button', { name: 'Tài khoản trung, mở menu' }));
    await user.click(screen.getByRole('menuitem', { name: 'Đăng xuất' }));
    const logoutCall = fetchMock.mock.calls.find(([url]) => url === '/api/auth/logout');
    const logoutHeaders = logoutCall?.[1]?.headers as Record<string, string>;
    expect(logoutHeaders['X-CSRF-Token']).toBe('tok');
    expect(await screen.findByRole('heading', { name: 'Đăng nhập' })).toBeInTheDocument();
  });

  it('shows the lockout message with minutes', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, { error: { code: 'unauthenticated', message: 'x' } }))
      .mockResolvedValueOnce(
        jsonResponse(403, { error: { code: 'account_locked', message: 'x' } }, { 'Retry-After': '600' }),
      );
    render(<App />);
    const user = await fillLogin();
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('10 phút');
    expect(screen.getByLabelText('Mật khẩu')).toHaveValue('');
  });

  it('keeps the submit button disabled until the code has 6 digits', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(401, {}));
    render(<App />);
    await fillLogin('12ab3');
    expect(screen.getByLabelText('Mã xác thực 2 lớp (6 số)')).toHaveValue('123');
    expect(screen.getByRole('button', { name: 'Đăng nhập' })).toBeDisabled();
  });

  it('restores an existing session and switches language', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(200, { username: 'trung', role: 'owner', csrf_token: 'tok' }),
    );
    render(<App />);
    expect(await screen.findByText('Xin chào, trung')).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Tài khoản trung, mở menu' }));
    await user.click(screen.getByRole('menuitemradio', { name: 'English' }));
    await waitFor(() => expect(screen.getByText('Hello, trung')).toBeInTheDocument());
    expect(document.documentElement.lang).toBe('en');
    expect(window.localStorage.getItem('eve.lang')).toBe('en');
  });

  it('falls back to a generic error for unknown failures', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, {}))
      .mockResolvedValueOnce(new Response('oops', { status: 502 }));
    render(<App />);
    const user = await fillLogin();
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Không đăng nhập được');
  });
});
