// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, openEnglish, watchErrors } from './helpers';

test('learning page: memories, proposals and status tabs', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await page.getByRole('button', { name: 'Learning and improvement' }).click();
  await expect(page.getByRole('heading', { name: 'Self-learning' })).toBeVisible();
  await expect(page.getByText('Nothing learned yet.')).toBeVisible();
  await expectAccessibleBasics(page);
  await page.getByRole('button', { name: 'Improvement proposals' }).click();
  await expect(page.getByText('No proposals yet.')).toBeVisible();
  await page.getByRole('button', { name: 'Status' }).click();
  await expectAccessibleBasics(page);
  await page.getByRole('button', { name: 'Back to home' }).click();
  done();
});

test('tools and channels panels open from the chat toolbar', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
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
