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

test('phone layout: every screen opens from the bottom bar or the menu and fits the screen width', async ({ page }) => {
  await openEnglish(page);
  await noHorizontalScroll(page);
  await expectAccessibleBasics(page);
  for (const screen of [
    'Tasks', 'MCP connections', 'Messaging channels', 'Webhooks', 'Chat', 'Second Brain', 'Self-learning', 'Projects',
    'Files', 'Recurring work', 'Approvals', 'Assistants', 'Chatbot', 'Teams', 'Skills', 'Eve Store',
  ]) {
    await goTo(page, screen);
    await noHorizontalScroll(page);
  }
  // Settings lists its sections first on a phone, then shows one with a way back (PR9, S1).
  for (const section of ['Display', 'Keyboard shortcuts', 'Account and security']) {
    await goToSettings(page, section);
    await expect(page.getByRole('navigation', { name: 'Settings sections' })).toBeHidden();
    await noHorizontalScroll(page);
    await expectAccessibleBasics(page);
    await page.getByRole('banner').getByRole('button', { name: 'Settings', exact: true }).click();
    await expect(page.getByRole('navigation', { name: 'Settings sections' })).toBeVisible();
  }
  // The bell opens a sheet as wide as the phone (v0.1.29); the full page is one link away.
  await page.getByRole('banner').getByRole('button', { name: /^Notifications/ }).click();
  const box = page.getByRole('dialog', { name: 'Notifications' });
  const size = await box.boundingBox();
  const viewport = page.viewportSize();
  expect(size && viewport && Math.round(size.width)).toBe(viewport?.width);
  await expectAccessibleBasics(page);
  await box.getByRole('link', { name: 'Open the Notifications page' }).click();
  await noHorizontalScroll(page);
  await goToSettings(page, 'Notifications');
  // One row per kind of notice; its two switches open in a sheet.
  await page.getByRole('button', { name: /^Job results/ }).click();
  await expect(page.getByRole('dialog', { name: 'Job results' }).getByRole('switch', { name: 'Phone for Job results' })).toBeVisible();
  await noHorizontalScroll(page);
});

test('phone layout: Tasks shows its lists first, one opens under a back arrow, a task takes the screen, "Eve does" fits', async ({ page }) => {
  await openEnglish(page);
  await goTo(page, 'Tasks');
  const banner = page.getByRole('banner');
  // One tile per list with its count (v0.1.29), no filter chips or Board / List / Calendar switch.
  const lists = page.getByRole('navigation', { name: 'Task lists' });
  await expect(lists.getByRole('button')).toHaveText([/^All/, /^Today/, /^Upcoming/, /^Overdue/, /^No due date/, /^Done/, /^Calendar/]);
  await expect(page.getByRole('group', { name: 'Filter tasks' })).toHaveCount(0);
  await noHorizontalScroll(page);
  await expectAccessibleBasics(page);
  await lists.getByRole('button', { name: /^Today/ }).click();
  await expect(banner.getByRole('heading', { level: 2, name: 'Today' })).toBeVisible();
  const add = page.getByRole('textbox', { name: 'Add a task…' });
  await add.fill('Phone card');
  await add.press('Enter');
  await page.getByRole('button', { name: /^Phone card/ }).click();
  await expect(banner.getByRole('heading', { level: 2, name: 'Task details' })).toBeVisible();
  await expect(page.getByRole('textbox', { name: 'Title' })).toHaveValue('Phone card');
  await noHorizontalScroll(page);
  await expectAccessibleBasics(page);
  // What removes the task is the last row of "⋯".
  await banner.getByRole('button', { name: 'Page actions' }).click();
  const rows = page.getByRole('dialog').getByRole('button');
  await expect(rows.last()).toHaveText('Delete task');
  const deleted = page.waitForResponse((r) => r.request().method() === 'DELETE', { timeout: 15_000 });
  await rows.last().click();
  expect((await deleted).status()).toBe(204);
  await banner.getByRole('button', { name: 'Back to the lists' }).click();
  await expect(lists).toBeVisible();
  await page.getByRole('tab', { name: 'Eve does' }).click();
  await page.getByRole('navigation', { name: 'Task lists' }).getByRole('button', { name: /^Reminders/ }).click();
  await expect(banner.getByRole('heading', { level: 2, name: 'Reminders', exact: true })).toBeVisible();
  await banner.getByRole('button', { name: 'New job for Eve' }).click();
  await noHorizontalScroll(page);
  await expectAccessibleBasics(page);
});

