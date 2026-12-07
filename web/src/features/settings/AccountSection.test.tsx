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

vi.mock('./avatarImage', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./avatarImage')>()),
  toAvatarPng: vi.fn(async () => new Blob(['png'], { type: 'image/png' })),
}));

let fetchMock: ReturnType<typeof routedFetch>;
const onSessionChange = vi.fn();

beforeEach(async () => {
  fetchMock = routedFetch({
    'PUT /api/auth/preferences': (init) =>
      jsonResponse(200, { ...SESSION, lock_minutes: (JSON.parse(String(init?.body)) as { lock_minutes: number }).lock_minutes }),
    'PUT /api/auth/pin': () => jsonResponse(204, null),
    'POST /api/auth/pin/remove': () => jsonResponse(204, null),
    'GET /api/auth/session': () => jsonResponse(200, { ...SESSION, pin_set: true, pin_unlock: true }),
    'PUT /api/auth/profile': (init) =>
      jsonResponse(200, { ...SESSION, display_name: (JSON.parse(String(init?.body)) as { display_name: string }).display_name }),
    'PUT /api/auth/avatar': () => jsonResponse(200, { ...SESSION, avatar_url: '/api/auth/avatar/u1-0123456789abcdef.png' }),
    'DELETE /api/auth/avatar': () => jsonResponse(200, { ...SESSION, avatar_url: null }),
    'GET /api/auth/about': () => jsonResponse(200, { about: '', max: 4000 }),
    'PUT /api/auth/about': (init) =>
      jsonResponse(200, { about: (JSON.parse(String(init?.body)) as { about: string }).about.trim(), max: 4000 }),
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

  it('turns auto-lock off with the switch and back on at 15 minutes (M12, owner 03/12)', async () => {
    const user = userEvent.setup();
    const view = renderPage({ ...SESSION, lock_minutes: 10 });
    const toggle = screen.getByRole('switch', { name: 'Tự động khoá' });
    expect(toggle).toBeChecked();
    await user.click(toggle);
    expect(await screen.findByRole('status')).toHaveTextContent('Đã tắt tự động khoá.');
    const bodies = () =>
      fetchMock.fn.mock.calls
        .filter(([url]) => url === '/api/auth/preferences')
        .map(([, init]) => JSON.parse(String(init?.body)) as { lock_minutes: number });
    // No TOTP code and no warning line (keep/remove B5 and G7: dropped).
    expect(bodies().at(-1)).toEqual({ lock_minutes: 0 });
    // The parent hands the new session back: re-render it switched off.
    view.rerender(<AccountSection session={{ ...SESSION, lock_minutes: 0 }} onSignOut={vi.fn()} onSessionChange={onSessionChange} />);
    expect(screen.queryByText(/không tự khoá khi bạn rời máy/)).toBeNull();
    for (const radio of within(screen.getByRole('radiogroup', { name: 'Khoá sau' })).getAllByRole('radio')) {
      expect(radio).toBeDisabled();
    }
    await user.click(screen.getByRole('switch', { name: 'Tự động khoá' }));
    await waitFor(() => expect(bodies().at(-1)).toEqual({ lock_minutes: 15 }));
  });

  it('has no "Khoá ngay" and opens "Đổi mật khẩu" from the account card (M12)', () => {
    renderPage();
    expect(screen.queryByRole('button', { name: 'Khoá ngay' })).toBeNull();
    const card = screen.getByText('trung').closest('.acct-card') as HTMLElement;
    expect(within(card).getByRole('button', { name: 'Đổi mật khẩu' })).toBeInTheDocument();
  });

  it('shows no role line and puts "Sửa thông tin" before "Đổi mật khẩu" (M12 D2-31)', () => {
    renderPage();
    expect(screen.queryByText('Chủ sở hữu')).toBeNull();
    const card = screen.getByText('trung').closest('.acct-card') as HTMLElement;
    const names = within(card.querySelector('.acct-card-actions') as HTMLElement)
      .getAllByRole('button')
      .map((b) => b.textContent);
    expect(names).toEqual(['Sửa thông tin', 'Đổi mật khẩu', 'Đăng xuất']);
  });

  it('opens the profile menu from the name and changes or removes the picture (M12 D2-31)', async () => {
    const user = userEvent.setup();
    const view = renderPage();
    const who = screen.getByRole('button', { name: /trung/ });
    expect(who).toHaveAttribute('aria-haspopup', 'menu');
    await user.click(who);
    const menu = screen.getByRole('menu');
    expect(within(menu).getAllByRole('menuitem').map((b) => b.textContent)).toEqual(['Thay ảnh đại diện', 'Sửa tên hiển thị']);
    await user.click(within(menu).getByRole('menuitem', { name: 'Thay ảnh đại diện' }));
    await user.upload(screen.getByTestId('avatar-picker'), new File(['x'], 'me.jpg', { type: 'image/jpeg' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã thay ảnh đại diện.');
    const put = fetchMock.fn.mock.calls.find(([url]) => url === '/api/auth/avatar');
    expect((put?.[1]?.headers as Record<string, string>)['Content-Type']).toBe('image/png');
    expect((put?.[1]?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
    const next = onSessionChange.mock.calls.at(-1)?.[0];
    expect(next).toEqual(expect.objectContaining({ avatar_url: '/api/auth/avatar/u1-0123456789abcdef.png' }));
    view.rerender(<AccountSection session={next} onSignOut={vi.fn()} onSessionChange={onSessionChange} />);
    expect(document.querySelector('.acct-card img')).toHaveAttribute('src', '/api/auth/avatar/u1-0123456789abcdef.png');
    await user.click(screen.getByRole('button', { name: /trung/ }));
    await user.click(screen.getByRole('menuitem', { name: 'Bỏ ảnh đại diện' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã bỏ ảnh đại diện.');
    expect(onSessionChange).toHaveBeenLastCalledWith(expect.objectContaining({ avatar_url: null }));
  });

  it('saves the user profile every Brain reads (v0.0.3 Đợt 5, H16)', async () => {
    const user = userEvent.setup();
    renderPage();
    const box = await screen.findByRole('textbox', { name: 'Hồ sơ người dùng' });
    await waitFor(() => expect(box).toBeEnabled());
    const save = screen.getByRole('button', { name: 'Lưu hồ sơ' });
    expect(save).toBeDisabled();
    await user.type(box, 'Trả lời ngắn gọn.');
    await user.click(save);
    const call = await waitFor(() => {
      const found = fetchMock.fn.mock.calls.find(([url, init]) => url === '/api/auth/about' && init?.method === 'PUT');
      expect(found).toBeTruthy();
      return found;
    });
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ about: 'Trả lời ngắn gọn.' });
    expect(await screen.findByText('17/4000 ký tự')).toBeInTheDocument();
  });

  it('edits the display name in the "Sửa thông tin" dialog (M12 D2-31)', async () => {
    const user = userEvent.setup();
    const view = renderPage();
    await user.click(screen.getByRole('button', { name: 'Sửa thông tin' }));
    const dialog = screen.getByRole('dialog', { name: 'Sửa thông tin' });
    const field = within(dialog).getByLabelText('Tên hiển thị');
    expect(field).toHaveAttribute('placeholder', 'trung');
    await user.type(field, '  Ngô Thành Trung ');
    await user.click(within(dialog).getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã lưu thông tin.');
    const call = fetchMock.fn.mock.calls.find(([url]) => url === '/api/auth/profile');
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({ display_name: 'Ngô Thành Trung' });
    expect(screen.queryByRole('dialog')).toBeNull();
    view.rerender(
      <AccountSection session={{ ...SESSION, display_name: 'Ngô Thành Trung' }} onSignOut={vi.fn()} onSessionChange={onSessionChange} />,
    );
    // The display name leads; the sign-in name stays under it.
    const who = screen.getByRole('button', { name: /Ngô Thành Trung/ });
    expect(within(who).getByText('trung')).toBeInTheDocument();
  });

  it('sets a PIN with a TOTP code and checks the two entries match', async () => {
    const user = userEvent.setup();
    renderPage();
    expect(screen.getByText('Chưa đặt PIN.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Đặt PIN' }));
    await user.type(screen.getByLabelText('PIN mới (6 số)'), '482916');
    await user.type(screen.getByLabelText('Nhập lại PIN'), '482917');
    await user.type(screen.getByLabelText('Mã xác thực (6 số)'), '123456');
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
    await user.type(screen.getByLabelText('Mã xác thực (6 số)'), '123456');
    await user.click(screen.getByRole('button', { name: 'Lưu PIN' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('không dễ đoán');
  });

  it('removes the PIN at once, without a code (M12, owner 03/12)', async () => {
    const user = userEvent.setup();
    renderPage({ ...SESSION, pin_set: true, pin_unlock: true });
    expect(screen.getByText('Đã đặt PIN.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Tắt PIN' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã tắt PIN.');
    expect(screen.queryByLabelText('Mã xác thực (6 số)')).toBeNull();
  });
});
