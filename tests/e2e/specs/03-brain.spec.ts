// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, openEnglish, watchErrors } from './helpers';

test('second brain: create, edit with wiki link, search, graph, delete', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await page.getByRole('button', { name: 'Open Second Brain' }).click();
  await expect(page.getByRole('heading', { name: 'Second Brain' })).toBeVisible();

  await page.getByRole('textbox', { name: /New note/ }).fill('memory/e2e-target.md');
  await page.getByRole('button', { name: 'Create' }).click();
  await expect(page.getByText('memory/e2e-target.md').first()).toBeVisible();

  await page.getByRole('textbox', { name: /New note/ }).fill('memory/e2e-source.md');
  await page.getByRole('button', { name: 'Create' }).click();
  await expect(page.getByRole('heading', { name: 'e2e-source' })).toBeVisible();
  const body = page.getByRole('textbox', { name: 'Markdown content' });
  await body.fill('# E2E source\n\nXem thêm [[e2e-target]]. Từ khoá độc nhất: zebracorn');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.getByRole('status')).toHaveText('Saved (new git commit).');
  await expectAccessibleBasics(page);

  const search = page.getByRole('textbox', { name: 'Search notes' });
  await search.fill('zebracorn');
  await search.press('Enter');
  await expect(page.locator('.note-list')).toContainText('memory/e2e-source.md');

  // Backlink shows on the target note.
  await search.fill('');
  // Submitting right after clearing can race React's state update; retry until the full list is back.
  await expect(async () => {
    await search.press('Enter');
    await expect(page.locator('.note-list')).toContainText('memory/e2e-target.md', { timeout: 1000 });
  }).toPass({ timeout: 10_000 });
  await page.locator('.note-list li', { hasText: 'memory/e2e-target.md' }).getByRole('button').click();
  await expect(page.getByText('Linked from')).toBeVisible();

  await page.getByRole('button', { name: 'Graph' }).click();
  await expect(page.locator('svg').first()).toBeVisible();
  await page.getByRole('button', { name: 'Notes' }).click();

  await page.locator('.note-list li', { hasText: 'memory/e2e-source.md' }).getByRole('button').click();
  page.once('dialog', (d) => void d.accept());
  await page.getByRole('button', { name: 'Delete' }).click();
  await expect(page.getByRole('status')).toHaveText('Deleted (recoverable from git history).');
  await expect(page.locator('.note-list')).not.toContainText('memory/e2e-source.md');

  await page.getByRole('button', { name: 'Back to home' }).click();
  done();
});
