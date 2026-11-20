// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, openEnglish, watchErrors } from './helpers';

test('reminders: create, run now, result lands in the inbox', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await page.getByRole('tab', { name: 'Reminders' }).click();
  await expect(page.getByRole('heading', { name: /Reminders/ })).toBeVisible();
  await expectAccessibleBasics(page);

  const form = page.locator('form.job-form');
  await form.getByLabel('Name', { exact: true }).fill('E2E reminder');
  await form.locator('select').first().selectOption('interval');
  await form.getByLabel(/Minutes/).fill('60');
  await form.locator('textarea').fill('Uống nước');
  await form.getByRole('button', { name: 'Create', exact: true }).click();
  const job = page.locator('.job-list li', { hasText: 'E2E reminder' });
  await expect(job).toBeVisible();
  await job.getByRole('button', { name: 'Run now' }).click();

  await page.getByRole('tab', { name: /Inbox/ }).click();
  await expect(page.getByText('Uống nước').first()).toBeVisible();
  await expectAccessibleBasics(page);

  await page.getByRole('tab', { name: 'Reminders' }).click();
  page.once('dialog', (d) => void d.accept());
  await job.getByRole('button', { name: 'Delete' }).click();
  await expect(job).toHaveCount(0);
  done();
});

test('kanban: add a card and move it across columns', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await page.getByRole('tab', { name: 'Kanban' }).click();
  await page.getByRole('textbox', { name: /New task/ }).fill('E2E card');
  await page.getByRole('button', { name: 'Add card' }).click();
  const card = page.locator('li', { hasText: 'E2E card' });
  await expect(card).toBeVisible();
  await expectAccessibleBasics(page);
  await card.getByRole('button', { name: 'Move right' }).click();
  await expect(page.locator('section, div', { has: page.getByRole('heading', { name: /To do/ }) }).last()).toContainText('E2E card');
  await card.getByRole('button', { name: 'Delete' }).click();
  await expect(card).toHaveCount(0);
  done();
});
