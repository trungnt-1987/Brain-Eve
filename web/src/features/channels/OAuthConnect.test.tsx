// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import { Sheet } from '../../ui/Sheet';
import type { ChannelInfo, OAuthStatus } from './api';
import './i18n';
import { OAuthConnect } from './OAuthConnect';

const ZALO: ChannelInfo = {
  id: 'zalo_oa',
  label: 'Zalo OA',
  available: true,
  unavailable_reason: '',
  enabled: false,
  auto_webhook: false,
  polling: false,
  can_check: false,
  needs_risk_ack: false,
  secrets: ['channel.zalo_oa.access_token'],
  missing_secrets: ['channel.zalo_oa.access_token'],
  webhook_set: null,
  owner_bound: false,
  owner_label: null,
  pairing_active: false,
  webhook_path: '/api/channels/zalo_oa/webhook/x',
  webhook_url: 'https://eve.example.com/api/channels/zalo_oa/webhook/x',
  received_count: 0,
  rejected_count: 0,
  last_received_at: null,
};

const REDIRECT = 'https://eve.example.com/api/channels/oauth-callback/zalo_oa';
const NONE: OAuthStatus = { status: 'none', name: '', error: '', redirect_url: REDIRECT };

let api: ReturnType<typeof routedFetch>;
const opened = vi.fn();

beforeEach(async () => {
  api = routedFetch({
    'POST /api/channels/zalo_oa/oauth/start': () =>
      jsonResponse(200, { authorization_url: 'https://oauth.zaloapp.com/v4/oa/permission?state=x' }),
    'POST /api/channels/zalo_oa/oauth/finish': () => jsonResponse(200, { ...ZALO, enabled: true }),
  });
  vi.stubGlobal('fetch', api.fn);
  vi.stubGlobal('location', { ...window.location, search: '', pathname: '/channels' });
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  opened.mockReset();
  setCsrfToken(null);
});

function calls(key: string) {
  return api.fn.mock.calls.filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}` === key);
}

describe('OAuthConnect', () => {
  it('asks the password, then opens Zalo in its own window', async () => {
    vi.stubGlobal('open', opened.mockReturnValue(null));
    api.queue('GET /api/channels/zalo_oa/oauth', jsonResponse(200, NONE));
    const user = userEvent.setup();
    render(<OAuthConnect channel={ZALO} hasApp={false} onChanged={async () => undefined} />);
    expect(await screen.findByText(REDIRECT)).toBeInTheDocument();
    const button = screen.getByRole('button', { name: 'Kết nối với Zalo' });
    expect(button).toBeDisabled();
    await user.type(screen.getByLabelText('App ID'), '1234567890');
    await user.type(screen.getByLabelText('App secret key'), 's'.repeat(32));
    await user.click(button);
    const form = screen.getByRole('form', { name: 'Xác nhận' });
    await user.type(within(form).getByLabelText(/Mật khẩu hoặc mã PIN/), 'pw');
    await user.click(within(form).getByRole('button', { name: 'Kết nối với Zalo' }));
    await waitFor(() => expect(opened).toHaveBeenCalled());
    expect(String(opened.mock.calls[0]?.[0])).toBe('https://oauth.zaloapp.com/v4/oa/permission?state=x');
    const sent = JSON.parse(String(calls('POST /api/channels/zalo_oa/oauth/start')[0]?.[1]?.body));
    expect(sent).toEqual({ app_id: '1234567890', app_secret: 's'.repeat(32), code: 'pw' });
  });

  it('on a phone, asks before the typed codes are dropped', async () => {
    asPhone();
    api.queue('GET /api/channels/zalo_oa/oauth', jsonResponse(200, NONE));
    const ask = answerConfirm(false);
    const close = vi.fn();
    const user = userEvent.setup();
    render(
      <Sheet title="Zalo OA" onClose={close}>
        <OAuthConnect channel={ZALO} hasApp={false} onChanged={async () => undefined} />
      </Sheet>,
    );
    await user.type(await screen.findByLabelText('App ID'), '1234567890');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(1));
    expect(close).not.toHaveBeenCalled();
    await user.clear(screen.getByLabelText('App ID'));
    await user.keyboard('{Escape}');
    await waitFor(() => expect(close).toHaveBeenCalled());
    expect(ask).toHaveBeenCalledTimes(1);
  });

  it('on a phone, asks for a key typed after connecting', async () => {
    asPhone();
    api.queue('GET /api/channels/zalo_oa/oauth', jsonResponse(200, { ...NONE, status: 'ready', name: 'Cửa hàng' }));
    api.queue('GET /api/channels/zalo_oa/oauth', jsonResponse(200, NONE));
    const ask = answerConfirm(false);
    const close = vi.fn();
    const user = userEvent.setup();
    render(
      <Sheet title="Zalo OA" onClose={close}>
        <OAuthConnect channel={ZALO} hasApp onChanged={async () => undefined} />
      </Sheet>,
    );
    await user.click(await screen.findByRole('button', { name: 'Lưu kết nối' }));
    await user.type(await screen.findByLabelText(/OA secret key/), 'k');
    expect(screen.getByText(/OA Cửa hàng/)).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(ask).toHaveBeenCalledOnce());
    expect(close).not.toHaveBeenCalled();
  });

  it('saves the connection once Zalo has allowed the OA', async () => {
    const ready: OAuthStatus = { ...NONE, status: 'ready', name: 'Cửa hàng' };
    api.queue('GET /api/channels/zalo_oa/oauth', jsonResponse(200, ready));
    api.queue('GET /api/channels/zalo_oa/oauth', jsonResponse(200, NONE));
    const onChanged = vi.fn(async () => undefined);
    const user = userEvent.setup();
    render(<OAuthConnect channel={ZALO} hasApp onChanged={onChanged} />);
    await user.click(await screen.findByRole('button', { name: 'Lưu kết nối' }));
    expect(await screen.findByText(/Đã (kết nối|lưu token của) OA Cửa hàng/)).toBeInTheDocument();
    const sent = JSON.parse(String(calls('POST /api/channels/zalo_oa/oauth/finish')[0]?.[1]?.body));
    expect(sent).toEqual({});
    expect(onChanged).toHaveBeenCalled();
  });

  it('says a public HTTPS address is needed when there is none', async () => {
    api.queue('GET /api/channels/zalo_oa/oauth', jsonResponse(200, { ...NONE, redirect_url: null }));
    render(<OAuthConnect channel={ZALO} hasApp={false} onChanged={async () => undefined} />);
    expect(await screen.findByText(/Cần địa chỉ công khai HTTPS/)).toBeInTheDocument();
  });
});
