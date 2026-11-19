// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import { ChannelsPanel } from './ChannelsPanel';

const TELEGRAM = {
  id: 'telegram',
  label: 'Telegram',
  available: true,
  unavailable_reason: '',
  enabled: false,
  auto_webhook: true,
  missing_secrets: ['channel.telegram.bot_token'],
  owner_bound: false,
  owner_label: null,
  pairing_active: false,
  webhook_path: '/webhooks/ch/telegram/abc',
  webhook_url: null,
  received_count: 0,
  rejected_count: 0,
  last_received_at: null,
};

const PERSONAL = {
  ...TELEGRAM,
  id: 'zalo_personal',
  label: 'Zalo cá nhân',
  available: false,
  unavailable_reason: 'set EVE_ZALO_PERSONAL_ENABLED',
  auto_webhook: false,
  missing_secrets: [],
};

describe('ChannelsPanel', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('vi');
    setCsrfToken('csrf');
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('shows channels, missing secrets and pairing code', async () => {
    const paired = {
      ...TELEGRAM,
      enabled: true,
      missing_secrets: [],
      owner_bound: true,
      owner_label: 'trung',
      webhook_url: 'https://eve.example.com/webhooks/ch/telegram/abc',
    };
    const api = routedFetch({
      'GET /api/channels': () => jsonResponse(200, [TELEGRAM, PERSONAL]),
      'POST /api/channels/telegram/pairing': () =>
        jsonResponse(201, { channel: 'telegram', code: 'K7M2QX9A', expires_at: '2026-11-18' }),
      'PUT /api/channels/telegram/enabled': () => jsonResponse(200, paired),
      'DELETE /api/channels/telegram/owner': () => jsonResponse(200, TELEGRAM),
      'POST /api/channels/telegram/webhook': () => jsonResponse(200, paired),
      'POST /api/channels/telegram/rotate-path': () => jsonResponse(200, paired),
    });
    vi.stubGlobal('fetch', api.fn);
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const user = userEvent.setup();
    render(<ChannelsPanel />);

    const card = await screen.findByRole('article', { name: 'Telegram' });
    expect(within(card).getByText('channel.telegram.bot_token')).toBeInTheDocument();
    expect(within(card).getByText(/Chưa đặt EVE_PUBLIC_URL/)).toBeInTheDocument();
    expect(within(card).getByRole('button', { name: 'Đăng ký webhook' })).toBeDisabled();
    expect(screen.getByText(/Đang tắt trong cấu hình máy chủ: set EVE_ZALO_PERSONAL_ENABLED/)).toBeInTheDocument();

    await user.click(within(card).getByRole('button', { name: 'Lấy mã ghép' }));
    expect(await screen.findByText('/pair K7M2QX9A')).toBeInTheDocument();

    api.queue('GET /api/channels', jsonResponse(200, [paired, PERSONAL]));
    await user.click(within(card).getByRole('checkbox'));
    const pairedCard = await screen.findByRole('article', { name: 'Telegram' });
    await waitFor(() => expect(within(pairedCard).getByText(/Đã ghép \(trung\)/)).toBeInTheDocument());
    const put = api.fn.mock.calls.find(([, init]) => init?.method === 'PUT');
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({ enabled: true });

    api.queue('GET /api/channels', jsonResponse(200, [paired, PERSONAL]));
    await user.click(within(pairedCard).getByRole('button', { name: 'Đăng ký webhook' }));
    api.queue('GET /api/channels', jsonResponse(200, [paired, PERSONAL]));
    await user.click(within(pairedCard).getByRole('button', { name: 'Đổi đường dẫn' }));
    await user.click(within(pairedCard).getByRole('button', { name: 'Gỡ ghép' }));
    await waitFor(() =>
      expect(api.fn.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(true),
    );
  });

  it('shows server errors and load failures', async () => {
    const api = routedFetch({
      'GET /api/channels': () => jsonResponse(200, [TELEGRAM]),
      'PUT /api/channels/telegram/enabled': () =>
        jsonResponse(400, { error: { code: 'channel_error', message: 'set these secrets first' } }),
    });
    vi.stubGlobal('fetch', api.fn);
    const user = userEvent.setup();
    const { unmount } = render(<ChannelsPanel />);
    const card = await screen.findByRole('article', { name: 'Telegram' });
    await user.click(within(card).getByRole('checkbox'));
    expect(await screen.findByRole('alert')).toHaveTextContent('set these secrets first');
    unmount();

    vi.stubGlobal('fetch', routedFetch({ 'GET /api/channels': () => jsonResponse(500, {}) }).fn);
    render(<ChannelsPanel />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Không tải được danh sách kênh.');
  });
});
