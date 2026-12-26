// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { jsonResponse } from '../test-utils';
import { LoginPage } from './LoginPage';

const fetchMock = vi.fn<typeof fetch>();

beforeEach(async () => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  await i18n.changeLanguage('vi');
});
afterEach(() => vi.unstubAllGlobals());

it('asks only for the code again after a wrong 6-digit code (QA1-02)', async () => {
  const user = userEvent.setup();
  render(<LoginPage onSignedIn={() => undefined} />);
  await user.type(screen.getByLabelText('Tên đăng nhập'), 'chu.eve');
  await user.type(screen.getByLabelText('Mật khẩu'), 'mây trắng bay qua đồi chè 7');
  fetchMock.mockResolvedValueOnce(jsonResponse(401, { error: { code: 'totp_required', message: 'x' } }));
  await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
  await user.type(await screen.findByLabelText(/Mã xác thực/), '123456');
  fetchMock.mockResolvedValueOnce(jsonResponse(401, { error: { code: 'unauthenticated', message: 'x' } }));
  await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Sai tên đăng nhập');
  expect(screen.getByLabelText('Mật khẩu')).toHaveValue('mây trắng bay qua đồi chè 7');
  expect(screen.getByLabelText(/Mã xác thực/)).toHaveValue('');
  expect(screen.getByLabelText(/Mã xác thực/)).toHaveFocus();
  // A locked account starts over.
  await user.type(screen.getByLabelText(/Mã xác thực/), '654321');
  fetchMock.mockResolvedValueOnce(jsonResponse(423, { error: { code: 'account_locked', message: 'x' } }));
  await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
  await screen.findByRole('alert');
  expect(screen.queryByLabelText(/Mã xác thực/)).toBeNull();
  expect(screen.getByLabelText('Mật khẩu')).toHaveValue('');
});
