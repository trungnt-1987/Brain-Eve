// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { ChannelInfo, OAuthStatus } from './api';
import './i18n';
import { OAuthConnect } from './OAuthConnect';

const MESSENGER: ChannelInfo = {
  id: 'messenger',
  label: 'Messenger',
  available: true,
  unavailable_reason: '',
  enabled: false,
  auto_webhook: false,
  polling: false,
  can_check: false,
  needs_risk_ack: false,
  secrets: ['channel.messenger.page_token'],
  missing_secrets: ['channel.messenger.page_token'],
  webhook_set: null,
  owner_bound: false,
  owner_label: null,
  pairing_active: false,
  webhook_path: '/api/channels/messenger/webhook/x',
  webhook_url: 'https://eve.example.com/api/channels/messenger/webhook/x',
  received_count: 0,
  rejected_count: 0,
  last_received_at: null,
};

const REDIRECT = 'https://eve.example.com/api/channels/oauth-callback/messenger';
const NONE: OAuthStatus = { status: 'none', name: '', pages: [], error: '', redirect_url: REDIRECT };

let api: ReturnType<typeof routedFetch>;
const assign = vi.fn();

beforeEach(async () => {
  api = routedFetch({
    'POST /api/channels/messenger/oauth/start': () =>
      jsonResponse(200, { authorization_url: 'https://www.facebook.com/v21.0/dialog/oauth?state=x' }),
    'POST /api/channels/messenger/oauth/finish': () => jsonResponse(200, { ...MESSENGER, enabled: true }),
  });
  vi.stubGlobal('fetch', api.fn);
  vi.stubGlobal('location', { ...window.location, assign, search: '', pathname: '/channels' });
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  assign.mockReset();
  setCsrfToken(null);
});

function calls(key: string) {
  return api.fn.mock.calls.filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}` === key);
}

describe('OAuthConnect', () => {
  it('asks the password, then opens the Facebook page', async () => {
    api.queue('GET /api/channels/messenger/oauth', jsonResponse(200, NONE));
    const user = userEvent.setup();
    render(<OAuthConnect channel={MESSENGER} hasApp={false} onChanged={async () => undefined} />);
    expect(await screen.findByText(REDIRECT)).toBeInTheDocument();
    const button = screen.getByRole('button', { name: 'Đăng nhập Facebook' });
    expect(button).toBeDisabled();
    await user.type(screen.getByLabelText('App ID'), '1234567890');
    await user.type(screen.getByLabelText('App secret'), 's'.repeat(32));
    await user.click(button);
    const form = screen.getByRole('form', { name: 'Xác nhận' });
    await user.type(within(form).getByLabelText(/Mật khẩu hoặc mã PIN/), 'pw');
    await user.click(within(form).getByRole('button', { name: 'Đăng nhập Facebook' }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith('https://www.facebook.com/v21.0/dialog/oauth?state=x'));
    const sent = JSON.parse(String(calls('POST /api/channels/messenger/oauth/start')[0]?.[1]?.body));
    expect(sent).toEqual({ app_id: '1234567890', app_secret: 's'.repeat(32), code: 'pw' });
  });

  it('lists the Pages after the sign-in and connects the one picked', async () => {
    const ready: OAuthStatus = {
      ...NONE,
      status: 'ready',
      pages: [
        { id: '1', name: 'Trang một' },
        { id: '2', name: 'Trang hai' },
      ],
    };
    api.queue('GET /api/channels/messenger/oauth', jsonResponse(200, ready));
    api.queue('GET /api/channels/messenger/oauth', jsonResponse(200, NONE));
    const onChanged = vi.fn(async () => undefined);
    const user = userEvent.setup();
    render(<OAuthConnect channel={MESSENGER} hasApp onChanged={onChanged} />);
    await user.click(await screen.findByLabelText('Trang hai'));
    await user.click(screen.getByRole('button', { name: 'Kết nối Page' }));
    expect(await screen.findByText('Đã kết nối Page Trang hai và đăng ký webhook.')).toBeInTheDocument();
    const sent = JSON.parse(String(calls('POST /api/channels/messenger/oauth/finish')[0]?.[1]?.body));
    expect(sent).toEqual({ page_id: '2' });
    expect(onChanged).toHaveBeenCalled();
  });

  it('says a public HTTPS address is needed when there is none', async () => {
    api.queue('GET /api/channels/messenger/oauth', jsonResponse(200, { ...NONE, redirect_url: null }));
    render(<OAuthConnect channel={MESSENGER} hasApp={false} onChanged={async () => undefined} />);
    expect(await screen.findByText(/Cần địa chỉ công khai HTTPS/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Đăng nhập Facebook' })).toBeDisabled();
  });
});
