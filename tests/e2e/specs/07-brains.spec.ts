// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Several Brains (EVE-092, ADR 0012): the address carries the Brain, each Brain keeps its own
// notes, and switching opens the same screen of the other Brain.
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, goToSettings, openEnglish, watchErrors } from './helpers';

const ID = /^\/b\/([a-z0-9]{8})\//;

function brainOf(url: string): string {
  const id = ID.exec(new URL(url).pathname)?.[1];
  if (!id) throw new Error(`no Brain in ${url}`);
  return id;
}

test('brains: create from the picker, notes stay apart, switch keeps the screen', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  const main = brainOf(page.url());
  const picker = page.getByRole('button', { name: /^Brain in use: / });
  await expect(picker).toHaveAccessibleName('Brain in use: Bộ não chính. Open the list');

  // A new Brain opens empty, on Overview, with its id in the address.
  await picker.click();
  await page.getByRole('dialog', { name: 'Choose a brain' }).getByRole('button', { name: 'New brain' }).click();
  await page.getByLabel('Name of the new brain').fill('E2E work');
  await page.getByRole('button', { name: 'Create and open' }).click();
  await expect(picker).toHaveAccessibleName('Brain in use: E2E work. Open the list');
  const work = brainOf(page.url());
  expect(work).not.toBe(main);
  await expect(page).toHaveURL(new RegExp(`/b/${work}/overview$`));

  await goTo(page, 'Second Brain');
  await page.getByRole('button', { name: 'List', exact: true }).click();
  await page.getByRole('button', { name: 'New note' }).click();
  const dialog = page.getByRole('dialog', { name: 'New note' });
  await dialog.getByLabel('Note name').fill('E2E only work');
  await dialog.getByLabel('Folder').fill('memory');
  await dialog.getByRole('button', { name: 'Create' }).click();
  const table = page.getByRole('table');
  await expect(table.getByRole('button', { name: 'E2E only work' })).toBeVisible();

  // Switching opens Second Brain of the other Brain, which does not see the note.
  await picker.click();
  await page.getByRole('dialog', { name: 'Choose a brain' }).getByRole('button', { name: /^Bộ não chính/ }).click();
  await expect(page).toHaveURL(new RegExp(`/b/${main}/brain$`));
  await expect(page.getByRole('heading', { level: 1, name: 'Second Brain' })).toBeVisible();
  await page.getByRole('button', { name: 'List', exact: true }).click();
  await expect(table.getByRole('button', { name: 'E2E đích' })).toBeVisible();
  await expect(table.getByRole('button', { name: 'E2E only work' })).toHaveCount(0);

  // The API agrees: the note is only under the work Brain.
  const inWork = await page.request.get(`/api/b/${work}/brain/notes`);
  expect(inWork.ok()).toBe(true);
  expect(JSON.stringify(await inWork.json())).toContain('e2e-only-work');
  const inMain = await page.request.get(`/api/b/${main}/brain/notes`);
  expect(JSON.stringify(await inMain.json())).not.toContain('e2e-only-work');
  expect((await page.request.get('/api/b/zzzz9999/brain/notes')).status()).toBe(404);

  // Brains screen: pause the work Brain and see it in the list; the default stays.
  await goToSettings(page, 'Brains');
  const row = page.locator('.brains-row', { hasText: 'E2E work' });
  await row.getByRole('button', { name: 'Pause' }).click();
  await expect(page.getByRole('status')).toHaveText('"E2E work" paused.');
  await expect(row.getByText('Paused', { exact: true })).toBeVisible();
  await expect(page.locator('.brains-row', { hasText: 'Bộ não chính' }).getByText('Default')).toBeVisible();
  await expectAccessibleBasics(page);
  done();
});
