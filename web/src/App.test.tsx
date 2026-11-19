// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import './i18n';
import i18n from './i18n';
import { App } from './App';

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

const fetchMock = vi.fn<typeof fetch>();

beforeEach(async () => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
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
      .mockResolvedValueOnce(jsonResponse(200, { username: 'trung', role: 'owner', csrf_token: 'tok' }))
      .mockResolvedValueOnce(jsonResponse(204, null));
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

    await user.click(screen.getByRole('button', { name: 'Đăng xuất' }));
    const logoutHeaders = fetchMock.mock.calls[2]?.[1]?.headers as Record<string, string>;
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
    await user.selectOptions(screen.getByLabelText('Ngôn ngữ'), 'en');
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
