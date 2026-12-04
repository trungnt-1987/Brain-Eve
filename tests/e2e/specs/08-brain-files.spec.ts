// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Brain files (M9 PR 2b-2, round 8): export "Knowledge only", import it as a new Brain, delete
// that Brain to the trash with a TOTP code and restore it, open a server folder as a Brain.
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, goToSettings, openEnglish, owner, totp, watchErrors } from './helpers';

/** A code of a 30-second step no earlier confirmation used: wait for the next step to begin. */
async function freshCode(wait: (ms: number) => Promise<void>): Promise<string> {
  const start = Math.floor(Date.now() / 30_000);
  while (Math.floor(Date.now() / 30_000) === start) await wait(500);
  return totp(owner().totp_secret);
}

test('brain files: export, import, trash and restore, open a folder', async ({ page }, info) => {
  test.setTimeout(120_000);
  const done = watchErrors(page);
  await openEnglish(page);
  await goToSettings(page, 'Brains');

  // Export "Knowledge only" of the default Brain and download it.
  const main = page.locator('.brains-row', { hasText: 'Bộ não chính' }).first();
  await main.getByRole('button', { name: 'Export' }).click();
  await expect(main.getByLabel(/Knowledge only/)).toBeChecked();
  await main.getByRole('button', { name: 'Make file' }).click();
  const link = main.getByRole('link', { name: /^Download bo-nao-chinh-tri-thuc-\d{8}-\d{4}\.zip/ });
  const [download] = await Promise.all([page.waitForEvent('download'), link.click()]);
  const file = info.outputPath(download.suggestedFilename());
  await download.saveAs(file);
  await main.getByRole('button', { name: 'Close' }).click();

  // Import it as a new Brain.
  const importing = page.getByRole('region', { name: 'Import a brain' });
  await importing.getByLabel('File').setInputFiles(file);
  await expect(importing.getByText(/^\.zip file/)).toBeVisible();
  await importing.getByLabel('Name of the new brain').fill('E2E copy');
  await importing.getByRole('button', { name: 'Import' }).click();
  await expect(importing.getByRole('status')).toHaveText('Brain "E2E copy" created.', { timeout: 30_000 });
  const copy = page.locator('.brains-row', { hasText: 'E2E copy' }).first();
  await expect(copy).toBeVisible();

  // Delete it: the box says what stops, a TOTP code moves it to the trash.
  await copy.getByRole('button', { name: 'Delete' }).click();
  await expect(copy.getByText(/goes to the Trash for 30 days/)).toBeVisible();
  await copy.getByRole('textbox', { name: /TOTP code/ }).fill(await freshCode((ms) => page.waitForTimeout(ms)));
  await copy.getByRole('button', { name: 'Move to Trash' }).click();
  await expect(page.getByText('"E2E copy" moved to the Trash.')).toBeVisible();
  const trash = page.getByRole('region', { name: 'Trash' });
  const trashed = trash.locator('.brains-row', { hasText: 'E2E copy' });
  await expect(trashed).toContainText(/deleted for good on/);

  // Restore needs no code; the Brain comes back paused.
  await trashed.getByRole('button', { name: 'Restore' }).click();
  await expect(trash.getByRole('status')).toHaveText('"E2E copy" restored (paused).');
  await expect(trash.getByText('The Trash is empty.')).toBeVisible();
  await expect(page.locator('.brains-row', { hasText: 'E2E copy' }).getByText('Paused', { exact: true })).toBeVisible();

  // Open a server folder in place.
  const folder = page.getByRole('region', { name: 'Open a folder on the server' });
  await folder.getByRole('button', { name: /vault-ngoai/ }).click();
  await expect(folder.getByText(/Chosen open\/vault-ngoai \(1 notes\)/)).toBeVisible();
  await folder.getByLabel('Brain name').fill('E2E folder');
  await folder.getByRole('button', { name: 'Open as a new brain' }).click();
  await expect(page.getByText('Brain "E2E folder" created.')).toBeVisible();

  const listed = await page.request.get('/api/brains');
  const brains = (await listed.json()).brains as { id: string; label: string; external_folder: boolean }[];
  const opened = brains.find((b) => b.label === 'E2E folder');
  expect(opened?.external_folder).toBe(true);
  const notes = await page.request.get(`/api/b/${opened?.id}/brain/notes`);
  expect(JSON.stringify(await notes.json())).toContain('ghi-chu-ngoai.md');
  await expectAccessibleBasics(page);
  done();
});
