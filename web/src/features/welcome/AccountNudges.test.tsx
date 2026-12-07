// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch, SESSION } from '../../test-utils';
import { AccountNudges } from './AccountNudges';

let fetchMock: ReturnType<typeof routedFetch>;
const PAGE = {
  order: ['claude', 'chatgpt'],
  main: 'claude',
  cards: [
    { id: 'claude', label: 'Claude', connected: true },
    { id: 'chatgpt', label: 'ChatGPT', connected: true },
    { id: 'gemini', label: 'Gemini', connected: false },
  ],
};

beforeEach(async () => {
  fetchMock = routedFetch({
    'GET /api/models/page': () => jsonResponse(200, PAGE),
    'PUT /api/models/order': () => jsonResponse(200, PAGE),
    'PUT /api/auth/profile': () => jsonResponse(200, SESSION),
    'POST /api/auth/welcome/done': () => jsonResponse(200, { ...SESSION, welcome: false }),
    'POST /api/auth/2fa/later': () => jsonResponse(200, { ...SESSION, two_factor_reminder: false }),
  });
  vi.stubGlobal('fetch', fetchMock.fn);
  setCsrfToken('tok');
  sessionStorage.clear();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function called(method: string, path: string) {
  return fetchMock.fn.mock.calls.filter(([url, init]) => String(url).endsWith(path) && (init?.method ?? 'GET') === method);
}

describe('AccountNudges', () => {
  it('shows the welcome box once and saves name, main Model and time zone', async () => {
    const onSessionChange = vi.fn();
    render(
      <MemoryRouter>
        <AccountNudges session={{ ...SESSION, welcome: true }} onSessionChange={onSessionChange} />
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    expect(await screen.findByRole('dialog', { name: 'Chào mừng đến với Eve' })).toBeInTheDocument();
    await user.type(screen.getByLabelText('Tên hiển thị'), 'Chủ máy');
    await waitFor(() => expect(screen.getByLabelText('Model chính')).toBeInTheDocument());
    expect(screen.queryByRole('option', { name: 'Gemini' })).not.toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Model chính'), 'chatgpt');
    await user.click(screen.getByRole('button', { name: 'Lưu và bắt đầu' }));
    await waitFor(() => expect(onSessionChange).toHaveBeenCalledWith(expect.objectContaining({ welcome: false })));
    expect(JSON.parse(String(called('PUT', '/api/models/order')[0]?.[1]?.body))).toEqual({ ids: ['chatgpt', 'claude'] });
    expect(called('PATCH', '/api/auth/display')).toHaveLength(1);
  });

  it('skips the welcome box without saving anything', async () => {
    const onSessionChange = vi.fn();
    render(
      <MemoryRouter>
        <AccountNudges session={{ ...SESSION, welcome: true }} onSessionChange={onSessionChange} />
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole('button', { name: 'Bỏ qua' }))[0] as HTMLElement);
    await waitFor(() => expect(called('POST', '/api/auth/welcome/done')).toHaveLength(1));
    expect(called('PUT', '/api/auth/profile')).toHaveLength(0);
    expect(called('PATCH', '/api/auth/display')).toHaveLength(0);
  });

  it('reminds to turn two-factor on, and "Để sau" tells the server', async () => {
    const onSessionChange = vi.fn();
    render(
      <MemoryRouter>
        <AccountNudges session={{ ...SESSION, two_factor_reminder: true }} onSessionChange={onSessionChange} />
      </MemoryRouter>,
    );
    expect(screen.getByRole('link', { name: 'Bật ngay' })).toHaveAttribute('href', '/settings/account');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Để sau' }));
    await waitFor(() => expect(onSessionChange).toHaveBeenCalled());
    expect(called('POST', '/api/auth/2fa/later')).toHaveLength(1);
  });
});
