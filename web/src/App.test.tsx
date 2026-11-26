// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import './i18n';
import i18n from './i18n';
import { App } from './App';
import { CHAT_DEFAULTS, FakeWebSocket, jsonResponse, SESSION } from './test-utils';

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
  window.history.replaceState(null, '', '/');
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
      .mockResolvedValueOnce(jsonResponse(200, SESSION));
    render(<App />);
    const user = await fillLogin();
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    expect(await screen.findByText(/^Chào buổi (sáng|chiều|tối), anh Trung$/)).toBeInTheDocument();

    const loginCall = fetchMock.mock.calls[1];
    expect(loginCall?.[0]).toBe('/api/auth/login');
    expect(JSON.parse(String(loginCall?.[1]?.body))).toEqual({
      username: 'trung',
      password: 'correct horse battery',
      totp: '123456',
    });

    await user.click(screen.getByRole('link', { name: 'Tài khoản' }));
    await user.click(screen.getByRole('button', { name: 'Đăng xuất' }));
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
      jsonResponse(200, SESSION),
    );
    render(<App />);
    expect(await screen.findByText(/^Chào buổi (sáng|chiều|tối), anh Trung$/)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByRole('combobox', { name: 'Ngôn ngữ' }), 'en');
    await waitFor(() => expect(screen.getByText(/^Good (morning|afternoon|evening), Trung$/)).toBeInTheDocument());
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

describe('App lock', () => {
  it('shows the lock screen when an API call finds the session locked, then opens with the PIN', async () => {
    const calls: string[] = [];
    fetchMock.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${String(input)}`;
      calls.push(key);
      if (key === 'GET /api/auth/session') return Promise.resolve(jsonResponse(200, { ...SESSION, pin_set: true, pin_unlock: true }));
      if (key === 'POST /api/auth/unlock') {
        const body = JSON.parse(String(init?.body)) as { pin: string };
        return Promise.resolve(
          body.pin === '482916'
            ? jsonResponse(200, { ...SESSION, pin_set: true, pin_unlock: true })
            : jsonResponse(401, { error: { code: 'wrong_pin', message: 'x', details: { remaining: 4 } } }),
        );
      }
      if (key.startsWith('GET /api/inbox/unread-count'))
        return Promise.resolve(jsonResponse(423, { error: { code: 'session_locked', message: 'x' } }));
      const handler = CHAT_DEFAULTS[key];
      return Promise.resolve(handler ? handler(init) : jsonResponse(404, {}));
    });
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Eve đang khoá' })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Điều hướng chính' })).toBeNull();

    const user = userEvent.setup();
    await user.type(screen.getByLabelText('PIN 6 số'), '111111');
    expect(await screen.findByRole('alert')).toHaveTextContent('Sai PIN. Còn 4 lần thử.');
    for (const digit of '482916') await user.click(screen.getByRole('button', { name: digit }));
    // Unlocked: the app is back (its bell poll is locked in this test, so it locks again).
    await waitFor(() => expect(calls.filter((c) => c === 'POST /api/auth/unlock')).toHaveLength(2));
  });

  it('locks from the top bar and tells the server', async () => {
    fetchMock.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${String(input)}`;
      if (key === 'GET /api/auth/session') return Promise.resolve(jsonResponse(200, SESSION));
      if (key === 'POST /api/auth/lock') return Promise.resolve(jsonResponse(204, null));
      const handler = CHAT_DEFAULTS[key];
      return Promise.resolve(handler ? handler(init) : jsonResponse(404, {}));
    });
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Khoá' }));
    expect(await screen.findByRole('heading', { name: 'Eve đang khoá' })).toBeInTheDocument();
    // No PIN yet: password and code, and a hint to set a PIN.
    expect(screen.getByLabelText('Mật khẩu')).toBeInTheDocument();
    expect(screen.getByText(/Chưa đặt PIN/)).toBeInTheDocument();
    const lockCall = fetchMock.mock.calls.find(([url]) => url === '/api/auth/lock');
    expect((lockCall?.[1]?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
  });

  it('goes back to sign-in with a notice when wrong PINs end the session', async () => {
    fetchMock.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${String(input)}`;
      if (key === 'GET /api/auth/session')
        return Promise.resolve(jsonResponse(200, { ...SESSION, locked: true, pin_set: true, pin_unlock: true }));
      if (key === 'POST /api/auth/unlock')
        return Promise.resolve(jsonResponse(401, { error: { code: 'unauthenticated', message: 'x' } }));
      return Promise.resolve(jsonResponse(404, {}));
    });
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('PIN 6 số'), '999999');
    expect(await screen.findByRole('heading', { name: 'Đăng nhập' })).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Nhập sai PIN quá nhiều lần');
  });

  it('switches to password and code when the PIN was switched off', async () => {
    fetchMock.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${String(input)}`;
      if (key === 'GET /api/auth/session')
        return Promise.resolve(jsonResponse(200, { ...SESSION, locked: true, pin_set: true, pin_unlock: true }));
      if (key === 'POST /api/auth/unlock')
        return Promise.resolve(jsonResponse(409, { error: { code: 'pin_unavailable', message: 'x' } }));
      return Promise.resolve(jsonResponse(404, {}));
    });
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('PIN 6 số'), '482916');
    expect(await screen.findByRole('alert')).toHaveTextContent('PIN đã tắt');
    expect(screen.getByLabelText('Mật khẩu')).toBeInTheDocument();
  });
});
