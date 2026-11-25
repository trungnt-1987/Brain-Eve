// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, type Page, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, openEnglish } from './helpers';

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, 'page must not scroll sideways on a phone').toBeLessThanOrEqual(1);
}

test('phone layout: every screen fits the drawer navigation and the screen width', async ({ page }) => {
  await openEnglish(page);
  await noHorizontalScroll(page);
  await expectAccessibleBasics(page);
  for (const screen of ['Reminders', 'Tasks', 'Chat', 'Second Brain', 'Self-learning', 'Projects', 'Account']) {
    await goTo(page, screen);
    await noHorizontalScroll(page);
  }
  await page.getByRole('banner').getByRole('link', { name: /^Notifications/ }).click();
  await noHorizontalScroll(page);
});
