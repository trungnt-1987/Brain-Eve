// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { goTo, openEnglish } from './helpers';

test('sign out ends the session on the server, not only in the browser', async ({ page }) => {
  await openEnglish(page);
  const cookies = await page.context().cookies();
  await goTo(page, 'Account');
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();

  // Replaying the old cookie must not work any more.
  await page.context().addCookies(cookies);
  const res = await page.request.get('/api/auth/session');
  expect(res.status()).toBe(401);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
});
