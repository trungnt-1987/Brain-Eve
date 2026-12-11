// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { jsonResponse } from '../test-utils';
import { LoginPage } from './LoginPage';

const fetchMock = vi.fn<typeof fetch>();

beforeEach(async () => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function open() {
  const user = userEvent.setup();
  render(<LoginPage onSignedIn={() => undefined} />);
  await user.click(screen.getByRole('button', { name: 'Quên mật khẩu?' }));
  return user;
}

async function fill(user: ReturnType<typeof userEvent.setup>, again = 'mây trắng bay qua đồi chè 7') {
  await user.type(screen.getByLabelText('Tên đăng nhập'), 'trung');
  await user.type(screen.getByLabelText('Mã khôi phục'), 'ABCD-EFGH-IJ');
  await user.type(screen.getByLabelText('Mật khẩu mới (từ 12 ký tự)'), 'mây trắng bay qua đồi chè 7');
  await user.type(screen.getByLabelText('Nhập lại mật khẩu mới'), again);
}

describe('ForgotPassword', () => {
  it('sets a new password with a recovery code and goes back to sign in', async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    const user = await open();
    expect(screen.getByText(/eve owner reset-password/)).toBeInTheDocument(); // no codes left: the command
    await fill(user);
    await user.click(screen.getByRole('button', { name: 'Đặt mật khẩu mới' }));
    expect(await screen.findByText(/Đã đặt mật khẩu mới/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Đăng nhập' })).toBeInTheDocument();
    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(String(url)).toBe('/api/auth/password/recover');
    expect(JSON.parse(String(init?.body))).toEqual({
      username: 'trung',
      recovery_code: 'ABCD-EFGH-IJ',
      new_password: 'mây trắng bay qua đồi chè 7',
    });
  });

  it('does not send two different passwords', async () => {
    const user = await open();
    await fill(user, 'khác hẳn mật khẩu kia 9');
    await user.click(screen.getByRole('button', { name: 'Đặt mật khẩu mới' }));
    expect(await screen.findByText('Hai mật khẩu mới chưa giống nhau.')).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('gives one answer for a wrong name or code, and words a weak password', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(400, { error: { code: 'recovery_invalid', message: 'x' } }),
    );
    const user = await open();
    await fill(user);
    await user.click(screen.getByRole('button', { name: 'Đặt mật khẩu mới' }));
    expect(await screen.findByText('Tên đăng nhập hoặc mã khôi phục không đúng.')).toBeInTheDocument();
    fetchMock.mockResolvedValueOnce(
      jsonResponse(422, { error: { code: 'weak_password', message: 'x', details: { reason: 'common' } } }),
    );
    await user.type(screen.getByLabelText('Mã khôi phục'), 'ABCD-EFGH-IJ');
    await user.click(screen.getByRole('button', { name: 'Đặt mật khẩu mới' }));
    expect(await screen.findByText(/quá phổ biến/)).toBeInTheDocument();
  });

  it('can go back to the sign-in form', async () => {
    const user = await open();
    await user.click(screen.getByRole('button', { name: 'Quay lại đăng nhập' }));
    expect(screen.getByRole('heading', { name: 'Đăng nhập' })).toBeInTheDocument();
  });
});
