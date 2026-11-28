// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, type Page, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, goToSettings, openEnglish } from './helpers';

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
  for (const screen of ['Tasks', 'Webhooks', 'Chat', 'Second Brain', 'Self-learning', 'Projects']) {
    await goTo(page, screen);
    await noHorizontalScroll(page);
  }
  // Settings lists its sections first on a phone, then shows one with a way back (PR9, S1).
  for (const section of ['Display', 'Account and security', 'Keyboard shortcuts', 'About']) {
    await goToSettings(page, section);
    await expect(page.getByRole('navigation', { name: 'Settings sections' })).toBeHidden();
    await noHorizontalScroll(page);
    await expectAccessibleBasics(page);
    await page.getByRole('link', { name: 'Settings', exact: true }).last().click();
    await expect(page.getByRole('navigation', { name: 'Settings sections' })).toBeVisible();
  }
  // The bell box covers the phone screen (round 11, T1); the full page is one link away.
  await page.getByRole('banner').getByRole('button', { name: /^Notifications/ }).click();
  const box = page.getByRole('dialog', { name: 'Notifications' });
  const size = await box.boundingBox();
  const viewport = page.viewportSize();
  expect(size && viewport && Math.round(size.width)).toBe(viewport?.width);
  await expectAccessibleBasics(page);
  await box.getByRole('link', { name: 'Open the Notifications page' }).click();
  await noHorizontalScroll(page);
  await goToSettings(page, 'Notifications');
  await expect(page.getByRole('switch', { name: 'Phone for Job results' })).toBeVisible();
  await noHorizontalScroll(page);
});

test('phone layout: Tasks opens as a list, the drawer takes the screen, "Eve does" fits', async ({ page }) => {
  await openEnglish(page);
  await goTo(page, 'Tasks');
  await expect(page.getByRole('button', { name: 'List', exact: true })).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('textbox', { name: 'Add a task…' }).fill('Phone card');
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await page.getByRole('button', { name: 'Open task Phone card' }).click();
  const drawer = page.getByRole('complementary', { name: 'Task details' });
  const box = await drawer.boundingBox();
  const viewport = page.viewportSize();
  expect(box && viewport && Math.round(box.width)).toBe(viewport?.width);
  await noHorizontalScroll(page);
  await expectAccessibleBasics(page);
  const deleted = page.waitForResponse((r) => r.request().method() === 'DELETE', { timeout: 15_000 });
  await drawer.getByRole('button', { name: 'Delete task' }).click();
  expect((await deleted).status()).toBe(204);
  await page.getByRole('tab', { name: 'Eve does' }).click();
  await page.getByRole('button', { name: 'New job for Eve' }).click();
  await noHorizontalScroll(page);
  await expectAccessibleBasics(page);
});
