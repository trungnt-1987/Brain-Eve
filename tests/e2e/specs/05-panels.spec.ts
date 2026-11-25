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

test('tools and channels panels open from the chat toolbar', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Chat');
  const chat = page.getByRole('region', { name: 'Chat' });
  await chat.getByRole('button', { name: 'Tools', exact: true }).click();
  await expect(page.getByRole('heading', { name: /Tools/ }).first()).toBeVisible();
  await expectAccessibleBasics(page);
  await chat.getByRole('button', { name: 'Channels', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Messaging channels' }).first()).toBeVisible();
  for (const label of ['Telegram', 'Messenger']) {
    await expect(page.getByText(label).first()).toBeVisible();
  }
  await expectAccessibleBasics(page);
  done();
});