test('phone layout: the first question of a new chat in a project is answered; Back closes a sheet first', async ({ page }) => {
  await openEnglish(page);
  await goTo(page, 'Projects');
  const projects = new URL(page.url()).pathname;
  // A link straight to the screen: nothing of Eve is under it, and Back still closes the sheet only.
  await page.goto('about:blank');
  await page.goto(projects);
  await page.getByRole('banner').getByRole('button', { name: 'New project' }).click();
  await page.goBack({ waitUntil: 'commit' }).catch(() => null);
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('heading', { level: 1, name: 'Projects', exact: true })).toBeVisible();
  // Nothing open: Back leaves with one press, also after a reload.
  await page.reload();
  await expect(page.getByRole('heading', { level: 1, name: 'Projects', exact: true })).toBeVisible();
  await page.goBack({ waitUntil: 'commit' }).catch(() => null);
  await expect(page).toHaveURL('about:blank');
  await page.goto(projects);
  await page.getByRole('banner').getByRole('button', { name: 'New project' }).click();
  const form = page.getByRole('dialog');
  await form.getByRole('textbox', { name: 'Project name' }).fill('Phone project');
  await form.getByRole('button', { name: 'Create project' }).click();
  // The chat opens as a screen of its own while the answer is on its way.
  await page.getByRole('tab', { name: 'Chats' }).click();
  await page.getByRole('textbox', { name: 'Ask Eve in this project…' }).fill('Which VLAN?');
  await page.getByRole('button', { name: 'Send', exact: true }).click();
  await expect(page).toHaveURL(/[?&]c=/);
  await expect(page.getByText('Eve E2E: Which VLAN?')).toBeVisible();
  await noHorizontalScroll(page);
});

test('phone layout: the bottom bar takes its own strip and opens the whole menu (PR10, P4)', async ({ page }) => {
  await openEnglish(page);
  const bar = page.getByRole('navigation', { name: 'Quick navigation' });
  await expect(bar).toBeVisible();
  for (const name of ['Projects', 'Tasks', 'Chat', 'Overview']) await expect(bar.getByRole('link', { name, exact: true })).toBeVisible();
  // Left to right: More, Projects, Tasks, Work, Overview; notifications stay on the top bar bell (owner 04/12).
  await expect(bar.locator('.bb-item')).toHaveText(['More', 'Projects', 'Tasks', 'Chat', 'Overview']);
  await expect(bar.getByRole('link', { name: /^Notifications/ })).toHaveCount(0);
  // Every target of the bar is at least 44 px each way (WCAG 2.5.5).
  for (const item of await bar.locator('.bb-item').all()) {
    const box = await item.boundingBox();
    expect(box && box.height).toBeGreaterThanOrEqual(44);
    expect(box && box.width).toBeGreaterThanOrEqual(44);
  }
  const barTop = (await bar.boundingBox())?.y ?? 0;

  // Chat and Second Brain fill the height: their bottom edge stays above the bar.
  await bar.getByRole('link', { name: 'Chat', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Chat', exact: true })).toBeVisible();
  const composer = await page.getByRole('textbox', { name: /Message Eve/ }).boundingBox();
  expect(composer && composer.y + composer.height).toBeLessThanOrEqual(barTop);
  await noHorizontalScroll(page);
  await goTo(page, 'Second Brain');
  await page.getByRole('button', { name: 'Show the graph' }).click();
  const notes = await page.locator('.sb-graph').boundingBox();
  expect(notes && notes.y + notes.height).toBeLessThanOrEqual(barTop);

  // "More" opens the menu sheet with the focus in it; Escape gives the focus back.
  const more = bar.getByRole('button', { name: 'More, open the full menu' });
  await more.click();
  await expect(more).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByRole('dialog', { name: 'Menu' })).toBeFocused();
  await expectAccessibleBasics(page);
  await page.keyboard.press('Escape');
  await expect(more).toHaveAttribute('aria-expanded', 'false');
  await expect(more).toBeFocused();
  await bar.getByRole('link', { name: 'Projects', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Projects', exact: true })).toBeVisible();
});
