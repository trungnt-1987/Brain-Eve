// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import './i18n';
import { ZaloSession } from './ZaloSession';

const QR = 'data:image/png;base64,iVBORw0KGgo=';

describe('ZaloSession', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('vi');
    setCsrfToken('csrf');
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('logs in with a QR code, polls until logged in, then logs out', async () => {
    const api = routedFetch({
      'POST /api/channels/zalo_personal/login': () =>
        jsonResponse(200, { state: 'unknown', updated_at: null }),
      'POST /api/channels/zalo_personal/logout': () =>
        jsonResponse(200, { state: 'logged_out', updated_at: null }),
    });
    api.queue('GET /api/channels/zalo_personal/session', jsonResponse(200, { state: 'logged_out', updated_at: null }));
    api.queue('GET /api/channels/zalo_personal/session', jsonResponse(200, { state: 'qr', qr: QR, updated_at: null }));
    api.queue(
      'GET /api/channels/zalo_personal/session',
      jsonResponse(200, { state: 'logged_in', display_name: 'Trung phụ', updated_at: null }),
    );
    vi.stubGlobal('fetch', api.fn);
    const user = userEvent.setup();
    render(<ZaloSession channelId="zalo_personal" enabled />);
    expect(await screen.findByText(/chưa đăng nhập/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Đăng nhập bằng mã QR' }));
    const img = await screen.findByRole('img', { name: 'Mã QR đăng nhập Zalo' }, { timeout: 5000 });
    expect(img).toHaveAttribute('src', QR);
    expect(await screen.findByText(/đã đăng nhập \(Trung phụ\)/, {}, { timeout: 5000 })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Đăng xuất Zalo' }));
    const ask = screen.getByRole('group', { name: 'Đăng xuất Zalo' });
    expect(ask).toHaveTextContent(/xoá dữ liệu đăng nhập/);
    await user.click(within(ask).getByRole('button', { name: 'Đăng xuất Zalo' }));
    await waitFor(() => expect(screen.getByText(/chưa đăng nhập/)).toBeInTheDocument());
  }, 15000);

  it('shows server errors', async () => {
    const api = routedFetch({
      'GET /api/channels/zalo_personal/session': () => jsonResponse(200, { state: 'logged_out', updated_at: null }),
      'POST /api/channels/zalo_personal/login': () =>
        jsonResponse(502, { error: { code: 'channel_send_failed', message: 'cannot reach the platform' } }),
    });
    vi.stubGlobal('fetch', api.fn);
    const user = userEvent.setup();
    render(<ZaloSession channelId="zalo_personal" enabled />);
    await user.click(await screen.findByRole('button', { name: 'Đăng nhập bằng mã QR' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('cannot reach the platform');
  });

  it('asks to turn the channel on before a QR login', async () => {
    const api = routedFetch({
      'GET /api/channels/zalo_personal/session': () => jsonResponse(200, { state: 'logged_out', updated_at: null }),
    });
    vi.stubGlobal('fetch', api.fn);
    render(<ZaloSession channelId="zalo_personal" enabled={false} />);
    expect(await screen.findByText(/Bật kênh trước/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Đăng nhập bằng mã QR' })).not.toBeInTheDocument();
  });
});
