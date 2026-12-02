// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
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
  window.localStorage.clear();
  onSessionChange.mockReset();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderPage(session = SESSION) {
  return render(<AccountSection session={session} onSignOut={vi.fn()} onSessionChange={onSessionChange} />);
}

describe('AccountSection', () => {
  it('saves the auto-lock time on the server', async () => {
    const user = userEvent.setup();
    renderPage();
    const times = screen.getByRole('radiogroup', { name: 'Khoá sau' });
    expect(within(times).getAllByRole('radio')).toHaveLength(5);
    await user.click(within(times).getByRole('radio', { name: '30 phút' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã lưu.');
    expect(onSessionChange).toHaveBeenCalledWith(expect.objectContaining({ lock_minutes: 30 }));
    const call = fetchMock.fn.mock.calls.find(([url]) => url === '/api/auth/preferences');
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ lock_minutes: 30 });
  });

  it('turns auto-lock off with the switch and a TOTP code, and brings the last time back when on (M12)', async () => {
    const user = userEvent.setup();
    const view = renderPage({ ...SESSION, lock_minutes: 10 });
    const toggle = screen.getByRole('switch', { name: 'Tự động khoá' });
    expect(toggle).toBeChecked();
    await user.click(toggle);
    const bodies = () =>
      fetchMock.fn.mock.calls
        .filter(([url]) => url === '/api/auth/preferences')
        .map(([, init]) => JSON.parse(String(init?.body)) as { lock_minutes: number });
    // Nothing is saved until a TOTP code is entered (security review).
    expect(bodies()).toHaveLength(0);
    const confirm = screen.getByRole('button', { name: 'Tắt tự động khoá' });
    expect(confirm).toBeDisabled();
    await user.type(screen.getByLabelText('Nhập mã xác thực 2 lớp để tắt tự động khoá.'), '123456');
    await user.click(confirm);
    expect(await screen.findByRole('status')).toHaveTextContent('Đã tắt tự động khoá.');
    expect(bodies().at(-1)).toEqual({ lock_minutes: 0, totp: '123456' });
    // The parent hands the new session back: re-render it switched off.
    view.rerender(<AccountSection session={{ ...SESSION, lock_minutes: 0 }} onSignOut={vi.fn()} onSessionChange={onSessionChange} />);
    expect(screen.getByText(/không tự khoá khi anh rời máy/)).toBeInTheDocument();
    for (const radio of within(screen.getByRole('radiogroup', { name: 'Khoá sau' })).getAllByRole('radio')) {
      expect(radio).toBeDisabled();
    }
    await user.click(screen.getByRole('switch', { name: 'Tự động khoá' }));
    await waitFor(() => expect(bodies().at(-1)).toEqual({ lock_minutes: 10 }));
  });

  it('cancels switching off without saving anything (M12)', async () => {
    const user = userEvent.setup();
    renderPage({ ...SESSION, lock_minutes: 10 });
    await user.click(screen.getByRole('switch', { name: 'Tự động khoá' }));
    await user.click(screen.getByRole('button', { name: 'Huỷ' }));
    expect(screen.getByRole('switch', { name: 'Tự động khoá' })).toBeChecked();
    expect(fetchMock.fn.mock.calls.some(([url]) => url === '/api/auth/preferences')).toBe(false);
  });

  it('hides the off switch when the server keeps auto-lock on (M12)', () => {
    renderPage({ ...SESSION, allow_no_lock: false });
    expect(screen.queryByRole('switch', { name: 'Tự động khoá' })).toBeNull();
    expect(screen.getByText(/EVE_SESSION_ALLOW_NO_LOCK=false/)).toBeInTheDocument();
  });

  it('has no "Khoá ngay" and opens "Đổi mật khẩu" from the account card (M12)', () => {
    renderPage();
    expect(screen.queryByRole('button', { name: 'Khoá ngay' })).toBeNull();
    const card = screen.getByText('trung').closest('.acct-card') as HTMLElement;
    expect(within(card).getByRole('button', { name: 'Đổi mật khẩu' })).toBeInTheDocument();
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
