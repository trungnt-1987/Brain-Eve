// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, openEnglish, watchErrors } from './helpers';

test('second brain: graph, new note, autosave, wiki link, search, history, ask Eve, list, delete', async ({ page }) => {
  // A long walk through the whole screen with the 3D graph: a slow CI runner needs more than
  // the default 30 s (27/11/2026, run on eve-dev stopped at the last step after 31.8 s).
  test.setTimeout(90_000);
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Second Brain');
  await expect(page.getByRole('img', { name: /^Second Brain graph: \d+ notes/ })).toBeVisible();
  // Two graph styles (27/11/2026): the 3D sphere where WebGL runs, the flat one always.
  const flat = page.getByRole('button', { name: 'Flat 2D' });
  await flat.click();
  await expect(flat).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('img', { name: /^Second Brain graph: \d+ notes/ })).toBeVisible();
  const sphere = page.getByRole('button', { name: '3D sphere' });
  if (await sphere.isEnabled()) {
    await sphere.click();
    await expect(sphere).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByRole('img', { name: /^Second Brain graph: \d+ notes/ })).toBeVisible();
  }

  // New note: ASCII file name, title kept (round 9, N5).
  await page.getByRole('button', { name: 'New note' }).click();
  let dialog = page.getByRole('dialog', { name: 'New note' });
  await dialog.getByLabel('Note name').fill('E2E đích');
  await dialog.getByLabel('Folder').fill('notes/e2e');
  await expect(dialog.getByText('File: notes/e2e/e2e-dich.md')).toBeVisible();
  await expectAccessibleBasics(page);
  await dialog.getByRole('button', { name: 'Create' }).click();
  await expect(page.getByRole('heading', { name: 'E2E đích' })).toBeVisible();

  // A second note linking to the first; it saves on its own (round 9, N1).
  await page.getByRole('button', { name: 'New note' }).click();
  dialog = page.getByRole('dialog', { name: 'New note' });
  await dialog.getByLabel('Note name').fill('E2E nguồn');
  await dialog.getByLabel('Folder').fill('notes/e2e');
  await dialog.getByRole('button', { name: 'Create' }).click();
  await expect(page.getByRole('heading', { name: 'E2E nguồn' })).toBeVisible();
  const body = page.getByRole('textbox', { name: 'Markdown content' });
  await body.click();
  await body.pressSequentially('See [[e2e-di');
  // [[ suggests notes; Enter picks one and closes the brackets (round 9, N3).
  await expect(page.getByRole('listbox', { name: 'Note suggestions' })).toBeVisible();
  await body.press('Enter');
  await body.pressSequentially('. Unique word: zebracorn');
  await expect(body).toHaveValue('See [[e2e-dich|E2E đích]]. Unique word: zebracorn');
  await expect(page.getByText('Saved', { exact: true })).toBeVisible({ timeout: 8_000 });
  await expectAccessibleBasics(page);

  // View: the link is a button that opens the target, which lists the source as linking here.
  await page.getByRole('button', { name: 'View', exact: true }).click();
  await page.getByRole('button', { name: 'E2E đích', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'E2E đích' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'E2E nguồn' })).toBeVisible();

  // Search: names filter at once, the last row searches the content on the server.
  const search = page.getByRole('combobox', { name: 'Search the Second Brain' });
  await search.fill('zebracorn');
  await page.getByRole('option', { name: /Search "zebracorn" in content/ }).click();
  await page.getByRole('option', { name: /E2E nguồn/ }).click();
  await expect(page.getByRole('heading', { name: 'E2E nguồn' })).toBeVisible();

  // History: the editing session is one entry; an old version can be viewed.
  await page.getByRole('button', { name: 'Note history' }).click();
  const history = page.getByRole('region', { name: 'History' });
  await expect(history.getByRole('button', { name: /Created/ })).toBeVisible();
  await expect(history.getByRole('button', { name: /Editing session/ })).toHaveCount(1);
  await history.getByRole('button', { name: /Created/ }).click();
  await expect(page.getByRole('button', { name: 'Restore this version' })).toBeVisible();
  await page.getByRole('button', { name: 'Back to the list' }).click();
  await page.getByRole('button', { name: 'Note history' }).click();

  // Ask Eve: a new chat with the note attached to the first question (round 9, N7).
  await page.getByRole('button', { name: 'Ask Eve about this note' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Chat with Eve', exact: true })).toBeVisible();
  const chat = page.getByRole('region', { name: 'Chat with Eve' });
  await expect(chat.getByText('Asking about the note: E2E nguồn')).toBeVisible();
  const side = page.getByRole('complementary', { name: 'About this chat' });
  await expect(side.getByRole('heading', { name: 'Attached note' })).toBeVisible();
  const box = chat.getByRole('textbox', { name: /Message Eve/ });
  await expect(box).toHaveValue('');
  await expect(chat.getByRole('status')).toHaveText('Connected');
  await box.fill('Tóm tắt ghi chú này');
  await box.press('Enter');
  await expect(chat.locator('.cx-msg-assistant').last()).toContainText('Eve E2E: Tóm tắt ghi chú này');
  await expect(side.getByRole('link', { name: 'E2E nguồn' })).toBeVisible();
  await expect(chat.getByText('Asking about the note: E2E nguồn')).toHaveCount(0);

  // List view: a table of the notes; open one and delete it after confirming.
  await goTo(page, 'Second Brain');
  await page.getByRole('button', { name: 'List', exact: true }).click();
  const table = page.getByRole('table');
  await expect(table.getByRole('button', { name: 'E2E nguồn' })).toBeVisible();
  await table.getByRole('button', { name: 'E2E nguồn' }).click();
  await expect(page.getByRole('heading', { name: 'E2E nguồn' })).toBeVisible();
  // One in-app confirm dialog replaced the browser's confirm box (v0.1.8).
  await page.getByRole('button', { name: 'Delete note' }).click();
  await page.getByRole('alertdialog', { name: 'Confirm' }).getByRole('button', { name: 'Agree' }).click();
  await expect(page.getByText('Note deleted (recoverable from git history).')).toBeVisible();
  await expect(table.getByRole('button', { name: 'E2E nguồn' })).toHaveCount(0);
  await expectAccessibleBasics(page);

  // Back to the graph for the next tests.
  await page.getByRole('button', { name: 'Graph', exact: true }).click();
  await goTo(page, 'Overview');
  done();
});
