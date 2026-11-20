// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { expect, type Page, test } from '@playwright/test';

import { expectAccessibleBasics, openEnglish } from './helpers';

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, 'page must not scroll sideways on a phone').toBeLessThanOrEqual(1);
}

test('phone layout: home, chat, brain and learning fit the screen', async ({ page }) => {
  await openEnglish(page);
  await noHorizontalScroll(page);
  await expectAccessibleBasics(page);
  for (const tab of ['Reminders', 'Kanban', 'Inbox', 'Chat']) {
    await page.getByRole('tab', { name: new RegExp(tab) }).click();
    await noHorizontalScroll(page);
  }
  await page.getByRole('button', { name: 'Open Second Brain' }).click();
  await noHorizontalScroll(page);
  await page.getByRole('button', { name: 'Back to home' }).click();
  await page.getByRole('button', { name: 'Learning and improvement' }).click();
  await noHorizontalScroll(page);
});
