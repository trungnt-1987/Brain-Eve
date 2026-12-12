// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { RemoteAccess } from './api';
import { RemoteAccessPage } from './RemoteAccessPage';

const OFF: RemoteAccess = {
  available: true,
  enabled: false,
  mode: 'quick',
  has_token: false,
  hostname: '',
  state: 'off',
  url: null,
  error: '',
  fixed_url: null,
};
const ON: RemoteAccess = {
  ...OFF,
  enabled: true,
  state: 'connected',
  url: 'https://blue-sky-words.trycloudflare.com',
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'POST /api/remote-access/enable': () => jsonResponse(200, ON),
    'POST /api/remote-access/disable': () => jsonResponse(200, OFF),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

function calls(key: string) {
  return api.fn.mock.calls.filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}` === key);
}

describe('RemoteAccessPage', () => {
  it('turns quick remote access on after the password and shows the address', async () => {
    api.queue('GET /api/remote-access', jsonResponse(200, OFF));
    const user = userEvent.setup();
    render(<RemoteAccessPage />);
    expect(await screen.findByText('Đang tắt')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Bật truy cập từ xa' }));
    const form = screen.getByRole('form', { name: 'Xác nhận' });
    await user.type(within(form).getByLabelText(/Mật khẩu hoặc mã PIN/), 'pw');
    await user.click(within(form).getByRole('button', { name: 'Bật truy cập từ xa' }));
    expect(await screen.findByText('Đã bật truy cập từ xa.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: ON.url ?? '' })).toHaveAttribute('href', ON.url);
    expect(screen.getByText('Đã kết nối')).toBeInTheDocument();
    const sent = JSON.parse(String(calls('POST /api/remote-access/enable')[0]?.[1]?.body));
    expect(sent).toEqual({ mode: 'quick', code: 'pw' });
  });

  it('needs a token for the own-domain mode and sends it once', async () => {
    api.queue('GET /api/remote-access', jsonResponse(200, OFF));
    const user = userEvent.setup();
    render(<RemoteAccessPage />);
    await user.click(await screen.findByLabelText(/^Tên miền riêng/));
    const button = screen.getByRole('button', { name: 'Bật truy cập từ xa' });
    expect(button).toBeDisabled();
    await user.type(screen.getByLabelText('Token tunnel'), 'cloudflared service install eyJabc');
    await user.click(button);
    const form = screen.getByRole('form', { name: 'Xác nhận' });
    await user.type(within(form).getByLabelText(/Mật khẩu hoặc mã PIN/), 'pw');
    await user.click(within(form).getByRole('button', { name: 'Bật truy cập từ xa' }));
    await waitFor(() => expect(calls('POST /api/remote-access/enable')).toHaveLength(1));
    const sent = JSON.parse(String(calls('POST /api/remote-access/enable')[0]?.[1]?.body));
    expect(sent).toEqual({ mode: 'token', token: 'cloudflared service install eyJabc', code: 'pw' });
    expect(screen.getByLabelText('Token tunnel')).toHaveValue('');
  });

  it('turns it off without a password', async () => {
    api.queue('GET /api/remote-access', jsonResponse(200, ON));
    const user = userEvent.setup();
    render(<RemoteAccessPage />);
    await user.click(await screen.findByRole('button', { name: 'Tắt truy cập từ xa' }));
    expect(await screen.findByText('Đã tắt truy cập từ xa.')).toBeInTheDocument();
    expect(calls('POST /api/remote-access/disable')).toHaveLength(1);
  });

  it('says when the install has no tunnel container', async () => {
    api.queue('GET /api/remote-access', jsonResponse(200, { ...OFF, available: false }));
    render(<RemoteAccessPage />);
    expect(await screen.findByText(/chưa có container truy cập từ xa/)).toBeInTheDocument();
  });
});
