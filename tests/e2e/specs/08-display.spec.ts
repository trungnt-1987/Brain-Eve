// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Settings > Display (M9.2): palette and date format follow the account, colour mode and font
// size stay in the browser.
import { expect, type Page, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, openEnglish, watchErrors } from './helpers';

/** The date format drop-down shows each choice on two lines; its second line names the format. */
async function pickDateFormat(page: Page, name: string): Promise<void> {
  await page.getByRole('combobox', { name: 'Date format' }).click();
  await page
    .getByRole('listbox', { name: 'Date format' })
    .getByRole('option', { name: new RegExp(`${name}$`) })
    .click();
  await expect(page.getByRole('combobox', { name: 'Date format' })).toHaveText(new RegExp(`${name}$`));
}

test('display: palette and date format are saved for the account, font size in the browser', async ({
  page,
}) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Settings');
  await expect(page.getByRole('heading', { name: 'Display' })).toBeVisible();
  await expectAccessibleBasics(page);

  await page.getByRole('radio', { name: 'Forest' }).check();
  await expect(page.locator('html')).toHaveAttribute('data-palette', 'forest');
  await expect(page.getByRole('status').filter({ hasText: 'Saved' }).first()).toBeVisible();
  await pickDateFormat(page, 'year-month-day');
  await page.getByRole('radio', { name: 'Large' }).check();
  await expect(page.locator('html')).toHaveAttribute('data-font-size', 'large');
  await page.getByRole('radio', { name: 'Dark' }).check();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');

  // Another device: a fresh browser storage still gets the account's palette and format.
  await page.evaluate(() => window.localStorage.clear());
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-palette', 'forest');
  await expect(page.getByRole('combobox', { name: 'Date format' })).toHaveText(/year-month-day$/);
  await expect(page.locator('html')).not.toHaveAttribute('data-font-size', 'large');

  // Leave the account as other specs expect it.
  await page.getByRole('radio', { name: 'Eve Blue' }).check();
  await expect(page.locator('html')).not.toHaveAttribute('data-palette', /.+/);
  await pickDateFormat(page, 'day/month/year');
  await expect(page.getByRole('status').filter({ hasText: 'Saved' }).first()).toBeVisible();
  done();

  // The server refuses values it does not know (the browser logs that 422, so after done()).
  const refused = await page.evaluate(async () => {
    const session = (await (await fetch('/api/auth/session')).json()) as { csrf_token: string };
    const r = await fetch('/api/auth/display', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token },
      body: JSON.stringify({ palette: 'neon', timezone: '../../etc/passwd' }),
    });
    return r.status;
  });
  expect(refused).toBe(422);
});
