// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test as setup } from '@playwright/test';

import { owner, PASSWORD, totp, wrongTotp } from './helpers';

setup('login: wrong code is refused, then owner signs in with password + TOTP', async ({
  page,
}) => {
  const { username, totp_secret } = owner();
  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('lang', 'vi');
  await expect(page.getByRole('heading', { name: 'Đăng nhập' })).toBeVisible();

  const submit = page.getByRole('button', { name: 'Đăng nhập' });
  await expect(submit).toBeDisabled();
  await page.getByLabel('Tên đăng nhập').fill(username);
  await page.getByLabel('Mật khẩu').fill(PASSWORD);
  await page.getByLabel(/Mã xác thực/).fill(wrongTotp(totp_secret));
  await submit.click();
  await expect(page.getByRole('alert')).toBeVisible();
  // The form clears secrets after a failure.
  await expect(page.getByLabel('Mật khẩu')).toHaveValue('');

  await page.getByLabel('Mật khẩu').fill(PASSWORD);
  await page.getByLabel(/Mã xác thực/).fill(totp(totp_secret));
  await submit.click();
  await expect(page.getByRole('heading', { name: /^Chào buổi (sáng|chiều|tối), anh /i })).toBeVisible();

  const cookies = await page.context().cookies();
  const session = cookies.find((c) => c.httpOnly);
  expect(session, 'session cookie must be HttpOnly').toBeTruthy();
  expect(session?.sameSite).toBe('Strict');
  await page.context().storageState({ path: '.e2e/owner-state.json' });
});
