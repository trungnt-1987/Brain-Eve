// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Nhiệm vụ (M9 PR6, round 10): the owner's cards and what Eve does, on one page.
import { expect, type Page, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, openEnglish, watchErrors } from './helpers';

/** The DELETE a "Hoàn tác" toast sends when its 8 seconds are over. */
function deleteSent(page: Page, path: RegExp) {
  return page.waitForResponse((r) => r.request().method() === 'DELETE' && path.test(new URL(r.url()).pathname), {
    timeout: 15_000,
  });
}

test('Eve does: a reminder from the friendly schedule, run now, the result lands in the inbox', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Tasks');
  await page.getByRole('tab', { name: 'Eve does' }).click();
  await expect(page.getByRole('region', { name: /System background work/ })).toBeVisible();
  await expectAccessibleBasics(page);

  await page.getByRole('button', { name: 'New job for Eve' }).click();
  const form = page.getByRole('complementary', { name: 'New job for Eve' });
  await form.getByLabel('Name', { exact: true }).fill('E2E reminder');
  await form.getByLabel('Reminder text').fill('Uống nước');
  await expect(form.getByText('Monday to Saturday at 08:00')).toBeVisible();
  await expectAccessibleBasics(page);
  await form.getByRole('button', { name: 'Create', exact: true }).click();

  const job = page.getByRole('region', { name: /^Reminders/ }).locator('li', { hasText: 'E2E reminder' });
  await expect(job).toContainText('Monday to Saturday at 08:00');
  await job.getByRole('button', { name: 'Run now' }).click();

  // The bell box lists it (round 11, T1); the page shows its text, and a click on it opens the
  // job's run history (T2).
  await page.getByRole('banner').getByRole('button', { name: /^Notifications/ }).click();
  const box = page.getByRole('dialog', { name: 'Notifications' });
  await expect(box.getByText('E2E reminder').first()).toBeVisible();
  await expectAccessibleBasics(page);
  await box.getByRole('link', { name: 'Open the Notifications page' }).click();
  await expect(page.getByText('Uống nước').first()).toBeVisible();
  await expectAccessibleBasics(page);
  await page.getByRole('button', { name: 'E2E reminder' }).first().click();
  await expect(page.getByRole('complementary', { name: 'Edit job' })).toBeVisible();

  // Old links still work: Reminders is the "Eve does" tab now.
  await page.goto(page.url().replace(/\/notifications.*$/, '/reminders'));
  await expect(page.getByRole('tab', { name: 'Eve does' })).toHaveAttribute('aria-selected', 'true');
  await job.getByRole('button', { name: 'More actions for E2E reminder' }).click();
  const deleted = deleteSent(page, /\/jobs\/[^/]+$/);
  await page.getByRole('menuitem', { name: 'Delete' }).click();
  await expect(job).toHaveCount(0);
  await expect(page.getByText('Deleted "E2E reminder".')).toBeVisible();
  expect((await deleted).status()).toBe(204);
  done();
});

test('Mine: add a card, a subtask in the drawer, move it to Doing, delete after the undo time', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Tasks');
  await expect(page.getByRole('tab', { name: 'Mine' })).toHaveAttribute('aria-selected', 'true');
  await page.getByRole('textbox', { name: 'Add a task…' }).fill('E2E card');
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  const open = page.getByRole('button', { name: 'Open task E2E card' });
  await expect(open).toBeVisible();
  await expectAccessibleBasics(page);

  await open.click();
  const drawer = page.getByRole('complementary', { name: 'Task details' });
  const sub = drawer.getByRole('textbox', { name: 'Add a subtask…' });
  await sub.fill('Step one');
  await sub.press('Enter');
  await expect(drawer.getByRole('checkbox', { name: 'Step one' })).toBeVisible();
  await expect(page.getByTestId('col-backlog')).toContainText('0/1');
  await expectAccessibleBasics(page);

  await drawer.getByLabel('Column').selectOption('doing');
  await expect(page.getByTestId('col-doing')).toContainText('E2E card');
  await expect(page.getByText('Moved "E2E card" to Doing.')).toBeVisible();

  const deleted = deleteSent(page, /\/kanban\/cards\/[^/]+$/);
  await drawer.getByRole('button', { name: 'Delete task' }).click();
  await expect(open).toHaveCount(0);
  await expect(page.getByText('Deleted "E2E card".')).toBeVisible();
  expect((await deleted).status()).toBe(204);
  done();
});

test('chat: "Make a task" from an answer opens the card with a link back to the chat', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Chat with Eve');
  const chat = page.getByRole('region', { name: 'Chat with Eve' });
  await expect(chat.getByRole('status')).toHaveText('Connected');
  const box = chat.getByRole('textbox', { name: /Message Eve/ });
  await box.fill('Kiểm tra VLAN 20 ở chi nhánh');
  await box.press('Enter');
  const answer = chat.locator('.cx-msg-assistant').last();
  await expect(answer).toContainText('Eve E2E: Kiểm tra VLAN 20 ở chi nhánh');

  await answer.getByRole('button', { name: 'Make a task' }).click();
  await answer.getByRole('link', { name: 'Open the card' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Tasks' })).toBeVisible();
  const drawer = page.getByRole('complementary', { name: 'Task details' });
  await expect(drawer.getByRole('textbox', { name: 'Title' })).toHaveValue('Eve E2E: Kiểm tra VLAN 20 ở chi nhánh');
  await expect(drawer.getByText('from Chat', { exact: false })).toBeVisible();
  const back = drawer.getByRole('link', { name: /Kiểm tra VLAN 20/ });
  await expect(back).toBeVisible();
  await expectAccessibleBasics(page);

  await back.click();
  await expect(page.getByRole('heading', { level: 1, name: 'Chat with Eve' })).toBeVisible();
  await expect(chat.locator('.cx-msg-user').last()).toContainText('Kiểm tra VLAN 20 ở chi nhánh');

  // Tidy up: the card goes after its undo time.
  await goTo(page, 'Tasks');
  const deleted = deleteSent(page, /\/kanban\/cards\/[^/]+$/);
  await page.getByRole('button', { name: 'Open task Eve E2E: Kiểm tra VLAN 20 ở chi nhánh' }).click();
  await page.getByRole('complementary', { name: 'Task details' }).getByRole('button', { name: 'Delete task' }).click();
  expect((await deleted).status()).toBe(204);
  done();
});
