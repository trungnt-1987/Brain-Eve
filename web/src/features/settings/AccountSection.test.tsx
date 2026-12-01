// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch, SESSION } from '../../test-utils';
import { AccountSection } from './AccountSection';

let fetchMock: ReturnType<typeof routedFetch>;
const onSessionChange = vi.fn();

beforeEach(async () => {
  fetchMock = routedFetch({
    'PUT /api/auth/preferences': (init) =>
      jsonResponse(200, { ...SESSION, lock_minutes: (JSON.parse(String(init?.body)) as { lock_minutes: number }).lock_minutes }),
    'PUT /api/auth/pin': () => jsonResponse(204, null),
    'POST /api/auth/pin/remove': () => jsonResponse(204, null),
    'GET /api/auth/session': () => jsonResponse(200, { ...SESSION, pin_set: true, pin_unlock: true }),
  });
  vi.stubGlobal('fetch', fetchMock.fn);
  setCsrfToken('tok');
  onSessionChange.mockReset();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderPage(session = SESSION) {
  return render(<AccountSection session={session} onSignOut={vi.fn()} onLock={vi.fn()} onSessionChange={onSessionChange} />);
}

describe('AccountSection', () => {
  it('saves the auto-lock time on the server', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.selectOptions(screen.getByRole('combobox', { name: 'Khoá sau' }), '30');
    expect(await screen.findByRole('status')).toHaveTextContent('Đã lưu.');
    expect(onSessionChange).toHaveBeenCalledWith(expect.objectContaining({ lock_minutes: 30 }));
    const call = fetchMock.fn.mock.calls.find(([url]) => url === '/api/auth/preferences');
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ lock_minutes: 30 });
  });

  it('sets a PIN with a TOTP code and checks the two entries match', async () => {
    const user = userEvent.setup();
    renderPage();
    expect(screen.getByText('Chưa đặt PIN.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Đặt PIN' }));
    await user.type(screen.getByLabelText('PIN mới (6 số)'), '482916');
    await user.type(screen.getByLabelText('Nhập lại PIN'), '482917');
    await user.type(screen.getByLabelText('Mã xác thực 2 lớp (6 số)'), '123456');
    await user.click(screen.getByRole('button', { name: 'Lưu PIN' }));
    expect(screen.getByRole('alert')).toHaveTextContent('không khớp');
    expect(fetchMock.fn.mock.calls.some(([url]) => url === '/api/auth/pin')).toBe(false);

    await user.clear(screen.getByLabelText('Nhập lại PIN'));
    await user.type(screen.getByLabelText('Nhập lại PIN'), '482916');
    await user.click(screen.getByRole('button', { name: 'Lưu PIN' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã lưu PIN.');
    const call = fetchMock.fn.mock.calls.find(([url]) => url === '/api/auth/pin');
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ pin: '482916', totp: '123456' });
    expect(onSessionChange).toHaveBeenCalledWith(expect.objectContaining({ pin_set: true }));
  });

  it('explains a weak PIN', async () => {
    fetchMock.queue('PUT /api/auth/pin', jsonResponse(400, { error: { code: 'weak_pin', message: 'x' } }));
    const user = userEvent.setup();
    renderPage();
    await user.click(screen.getByRole('button', { name: 'Đặt PIN' }));
    await user.type(screen.getByLabelText('PIN mới (6 số)'), '123456');
    await user.type(screen.getByLabelText('Nhập lại PIN'), '123456');
    await user.type(screen.getByLabelText('Mã xác thực 2 lớp (6 số)'), '123456');
    await user.click(screen.getByRole('button', { name: 'Lưu PIN' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('không dễ đoán');
  });

  it('removes the PIN with a TOTP code', async () => {
    const user = userEvent.setup();
    renderPage({ ...SESSION, pin_set: true, pin_unlock: true });
    expect(screen.getByText('Đã đặt PIN.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Tắt PIN' }));
    await user.type(screen.getByLabelText('Mã xác thực 2 lớp (6 số)'), '654321');
    await user.click(screen.getByRole('button', { name: 'Tắt PIN' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã tắt PIN.');
  });
});
