// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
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
  polling: false,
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
  polling: false,
  can_check: false,
  needs_risk_ack: true,
  secrets: ['channel.zalo_personal.sidecar_secret'],
  webhook_set: null,
  webhook_path: '/webhooks/ch/zalo_personal/xyz',
  webhook_url: null,
};

const WHATSAPP: ChannelInfo = {
  ...BASE,
  id: 'whatsapp',
  label: 'WhatsApp',
  auto_webhook: false,
  polling: false,
  can_check: false,
  secrets: ['channel.whatsapp.verify_token'],
  missing_secrets: ['channel.whatsapp.verify_token'],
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
  name: 'channel.whatsapp.verify_token',
  label: 'Verify token',
  group: 'channel_whatsapp',
  set: false,
  hint: null,
  updated_at: null,
};

const ADDED = {
  id: 'ffffffffffff',
  nickname: '',
  zalo_name: '',
  chat: true,
  state: 'logged_out',
  login_running: true,
  qr: null,
  reason: null,
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  window.localStorage.clear();
  api = routedFetch({
    'GET /api/channels': () => jsonResponse(200, [BASE, WHATSAPP, ZALO]),
    'GET /api/secrets': () => jsonResponse(200, [TOKEN, VERIFY, SIDECAR]),
    'PUT /api/secrets': () => jsonResponse(200, [TOKEN]),
    'DELETE /api/secrets/channel.telegram.bot_token': () => jsonResponse(200, { ...TOKEN, set: false, hint: null }),
    'POST /api/channels/telegram/check': () => jsonResponse(200, { channel: 'telegram', account: '@eve_bot' }),
    'PUT /api/channels/telegram/enabled': () => jsonResponse(200, { ...BASE, enabled: true }),
    'PUT /api/channels/zalo_personal/enabled': () => jsonResponse(200, { ...ZALO, enabled: true }),
    'POST /api/channels/telegram/pairing': () =>
      jsonResponse(201, { channel: 'telegram', code: 'K7M2QX9A', expires_at: '2026-11-26T06:10:00Z' }),
    'POST /api/channels/whatsapp/rotate-path': () => jsonResponse(200, WHATSAPP),
    'POST /api/channels/telegram/webhook': () => jsonResponse(200, { ...BASE, webhook_set: true }),
    'POST /api/channels/telegram/test': () => new Response(null, { status: 204 }),
    'GET /api/channels/zalo_personal/accounts': () => jsonResponse(200, []),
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

function renderPage() {
  return render(
    <MemoryRouter>
      <ChannelsPage />
    </MemoryRouter>,
  );
}

async function openTab(label: string) {
  const user = userEvent.setup();
  renderPage();
  await user.click(await screen.findByRole('tab', { name: label }));
  return { user, panel: screen.getByRole('tabpanel') };
}

const TOTP_FORM = { name: 'Xác nhận' };

describe('ChannelsPage', () => {
  it('shows one tab per channel and the chosen channel in the panel', async () => {
    const user = userEvent.setup();
    renderPage();
    const tabs = await screen.findAllByRole('tab');
    expect(tabs.map((tab) => tab.textContent)).toEqual(['Telegram', 'WhatsApp', 'Zalo cá nhân']);
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true');
    const panel = screen.getByRole('tabpanel');
    expect(within(panel).getByRole('heading', { name: 'Telegram' })).toBeInTheDocument();
    expect(within(panel).getByText('Đang tắt')).toBeInTheDocument();
    expect(within(panel).getByText(/Gạt công tắc để bật/)).toBeInTheDocument();
    const token = within(panel).getByLabelText('Mã bot (token)');
    expect(token).toHaveAttribute('type', 'password');
    expect(token).toHaveValue('');
    expect(token).toHaveAttribute('placeholder', 'Đã lưu. Để trống nếu không đổi');
    expect(within(panel).getByText(/••••abcd/)).toBeInTheDocument();
    // Telegram registers its webhook itself, so its address is not shown at all.
    expect(within(panel).queryByText(BASE.webhook_url as string)).toBeNull();
    expect(within(panel).getByText('chưa đăng ký webhook')).toBeInTheDocument();
    expect(within(panel).getByRole('button', { name: 'Gửi tin thử' })).toBeDisabled();
    // Arrow keys move between tabs and the choice is remembered.
    tabs[0]?.focus();
    await user.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'WhatsApp' })).toHaveAttribute('aria-selected', 'true');
    expect(window.localStorage.getItem('eve.channelTab')).toBe('whatsapp');
    const whatsapp = screen.getByRole('tabpanel');
    expect(within(whatsapp).getByText('Chưa cấu hình')).toBeInTheDocument();
    expect(within(whatsapp).getByRole('switch')).toBeDisabled();
    await user.click(screen.getByRole('tab', { name: 'Zalo cá nhân' }));
    const zalo = screen.getByRole('tabpanel');
    // Eve makes the sidecar's secret and webhook path itself (v0.1.0): neither is shown
    // (M12a, as in ma_nguon-mau). The owner field and the account list are.
    expect(within(zalo).queryByText('Webhook (nâng cao)')).toBeNull();
    expect(within(zalo).queryByLabelText('Sidecar secret')).toBeNull();
    expect(within(zalo).queryByText(ZALO.webhook_path)).toBeNull();
    expect(within(zalo).queryByRole('button', { name: /Lưu và bật kênh|Lưu thay đổi/ })).toBeNull();
    expect(within(zalo).getByText('Tài khoản chủ')).toBeInTheDocument();
    expect(await within(zalo).findByText(/Chưa có tài khoản Zalo nào/)).toBeInTheDocument();
    expect(within(zalo).getByText(/Tuyệt đối không sử dụng với mục đích Spam/)).toBeInTheDocument();
  });

  it('saves the typed tokens together with one TOTP code, then turns the channel on', async () => {
    const { user, panel } = await openTab('Telegram');
    await user.type(within(panel).getByLabelText('Mã bot (token)'), '123:new-token');
    await user.click(within(panel).getByRole('button', { name: 'Lưu và bật kênh' }));
    expect(calls('PUT /api/secrets')).toHaveLength(0);
    const totp = within(panel).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mật khẩu hoặc mã PIN/), '123456');
    await user.click(within(totp).getByRole('button', { name: 'Lưu và bật kênh' }));
    await waitFor(() => expect(calls('PUT /api/channels/telegram/enabled')).toHaveLength(1));
    expect(body('PUT /api/secrets')).toEqual({
      values: { 'channel.telegram.bot_token': '123:new-token' },
      code: '123456',
    });
    // A new bot token registers the webhook straight away.
    await waitFor(() => expect(calls('POST /api/channels/telegram/webhook')).toHaveLength(1));
    expect(await within(panel).findByText('Đã lưu và bật kênh.')).toBeInTheDocument();
    expect(screen.queryByDisplayValue('123:new-token')).toBeNull();
  });

  it('says so when the new bot token is saved but the webhook cannot be registered', async () => {
    api.queue(
      'POST /api/channels/telegram/webhook',
      jsonResponse(400, { error: { code: 'channel_error', message: 'bad token' } }),
    );
    const { user, panel } = await openTab('Telegram');
    await user.type(within(panel).getByLabelText('Mã bot (token)'), '123:new-token');
    await user.click(within(panel).getByRole('button', { name: 'Lưu và bật kênh' }));
    const totp = within(panel).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mật khẩu hoặc mã PIN/), '123456');
    await user.click(within(totp).getByRole('button', { name: 'Lưu và bật kênh' }));
    expect(await within(panel).findByText(/chưa đăng ký được webhook/)).toBeInTheDocument();
    expect(calls('PUT /api/secrets')).toHaveLength(1);
  });

  it('saves a token while Telegram polls without any webhook notice', async () => {
    const polling = { ...BASE, polling: true, webhook_url: null };
    api.queue('GET /api/channels', jsonResponse(200, [polling, WHATSAPP, ZALO]));
    const { user, panel } = await openTab('Telegram');
    await user.type(within(panel).getByLabelText('Mã bot (token)'), '123:new-token');
    await user.click(within(panel).getByRole('button', { name: 'Lưu và bật kênh' }));
    const totp = within(panel).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mật khẩu hoặc mã PIN/), '123456');
    await user.click(within(totp).getByRole('button', { name: 'Lưu và bật kênh' }));
    expect(await within(panel).findByText('Đã lưu và bật kênh.')).toBeInTheDocument();
    expect(within(panel).queryByText(/chưa đăng ký được webhook/)).toBeNull();
    expect(calls('POST /api/channels/telegram/webhook')).toHaveLength(0);
  });

  it('shows why the bot is not connected on the card (v0.1.24)', async () => {
    const failing = {
      ...BASE,
      enabled: true,
      polling: true,
      webhook_url: null,
      poll_failures: 3,
      poll_error: 'Telegram: the platform refused the deleteWebhook (HTTP 404)',
    };
    api.queue('GET /api/channels', jsonResponse(200, [failing, WHATSAPP, ZALO]));
    const { panel } = await openTab('Telegram');
    const alert = await within(panel).findByRole('alert');
    expect(alert).toHaveTextContent('Nền tảng từ chối mã bot');
    expect(alert).toHaveTextContent('123456789:AAxxxx');
  });

  it('says a network problem is not a wrong token, and waits for 3 failures (v0.1.24)', async () => {
    const offline = {
      ...BASE,
      enabled: true,
      polling: true,
      webhook_url: null,
      poll_failures: 3,
      poll_error: 'Telegram: cannot reach the platform',
    };
    api.queue('GET /api/channels', jsonResponse(200, [offline, WHATSAPP, ZALO]));
    const { panel } = await openTab('Telegram');
    const alert = await within(panel).findByRole('alert');
    expect(alert).toHaveTextContent('chưa kết nối được tới nền tảng');
    expect(alert).not.toHaveTextContent('mã bot');
    expect(alert).not.toHaveTextContent('cannot reach');
  });

  it('does not blame the token when the platform is busy or down (v0.1.24 QA-09)', async () => {
    const busy = {
      ...BASE,
      enabled: true,
      polling: true,
      webhook_url: null,
      poll_failures: 3,
      poll_error: 'Telegram: the platform refused the getUpdates (HTTP 429)',
    };
    api.queue('GET /api/channels', jsonResponse(200, [busy, WHATSAPP, ZALO]));
    const { panel } = await openTab('Telegram');
    const alert = await within(panel).findByRole('alert');
    expect(alert).toHaveTextContent('đang lỗi hoặc quá tải');
    expect(alert).not.toHaveTextContent('mã bot');
  });

  it('does not warn after one failed poll (v0.1.24)', async () => {
    const once = {
      ...BASE,
      enabled: true,
      polling: true,
      webhook_url: null,
      poll_failures: 1,
      poll_error: 'Telegram: cannot reach the platform',
    };
    api.queue('GET /api/channels', jsonResponse(200, [once, WHATSAPP, ZALO]));
    const { panel } = await openTab('Telegram');
    await within(panel).findByLabelText('Mã bot (token)');
    expect(within(panel).queryByText(/chưa nhận được tin/)).toBeNull();
  });

  it('checks the bot token shape before asking for the password (v0.1.24)', async () => {
    const shaped = {
      ...BASE,
      formats: { 'channel.telegram.bot_token': '[0-9]{5,15}:[A-Za-z0-9_-]{20,64}' },
    };
    api.queue('GET /api/channels', jsonResponse(200, [shaped, WHATSAPP, ZALO]));
    const { user, panel } = await openTab('Telegram');
    await user.type(within(panel).getByLabelText('Mã bot (token)'), 'AAAAexampletokenwithoutbotidprefix00');
    await user.click(within(panel).getByRole('button', { name: 'Lưu và bật kênh' }));
    expect(await within(panel).findByText(/sao chép đủ cả phần số/)).toBeInTheDocument();
    expect(within(panel).queryByRole('form', TOTP_FORM)).toBeNull();
    expect(calls('PUT /api/secrets')).toHaveLength(0);
  });

  it('shows the token format help when the server refuses the shape (v0.1.24)', async () => {
    api.queue(
      'PUT /api/secrets',
      jsonResponse(400, { error: { code: 'secret_format', message: 'Mã bot Telegram có dạng ...' } }),
    );
    const { user, panel } = await openTab('Telegram');
    await user.type(within(panel).getByLabelText('Mã bot (token)'), '123:new-token');
    await user.click(within(panel).getByRole('button', { name: 'Lưu và bật kênh' }));
    const totp = within(panel).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mật khẩu hoặc mã PIN/), '123456');
    await user.click(within(totp).getByRole('button', { name: 'Lưu và bật kênh' }));
    expect(await within(panel).findByText(/sao chép đủ cả phần số/)).toBeInTheDocument();
    expect(within(panel).queryByText(/chỉ được gồm chữ, số/)).toBeNull();
  });

  it('closes the code prompt once the tokens are saved, even if turning on fails', async () => {
    api.queue(
      'PUT /api/channels/telegram/enabled',
      jsonResponse(503, { error: { code: 'unavailable', message: 'down' } }),
    );
    const { user, panel } = await openTab('Telegram');
    await user.type(within(panel).getByLabelText('Mã bot (token)'), '123:new-token');
    await user.click(within(panel).getByRole('button', { name: 'Lưu và bật kênh' }));
    const totp = within(panel).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mật khẩu hoặc mã PIN/), '123456');
    await user.click(within(totp).getByRole('button', { name: 'Lưu và bật kênh' }));
    await waitFor(() => expect(calls('PUT /api/channels/telegram/enabled')).toHaveLength(1));
    await waitFor(() => expect(within(panel).queryByRole('form', TOTP_FORM)).toBeNull());
    expect(calls('PUT /api/secrets')).toHaveLength(1);
  });

  it('turns on without a code when nothing was typed and every token is saved', async () => {
    const { user, panel } = await openTab('Telegram');
    await user.click(within(panel).getByRole('button', { name: 'Lưu và bật kênh' }));
    await waitFor(() => expect(calls('PUT /api/channels/telegram/enabled')).toHaveLength(1));
    expect(calls('PUT /api/secrets')).toHaveLength(0);
    // The webhook was still missing, so turning on registers it too.
    await waitFor(() => expect(calls('POST /api/channels/telegram/webhook')).toHaveLength(1));
  });

  it('removes a saved token after a TOTP code and shows a wrong code in the prompt', async () => {
    api.queue(
      'DELETE /api/secrets/channel.telegram.bot_token',
      jsonResponse(400, { error: { code: 'wrong_secret', message: 'the code is not valid' } }),
    );
    const { user, panel } = await openTab('Telegram');
    await user.click(within(panel).getByRole('button', { name: 'Xoá Mã bot (token)' }));
    const totp = within(panel).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mật khẩu hoặc mã PIN/), '000000');
    await user.click(within(totp).getByRole('button', { name: 'Xoá' }));
    expect(await within(totp).findByRole('alert')).toHaveTextContent(/Mật khẩu hoặc PIN không đúng/);
    expect(body('DELETE /api/secrets/channel.telegram.bot_token')).toEqual({ code: '000000' });
  });

  it('offers a random verify token for WhatsApp and names what is still missing', async () => {
    const { user, panel } = await openTab('WhatsApp');
    await user.click(within(panel).getByRole('button', { name: 'Tạo chuỗi ngẫu nhiên' }));
    const input = within(panel).getByLabelText('Verify token');
    expect(input).toHaveAttribute('type', 'text');
    expect((input as HTMLInputElement).value).toMatch(/^[0-9a-f]{48}$/);
    expect(within(panel).getByText(/Chép chuỗi này/)).toBeInTheDocument();
    await user.clear(input);
    await user.click(within(panel).getByRole('button', { name: 'Lưu và bật kênh' }));
    expect(within(panel).getByRole('alert')).toHaveTextContent('Còn thiếu: Verify token.');
  });

  it('says the owner account is paired without a "✓" when the channel gives no name (QA6-011)', async () => {
    const paired = { ...WHATSAPP, enabled: true, missing_secrets: [], owner_bound: true, owner_label: null };
    api.queue('GET /api/channels', jsonResponse(200, [BASE, paired, ZALO]));
    const { panel } = await openTab('WhatsApp');
    expect(within(panel).getByText('Đã ghép tài khoản chủ')).toBeInTheDocument();
    expect(within(panel).getByText(/Đang nhận tin từ tài khoản chủ đã ghép\./)).toBeInTheDocument();
    expect(panel.textContent).not.toContain('✓');
  });

  it('names Zalo cá nhân in English on the English page (QA6-008)', async () => {
    await i18n.changeLanguage('en');
    renderPage();
    const tabs = await screen.findAllByRole('tab');
    expect(tabs.map((tab) => tab.textContent)).toEqual(['Telegram', 'WhatsApp', 'Personal Zalo']);
    await i18n.changeLanguage('vi');
  });

  it('checks the token, pairs with a code and sends a test', async () => {
    const on = { ...BASE, enabled: true };
    const paired = { ...on, owner_bound: true, owner_label: '@trung' };
    api.queue('GET /api/channels', jsonResponse(200, [on, WHATSAPP, ZALO]));
    api.queue('GET /api/channels', jsonResponse(200, [on, WHATSAPP, ZALO]));
    api.queue('GET /api/channels', jsonResponse(200, [paired, WHATSAPP, ZALO]));
    const { user, panel } = await openTab('Telegram');
    expect(within(panel).getByText(/chưa ghép tài khoản chủ/)).toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: 'Kiểm tra token' }));
    expect(await within(panel).findByText('Token đúng, bot: @eve_bot')).toBeInTheDocument();
    // No TOTP for a pairing code (owner decision 26/11): one click shows it.
    await user.click(within(panel).getByRole('button', { name: 'Lấy mã ghép' }));
    expect(await within(panel).findByText('/pair K7M2QX9A')).toBeInTheDocument();
    expect(calls('POST /api/channels/telegram/pairing')).toHaveLength(1);
    // The webhook was still missing: it is registered before the code is handed out.
    expect(calls('POST /api/channels/telegram/webhook')).toHaveLength(1);
    expect(within(panel).queryByRole('form', TOTP_FORM)).toBeNull();
    // Telegram registers its own webhook: no webhook section at all (owner feedback 26/11).
    expect(within(panel).queryByText('Webhook (nâng cao)')).toBeNull();
    expect(within(panel).queryByRole('button', { name: 'Đổi đường dẫn' })).toBeNull();
    expect(await within(panel).findByText('Đã ghép: @trung')).toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: 'Gửi tin thử' }));
    await waitFor(() => expect(calls('POST /api/channels/telegram/test')).toHaveLength(1));
    expect(await within(panel).findByText(/Đã gửi tin thử tới @trung/)).toBeInTheDocument();
  });

  it('hands out the pairing code without a webhook while Telegram polls behind a public address (v0.1.22)', async () => {
    const polling = {
      ...BASE,
      enabled: true,
      polling: true,
      webhook_url: 'https://eve.example.com/webhooks/ch/telegram/x',
      webhook_set: false,
    };
    api.queue('GET /api/channels', jsonResponse(200, [polling, WHATSAPP, ZALO]));
    api.queue('GET /api/channels', jsonResponse(200, [polling, WHATSAPP, ZALO]));
    const { user, panel } = await openTab('Telegram');
    expect(within(panel).queryByText('chưa đăng ký webhook')).toBeNull();
    await user.click(within(panel).getByRole('button', { name: 'Lấy mã ghép' }));
    expect(await within(panel).findByText('/pair K7M2QX9A')).toBeInTheDocument();
    expect(calls('POST /api/channels/telegram/webhook')).toHaveLength(0);
  });

  it('says nothing about webhooks while Telegram polls, and warns on a channel that needs an address', async () => {
    const polling = { ...BASE, enabled: true, polling: true, webhook_url: null, webhook_set: false };
    const whatsapp = { ...WHATSAPP, webhook_url: null };
    api.queue('GET /api/channels', jsonResponse(200, [polling, whatsapp, ZALO]));
    const { user, panel } = await openTab('Telegram');
    expect(within(panel).queryByText('chưa đăng ký webhook')).toBeNull();
    expect(within(panel).queryByText(/Truy cập từ xa/)).toBeNull();
    await user.click(screen.getByRole('tab', { name: 'WhatsApp' }));
    expect(within(screen.getByRole('tabpanel')).getByText(/Truy cập từ xa/)).toBeInTheDocument();
  });

  it('keeps the WhatsApp webhook address and path change folded away', async () => {
    const { user, panel } = await openTab('WhatsApp');
    const adv = within(panel).getByText('Webhook (nâng cao)', { exact: true });
    expect(adv.closest('details')).not.toHaveAttribute('open');
    await user.click(adv);
    await user.click(within(panel).getByRole('button', { name: 'Đổi đường dẫn' }));
    expect(calls('POST /api/channels/whatsapp/rotate-path')).toHaveLength(0);
    const ask = within(panel).getByRole('group', { name: 'Đổi đường dẫn' });
    await user.click(within(ask).getByRole('button', { name: 'Xác nhận' }));
    await waitFor(() => expect(calls('POST /api/channels/whatsapp/rotate-path')).toHaveLength(1));
  });

  it('turns Zalo personal on at once and goes to the QR code, with no risk panel', async () => {
    api.queue('POST /api/channels/zalo_personal/accounts', jsonResponse(201, ADDED));
    const { user, panel } = await openTab('Zalo cá nhân');
    await user.click(within(panel).getByRole('switch'));
    await waitFor(() => expect(calls('PUT /api/channels/zalo_personal/enabled')).toHaveLength(1));
    expect(body('PUT /api/channels/zalo_personal/enabled')).toEqual({ enabled: true, accept_risk: true });
    expect(screen.queryByRole('group', { name: 'Bật Zalo cá nhân' })).toBeNull();
    expect(screen.queryByRole('checkbox', { name: /Tôi hiểu rủi ro/ })).toBeNull();
    const dialog = await screen.findByRole('dialog', { name: 'Kết nối Zalo cá nhân' });
    await waitFor(() => expect(calls('POST /api/channels/zalo_personal/accounts')).toHaveLength(1));
    expect(within(dialog).getByText('Đang tạo mã QR…')).toBeInTheDocument();
    expect(within(dialog).queryByRole('button', { name: /Tôi hiểu rủi ro/ })).toBeNull();
    expect(screen.queryByRole('form', TOTP_FORM)).toBeNull();
  });

  it('opens no QR code when an account is logged in already', async () => {
    const list = 'GET /api/channels/zalo_personal/accounts';
    const logged = jsonResponse(200, [{ ...ADDED, state: 'logged_in', login_running: false }]);
    api.queue(list, logged.clone());
    api.queue(list, logged.clone());
    const { user, panel } = await openTab('Zalo cá nhân');
    await user.click(within(panel).getByRole('switch'));
    await waitFor(() => expect(calls(list).length).toBeGreaterThanOrEqual(2));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('lets the owner pick which Trợ lý answers the channel, Eve by default', async () => {
    api.queue(
      'GET /api/agents',
      jsonResponse(200, { agents: [{ slug: 'eve', name: 'Eve Hỗ trợ' }], tags: [], core: null }),
    );
    api.queue('PUT /api/channels/telegram/agent', jsonResponse(200, { ...BASE, agent_slug: 'eve' }));
    const { user, panel } = await openTab('Telegram');
    const who = await within(panel).findByRole('combobox', { name: 'Trợ lý trả lời kênh này' });
    expect(who).toHaveValue('');
    await user.selectOptions(who, 'eve');
    await waitFor(() => expect(calls('PUT /api/channels/telegram/agent')).toHaveLength(1));
    expect(body('PUT /api/channels/telegram/agent')).toEqual({ agent: 'eve' });
  });
});

