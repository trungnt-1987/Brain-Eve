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
  for (const screen of ['Tasks', 'MCP connections', 'Messaging channels', 'Webhooks', 'Chat with Eve', 'Second Brain', 'Self-learning', 'Projects']) {
    await goTo(page, screen);
    await noHorizontalScroll(page);
  }
  // Settings lists its sections first on a phone, then shows one with a way back (PR9, S1).
  for (const section of ['Display', 'Keyboard shortcuts', 'Account and security']) {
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

test('phone layout: Tasks shows its lists first, one opens under a back bar, the drawer takes the screen, "Eve does" fits', async ({ page }) => {
  await openEnglish(page);
  await goTo(page, 'Tasks');
  // Like ma_nguon-mau (04/12): one row per list, no filter chips or Board / List / Calendar switch.
  const lists = page.getByRole('navigation', { name: 'Task lists' });
  await expect(lists.getByRole('button')).toHaveText([/^All/, /^Today/, /^Upcoming/, /^Overdue/, /^No due date/, /^Done/, /^Calendar/]);
  await expect(page.getByRole('group', { name: 'Filter tasks' })).toHaveCount(0);
  await noHorizontalScroll(page);
  await expectAccessibleBasics(page);
  await lists.getByRole('button', { name: /^Today/ }).click();
  await expect(page.getByRole('heading', { level: 2, name: 'Today' })).toBeVisible();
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
  await page.getByRole('button', { name: 'Back to the lists' }).click();
  await expect(lists).toBeVisible();
  await page.getByRole('tab', { name: 'Eve does' }).click();
  await page.getByRole('navigation', { name: 'Task lists' }).getByRole('button', { name: /^Reminders/ }).click();
  await expect(page.getByRole('heading', { level: 2, name: 'Reminders' })).toBeVisible();
  await page.getByRole('button', { name: 'New job for Eve' }).click();
  await noHorizontalScroll(page);
  await expectAccessibleBasics(page);
});

test('phone layout: the bottom bar takes its own strip and opens the whole menu (PR10, P4)', async ({ page }) => {
  await openEnglish(page);
  const bar = page.getByRole('navigation', { name: 'Quick navigation' });
  await expect(bar).toBeVisible();
  for (const name of ['Projects', 'Tasks', 'Work', 'Overview']) await expect(bar.getByRole('link', { name, exact: true })).toBeVisible();
  // Left to right: More, Projects, Tasks, Work, Overview; notifications stay on the top bar bell (owner 04/12).
  await expect(bar.locator('.bb-item')).toHaveText(['More', 'Projects', 'Tasks', 'Work', 'Overview']);
  await expect(bar.getByRole('link', { name: /^Notifications/ })).toHaveCount(0);
  // Every target of the bar is at least 44 px each way (WCAG 2.5.5).
  for (const item of await bar.locator('.bb-item').all()) {
    const box = await item.boundingBox();
    expect(box && box.height).toBeGreaterThanOrEqual(44);
    expect(box && box.width).toBeGreaterThanOrEqual(44);
  }
  const barTop = (await bar.boundingBox())?.y ?? 0;

  // Chat and Second Brain fill the height: their bottom edge stays above the bar.
  await bar.getByRole('link', { name: 'Work', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Chat with Eve', exact: true })).toBeVisible();
  const composer = await page.getByRole('textbox', { name: /Message Eve/ }).boundingBox();
  expect(composer && composer.y + composer.height).toBeLessThanOrEqual(barTop);
  await noHorizontalScroll(page);
  await goTo(page, 'Second Brain');
  const notes = await page.locator('.sb').boundingBox();
  expect(notes && notes.y + notes.height).toBeLessThanOrEqual(barTop);

  // "More" opens the drawer with the focus in it; Escape gives the focus back.
  const more = bar.getByRole('button', { name: 'More, open the full menu' });
  await more.click();
  await expect(more).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByRole('button', { name: 'Close menu' })).toBeFocused();
  await expectAccessibleBasics(page);
  await page.keyboard.press('Escape');
  await expect(more).toHaveAttribute('aria-expanded', 'false');
  await expect(more).toBeFocused();
  await bar.getByRole('link', { name: 'Projects', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Projects', exact: true })).toBeVisible();
});
