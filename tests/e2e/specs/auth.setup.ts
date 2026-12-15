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
  // The button stays on (UI-022, v0.1.9): pressed with nothing typed, the form names what is
  // missing and puts the cursor in that field.
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(page.getByRole('alert')).toHaveText('Nhập tên đăng nhập.');
  await expect(page.getByLabel('Tên đăng nhập')).toBeFocused();
  await page.getByLabel('Tên đăng nhập').fill(username);
  await page.getByLabel('Mật khẩu').fill(PASSWORD);
  // Two-factor sign-in is on for this owner: the code box shows only after a right password
  // (v0.0.3 Đợt 5, 5B).
  await expect(page.getByLabel(/Mã xác thực/)).toHaveCount(0);
  await submit.click();
  await page.getByLabel(/Mã xác thực/).fill(wrongTotp(totp_secret));
  await submit.click();
  await expect(page.getByRole('alert')).toBeVisible();
  // The form clears secrets after a failure and starts again from the password.
  await expect(page.getByLabel('Mật khẩu')).toHaveValue('');
  await expect(page.getByLabel(/Mã xác thực/)).toHaveCount(0);

  await page.getByLabel('Mật khẩu').fill(PASSWORD);
  await submit.click();
  await page.getByLabel(/Mã xác thực/).fill(totp(totp_secret));
  await submit.click();
  // First sign-in: the welcome box (name, main Model, time zone) can be skipped.
  const welcome = page.getByRole('dialog', { name: 'Chào mừng đến với Eve' });
  await expect(welcome).toBeVisible();
  await welcome.getByRole('button', { name: 'Bỏ qua' }).last().click();
  await expect(welcome).toHaveCount(0);
  await expect(page.getByRole('heading', { name: /^Chào buổi (sáng|chiều|tối), /i })).toBeVisible();

  const cookies = await page.context().cookies();
  const session = cookies.find((c) => c.httpOnly);
  expect(session, 'session cookie must be HttpOnly').toBeTruthy();
  expect(session?.sameSite).toBe('Strict');
  await page.context().storageState({ path: '.e2e/owner-state.json' });
});
