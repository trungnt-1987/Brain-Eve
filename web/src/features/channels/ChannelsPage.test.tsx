// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { SecretInfo } from '../credentials/api';
import type { ChannelInfo } from './api';
import { ChannelsPage } from './ChannelsPage';

const BASE: ChannelInfo = {
  id: 'telegram',
  label: 'Telegram',
  available: true,
  unavailable_reason: '',
  enabled: false,
  auto_webhook: true,
  can_check: true,
  needs_risk_ack: false,
  secrets: ['channel.telegram.bot_token'],
  missing_secrets: [],
  webhook_set: false,
  owner_bound: false,
  owner_label: null,
  pairing_active: false,
  webhook_path: '/webhooks/ch/telegram/abc',
  webhook_url: 'https://eve.example.vn/webhooks/ch/telegram/abc',
  received_count: 3,
  rejected_count: 1,
  last_received_at: null,
};

const ZALO: ChannelInfo = {
  ...BASE,
  id: 'zalo_personal',
  label: 'Zalo cá nhân',
  auto_webhook: false,
  can_check: false,
  needs_risk_ack: true,
  secrets: ['channel.zalo_personal.sidecar_secret'],
  webhook_set: null,
  webhook_path: '/webhooks/ch/zalo_personal/xyz',
  webhook_url: null,
};

const MESSENGER: ChannelInfo = {
  ...BASE,
  id: 'messenger',
  label: 'Messenger',
  auto_webhook: false,
  can_check: false,
  secrets: ['channel.messenger.verify_token'],
  missing_secrets: ['channel.messenger.verify_token'],
  webhook_set: null,
};

const TOKEN: SecretInfo = {
  name: 'channel.telegram.bot_token',
  label: 'Bot token',
  group: 'channel_telegram',
  set: true,
  hint: 'abcd',
  updated_at: '2026-11-26T06:00:00Z',
};

const SIDECAR: SecretInfo = {
  name: 'channel.zalo_personal.sidecar_secret',
  label: 'Sidecar secret',
  group: 'channel_zalo_personal',
  set: true,
  hint: 'wxyz',
  updated_at: null,
};

