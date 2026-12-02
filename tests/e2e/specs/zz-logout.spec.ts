// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { goToSettings, openEnglish, owner, PASSWORD, totp } from './helpers';

// Runs just before sign-out: it locks the shared session, so it must come after the other specs.
test('lock: the server refuses a locked session until the PIN or password opens it', async ({ page }) => {
  test.setTimeout(90_000);
  const { totp_secret } = owner();
  // The sign-in step may be the current one; the server also accepts the next step.
  const step = Math.floor(Date.now() / 30_000) + 1;
  await openEnglish(page);

  // Set a PIN (needs a fresh two-factor code).
  await goToSettings(page, 'Account and security');
  await page.getByRole('button', { name: 'Set PIN' }).click();
  await page.getByLabel('New PIN (6 digits)').fill('482916');
  await page.getByLabel('Repeat PIN').fill('482916');
  await page.getByLabel('Two-factor code (6 digits)').fill(totp(totp_secret, step));
  await page.getByRole('button', { name: 'Save PIN' }).click();
  await expect(page.getByRole('status').filter({ hasText: 'PIN saved.' })).toBeVisible();

  // Lock from the top bar: the app is gone and the API answers 423.
  await page.getByRole('banner').getByRole('button', { name: 'Lock screen' }).click();
  await expect(page.getByRole('heading', { name: 'Eve is locked' })).toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toHaveCount(0);
  expect((await page.request.get('/api/inbox')).status()).toBe(423);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Eve is locked' })).toBeVisible();

  // A wrong PIN says how many tries are left; the right one opens Eve again.
  await page.getByLabel('6-digit PIN').fill('999999');
  await expect(page.getByRole('alert')).toContainText('Tries left: 4');
  await page.getByLabel('6-digit PIN').fill('482916');
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeVisible();
  expect((await page.request.get('/api/inbox')).status()).toBe(200);

  // Password and code work too, with a code newer than the one used for the PIN.
  while (Math.floor(Date.now() / 30_000) < step) await page.waitForTimeout(1_000);
  await page.getByRole('banner').getByRole('button', { name: 'Lock screen' }).click();
  await page.getByRole('button', { name: 'Use password and code' }).click();
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByLabel(/Two-factor code/).fill(totp(totp_secret, step + 1));
  await page.getByRole('button', { name: 'Unlock' }).click();
  await expect(page.getByRole('navigation', { name: 'Main navigation' })).toBeVisible();
  // Unlocking issues a new session cookie; the next spec starts from it.
  await page.context().storageState({ path: '.e2e/owner-state.json' });
});

test('sign out ends the session on the server, not only in the browser', async ({ page }) => {
  await openEnglish(page);
  const cookies = await page.context().cookies();
  await goToSettings(page, 'Account and security');
  await page.getByRole('main').getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();

  // Replaying the old cookie must not work any more.
  await page.context().addCookies(cookies);
  const res = await page.request.get('/api/auth/session');
  expect(res.status()).toBe(401);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
});
