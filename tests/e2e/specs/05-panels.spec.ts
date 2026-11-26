// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, openEnglish, watchErrors } from './helpers';

test('learning page: memories, proposals and status tabs', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Self-learning');
  await expect(page.getByText('Nothing learned yet.')).toBeVisible();
  await expectAccessibleBasics(page);
  await page.getByRole('button', { name: 'Improvement proposals' }).click();
  await expect(page.getByText('No proposals yet.')).toBeVisible();
  await page.getByRole('button', { name: 'Status' }).click();
  await expectAccessibleBasics(page);
  await goTo(page, 'Overview');
  done();
});

test('tools, MCP connections and channels have their own screens', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Chat');
  const chat = page.getByRole('region', { name: 'Chat' });
  await expect(chat.getByRole('button', { name: 'Tools', exact: true })).toHaveCount(0);
  // Tool calls in chat are off on the server, so the chat panel has no Tools section.
  await expect(
    page.getByRole('complementary', { name: 'About this chat' }).getByRole('link', { name: 'Manage tools' }),
  ).toHaveCount(0);
  await goTo(page, 'Tools');
  await expect(page.getByRole('tab', { name: /Tools/ })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('switch', { name: 'Enable web_fetch' })).toBeVisible();
  await expectAccessibleBasics(page);
  await page.getByRole('tab', { name: /Plugins/ }).click();
  await expect(page.getByRole('button', { name: 'Rescan' })).toBeVisible();
  await expectAccessibleBasics(page);
  await goTo(page, 'MCP connections');
  await expect(page.getByRole('heading', { name: 'Official server catalog' })).toBeVisible();
  // A read-only catalog server is added in one step (no token, no TOTP); nothing is contacted
  // until "Connect" is pressed.
  const learn = page.getByRole('listitem').filter({ hasText: 'Microsoft Learn' }).last();
  await learn.getByRole('button', { name: 'Add' }).click();
  await page.getByRole('form', { name: 'Add Microsoft Learn' }).getByRole('button', { name: 'Add' }).click();
  const mine = page.getByRole('region', { name: /Your connections/ });
  await expect(mine.getByText('Microsoft Learn')).toBeVisible();
  await expect(mine.getByText('Default: Read only')).toBeVisible();
  await expectAccessibleBasics(page);
  await mine.getByRole('button', { name: 'Delete Microsoft Learn' }).click();
  await mine.getByRole('group').getByRole('button', { name: 'Delete' }).click();
  await expect(mine.getByText('No connections yet', { exact: false })).toBeVisible();
  await goTo(page, 'Messaging channels');
  await expect(page.getByRole('heading', { name: 'Messaging channels' }).first()).toBeVisible();
  // One tab per channel (layout like ma_nguon-mau, 26/11).
  await expect(page.getByRole('tab', { name: 'Telegram' })).toHaveAttribute('aria-selected', 'true');
  const telegram = page.getByRole('tabpanel');
  await expect(telegram.getByText('not set up')).toBeVisible();
  await expect(telegram.getByRole('switch', { name: 'Turn Telegram on or off' })).toBeDisabled();
  // A token is write-only and needs a TOTP code: the form never sends it without one.
  await telegram.getByLabel('Bot token').fill('123:fake-token');
  await telegram.getByRole('button', { name: 'Save and turn on' }).click();
  await expect(telegram.getByRole('form', { name: 'Confirm with a TOTP code' })).toBeVisible();
  await expectAccessibleBasics(page);
  await telegram.getByRole('button', { name: 'Cancel' }).click();
  await page.getByRole('tab', { name: 'Messenger' }).click();
  await expect(page.getByRole('tabpanel').getByRole('heading', { name: 'Messenger' })).toBeVisible();
  await page.getByRole('tab', { name: 'Zalo cá nhân' }).click();
  await expect(page.getByRole('tabpanel').getByText('not deployed', { exact: true })).toBeVisible();
  done();
});