const VERIFY: SecretInfo = {
  name: 'channel.messenger.verify_token',
  label: 'Verify token',
  group: 'channel_messenger',
  set: false,
  hint: null,
  updated_at: null,
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/channels': () => jsonResponse(200, [BASE, MESSENGER, ZALO]),
    'GET /api/secrets': () => jsonResponse(200, [TOKEN, VERIFY, SIDECAR]),
    'PUT /api/secrets/channel.telegram.bot_token': () => jsonResponse(200, TOKEN),
    'DELETE /api/secrets/channel.telegram.bot_token': () => jsonResponse(200, { ...TOKEN, set: false, hint: null }),
    'PUT /api/secrets/channel.messenger.verify_token': () => jsonResponse(200, { ...VERIFY, set: true }),
    'POST /api/channels/telegram/check': () => jsonResponse(200, { channel: 'telegram', account: '@eve_bot' }),
    'PUT /api/channels/telegram/enabled': () => jsonResponse(200, { ...BASE, enabled: true }),
    'PUT /api/channels/zalo_personal/enabled': () => jsonResponse(200, { ...ZALO, enabled: true }),
    'POST /api/channels/telegram/pairing': () =>
      jsonResponse(201, { channel: 'telegram', code: 'K7M2QX9A', expires_at: '2026-11-26T06:10:00Z' }),
    'POST /api/channels/telegram/rotate-path': () => jsonResponse(200, BASE),
    'GET /api/channels/zalo_personal/session': () => jsonResponse(200, { state: 'logged_out', updated_at: null }),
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

function body(key: string, index = 0): unknown {
  return JSON.parse(String(calls(key)[index]?.[1]?.body));
}

async function card(label: string) {
  renderPage();
  return (await screen.findByRole('listitem', { name: label })) as HTMLElement;
}

function renderPage() {
  return render(
    <MemoryRouter>
      <ChannelsPage />
    </MemoryRouter>,
  );
}

const TOTP_FORM = { name: 'Xác nhận bằng mã TOTP' };

describe('ChannelsPage', () => {
  it('shows each channel with its state and only the last four characters of a token', async () => {
    const telegram = await card('Telegram');
    expect(within(telegram).getByText('đang tắt')).toBeInTheDocument();
    expect(within(telegram).getByText('Bot token')).toBeInTheDocument();
    expect(within(telegram).getByText(/••••abcd/)).toBeInTheDocument();
    expect(within(telegram).getByText(BASE.webhook_url as string)).toBeInTheDocument();
    expect(within(telegram).getByText('chưa đăng ký webhook')).toBeInTheDocument();
    const messenger = screen.getByRole('listitem', { name: 'Messenger' });
    expect(within(messenger).getByText('chưa cấu hình')).toBeInTheDocument();
    expect(within(messenger).getByRole('switch')).toBeDisabled();
    const zalo = screen.getByRole('listitem', { name: 'Zalo cá nhân' });
    expect(within(zalo).getByText(ZALO.webhook_path)).toBeInTheDocument();
    expect(within(zalo).getByText(/chỉ dùng tài khoản Zalo phụ/)).toBeInTheDocument();
  });

  it('saves a token only after a TOTP code and never shows it again', async () => {
    const user = userEvent.setup();
    const telegram = await card('Telegram');
    await user.click(within(telegram).getByRole('button', { name: 'Đặt Bot token' }));
    const form = within(telegram).getByRole('form', { name: 'Đặt Bot token' });
    const input = within(form).getByLabelText(/Giá trị mới/);
    expect(input).toHaveAttribute('type', 'password');
    await user.type(input, '123:new-token');
    await user.click(within(form).getByRole('button', { name: 'Tiếp tục' }));
    expect(calls('PUT /api/secrets/channel.telegram.bot_token')).toHaveLength(0);
    const totp = within(telegram).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mã TOTP/), '123456');
    await user.click(within(totp).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(calls('PUT /api/secrets/channel.telegram.bot_token')).toHaveLength(1));
    expect(body('PUT /api/secrets/channel.telegram.bot_token')).toEqual({ value: '123:new-token', code: '123456' });
    expect(await within(telegram).findByText(/đăng ký lại webhook/)).toBeInTheDocument();
    expect(screen.queryByDisplayValue('123:new-token')).toBeNull();
  });

  it('shows a wrong code inside the prompt', async () => {
    const user = userEvent.setup();
    api.queue(
      'DELETE /api/secrets/channel.telegram.bot_token',
      jsonResponse(400, { error: { code: 'wrong_code', message: 'the code is not valid' } }),
    );
    const telegram = await card('Telegram');
    await user.click(within(telegram).getByRole('button', { name: 'Đặt Bot token' }));
    await user.click(within(telegram).getByRole('button', { name: 'Xoá giá trị' }));
    const totp = within(telegram).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mã TOTP/), '000000');
    await user.click(within(totp).getByRole('button', { name: 'Xoá giá trị' }));
    expect(await within(totp).findByRole('alert')).toHaveTextContent(/Mã TOTP không đúng/);
    expect(body('DELETE /api/secrets/channel.telegram.bot_token')).toEqual({ code: '000000' });
  });

  it('offers a random verify token for Messenger and shows it before saving', async () => {
    const user = userEvent.setup();
    const messenger = await card('Messenger');
    await user.click(within(messenger).getByRole('button', { name: 'Đặt Verify token' }));
    await user.click(within(messenger).getByRole('button', { name: 'Tạo chuỗi ngẫu nhiên' }));
    const input = within(messenger).getByLabelText(/Giá trị mới/);
    expect(input).toHaveAttribute('type', 'text');
    expect((input as HTMLInputElement).value).toMatch(/^[0-9a-f]{48}$/);
    expect(within(messenger).getByText(/Chép chuỗi này/)).toBeInTheDocument();
  });

  it('checks the token, enables, pairs and asks before changing the path', async () => {
    const user = userEvent.setup();
    api.queue('GET /api/channels', jsonResponse(200, [BASE, MESSENGER, ZALO]));
    api.queue('GET /api/channels', jsonResponse(200, [BASE, MESSENGER, ZALO]));
    api.queue('GET /api/channels', jsonResponse(200, [{ ...BASE, enabled: true }, MESSENGER, ZALO]));
    const telegram = await card('Telegram');
    expect(within(telegram).getByRole('button', { name: 'Lấy mã ghép' })).toBeDisabled();
    await user.click(within(telegram).getByRole('button', { name: 'Kiểm tra token' }));
    expect(await within(telegram).findByText('Token đúng, bot: @eve_bot')).toBeInTheDocument();
    await user.click(within(telegram).getByRole('switch'));
    await waitFor(() => expect(calls('PUT /api/channels/telegram/enabled')).toHaveLength(1));
    expect(body('PUT /api/channels/telegram/enabled')).toEqual({ enabled: true, accept_risk: false });
    await user.click(within(telegram).getByRole('button', { name: 'Lấy mã ghép' }));
    expect(calls('POST /api/channels/telegram/pairing')).toHaveLength(0);
    const totp = within(telegram).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mã TOTP/), '246810');
    await user.click(within(totp).getByRole('button', { name: 'Lấy mã ghép' }));
    expect(await within(telegram).findByText('/pair K7M2QX9A')).toBeInTheDocument();
    expect(body('POST /api/channels/telegram/pairing')).toEqual({ code: '246810' });
    await user.click(within(telegram).getByRole('button', { name: 'Đổi đường dẫn' }));
    expect(calls('POST /api/channels/telegram/rotate-path')).toHaveLength(0);
    const ask = within(telegram).getByRole('group', { name: 'Đổi đường dẫn' });
    await user.click(within(ask).getByRole('button', { name: 'Xác nhận' }));
    await waitFor(() => expect(calls('POST /api/channels/telegram/rotate-path')).toHaveLength(1));
  });

  it('turns Zalo personal on only after "I understand the risk", with no TOTP', async () => {
    const user = userEvent.setup();
    const zalo = await card('Zalo cá nhân');
    await user.click(within(zalo).getByRole('switch'));
    expect(calls('PUT /api/channels/zalo_personal/enabled')).toHaveLength(0);
    const ask = within(zalo).getByRole('group', { name: 'Bật Zalo cá nhân' });
    const on = within(ask).getByRole('button', { name: 'Bật kênh' });
    expect(on).toBeDisabled();
    await user.click(within(ask).getByRole('checkbox', { name: /Tôi hiểu rủi ro/ }));
    await user.click(on);
    await waitFor(() => expect(calls('PUT /api/channels/zalo_personal/enabled')).toHaveLength(1));
    expect(body('PUT /api/channels/zalo_personal/enabled')).toEqual({ enabled: true, accept_risk: true });
    expect(screen.queryByRole('form', TOTP_FORM)).toBeNull();
  });
});