describe('ChannelsPage on a phone (v0.1.29)', () => {
  beforeEach(() => asPhone());

  async function open(label: string) {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <PhoneScreen title="Kênh nhắn tin">
          <ChannelsPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: label }));
    return user;
  }

  it('picks a channel from the chips and saves a token with the password in a sheet', async () => {
    const user = await open('Telegram');
    expect(screen.getByRole('button', { name: 'Telegram' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByRole('tab')).toBeNull();
    await user.type(screen.getByLabelText('Mã bot (token)'), '123456789:AA-fake-for-tests');
    await user.click(screen.getByRole('button', { name: /^Lưu/ }));
    const sheet = within(screen.getByRole('dialog', { name: 'Lưu thông tin kết nối Telegram' }));
    await user.type(sheet.getByLabelText('Mật khẩu hoặc mã PIN'), 'mat-khau-thu');
    await user.click(sheet.getByRole('button', { name: /^Lưu/ }));
    await waitFor(() => expect(calls('PUT /api/secrets')).toHaveLength(1));
    expect(body('PUT /api/secrets')).toEqual({
      values: { 'channel.telegram.bot_token': '123456789:AA-fake-for-tests' },
      code: 'mat-khau-thu',
    });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('keeps the guide and the webhook address behind rows', async () => {
    const user = await open('WhatsApp');
    expect(screen.queryByText(/API Setup/)).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Hướng dẫn thiết lập' }));
    expect(within(screen.getByRole('dialog', { name: 'Hướng dẫn thiết lập' })).getByText(/API Setup/)).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await user.click(screen.getByRole('button', { name: 'Webhook (nâng cao)' }));
    await user.click(screen.getByRole('button', { name: 'Đổi đường dẫn' }));
    await user.click(within(screen.getByRole('dialog', { name: 'Đổi đường dẫn' })).getByRole('button', { name: 'Xác nhận' }));
    await waitFor(() => expect(calls('POST /api/channels/whatsapp/rotate-path')).toHaveLength(1));
  });
});
