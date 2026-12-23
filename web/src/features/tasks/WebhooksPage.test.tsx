// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Webhook screen: the secret (shown once) and the whole address can be copied (QA3-012).
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
import { jsonResponse, routedFetch } from '../../test-utils';
import './i18n';
import { WebhooksPage } from './WebhooksPage';

const HOOK = {
  id: 'w1',
  name: 'Cảnh báo Grafana',
  scheme: 'eve',
  action: 'inbox',
  enabled: true,
  received_count: 0,
  last_received_at: null,
  created_at: '2026-12-22T00:00:00Z',
  path: '/webhooks/b/main0001/in/w1',
};

beforeEach(async () => {
  const api = routedFetch({
    'GET /api/webhooks': () => jsonResponse(200, [HOOK]),
    'POST /api/webhooks/w1/rotate': () => jsonResponse(200, { endpoint: HOOK, secret: 'khoa-bi-mat-43-ky-tu' }),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

describe('Webhook', () => {
  it('shows the whole address and copies the secret and the address', async () => {
    const user = userEvent.setup();
    const written: string[] = [];
    vi.spyOn(navigator.clipboard, 'writeText').mockImplementation((text) => {
      written.push(text);
      return Promise.resolve();
    });
    render(<WebhooksPage />);
    const address = `${window.location.origin}${HOOK.path}`;
    expect(await screen.findByText(address)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Đổi khoá/ }));
    const box = await screen.findByRole('alert');
    expect(within(box).getByText('khoa-bi-mat-43-ky-tu')).toBeInTheDocument();
    expect(within(box).getByText(address)).toBeInTheDocument();
    await user.click(within(box).getByRole('button', { name: 'Chép khoá bí mật' }));
    await user.click(within(box).getByRole('button', { name: 'Chép đường dẫn' }));
    await waitFor(() => expect(written).toEqual(['khoa-bi-mat-43-ky-tu', address]));
    expect(within(box).getAllByText('Đã chép')).toHaveLength(2);
  });
});

describe('Webhook on a phone (v0.1.29)', () => {
  it('says so when the search finds nothing', async () => {
    asPhone();
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <PhoneScreen title="Webhook">
          <WebhooksPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('button', { name: /^Cảnh báo Grafana/ })).toBeInTheDocument();
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: /^Tìm/ }));
    await user.keyboard('không có');
    expect(await screen.findByText('Không có webhook nào khớp.')).toBeInTheDocument();
  });
});
