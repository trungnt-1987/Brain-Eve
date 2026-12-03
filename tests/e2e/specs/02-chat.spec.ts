// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { readFile } from 'node:fs/promises';

import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, openEnglish, watchErrors } from './helpers';

test('chat: stream, edit, pin, export, save as note, search, archive and delete', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Work with Eve');
  const chat = page.getByRole('region', { name: 'Work with Eve' });
  await expect(chat.getByRole('status')).toHaveText('Connected');
  // Model button like ma_nguon-mau: a searchable list grouped by provider, the current model ticked.
  const modelButton = chat.getByRole('button', { name: 'Model: Qwen3 4b' });
  await modelButton.click();
  const picker = chat.getByRole('dialog', { name: 'Choose a model' });
  // A new chat follows the Models order (EVE-100, round 14 D2): that row is ticked and names
  // MAIN's model; MAIN's own list is open below it.
  const followRow = picker.getByRole('button', { name: /^Follow the Models order/ });
  await expect(followRow).toHaveAttribute('aria-current', 'true');
  await expect(followRow).toContainText('qwen3:4b');
  await expect(picker.getByRole('button', { name: 'qwen3:4b', exact: true })).toBeVisible();
  await expectAccessibleBasics(page);
  await page.keyboard.press('Escape');
  await expect(picker).toHaveCount(0);
  await expect(modelButton).toBeFocused();
  // Since EVE-100 every card but the gateways takes a thinking level, Ollama too (its own
  // think setting), so the Effort list shows the slider. Following the order, the chip shows
  // MAIN's own level (Default unless the card has one).
  await chat.getByRole('button', { name: /^Thinking level: / }).click();
  await expect(chat.getByRole('dialog', { name: 'Thinking level' }).getByRole('slider')).toBeVisible();
  await page.keyboard.press('Escape');
  await expectAccessibleBasics(page);

  const box = chat.getByRole('textbox', { name: /Message Eve/ });
  await box.fill('Xin chào Eve, kiểm thử E2E số một');
  await box.press('Enter');
  await expect(chat.locator('.cx-msg-user')).toContainText('kiểm thử E2E số một');
  const answers = chat.locator('.cx-msg-assistant');
  await expect(answers.last()).toContainText('Eve E2E: Xin chào Eve, kiểm thử E2E số một');
  // No model or token line under the answer; the model is named on hover of the time.
  await expect(answers.last().locator('footer')).toHaveCount(0);
  await expect(answers.last().locator('time')).toHaveAttribute('title', 'qwen3:4b');

  // Second turn in the same conversation.
  await box.fill('Câu hỏi thứ hai');
  await chat.getByRole('button', { name: 'Send', exact: true }).click();
  await expect(answers.last()).toContainText('Eve E2E: Câu hỏi thứ hai');

  // Edit the second question: the old answer is replaced, not kept.
  await chat.locator('.cx-msg-user').last().getByRole('button', { name: 'Edit' }).click();
  const edit = chat.getByRole('textbox', { name: 'Edit question' });
  await edit.fill('Câu hỏi đã sửa');
  await chat.getByRole('button', { name: 'Send again' }).click();
  await expect(answers.last()).toContainText('Eve E2E: Câu hỏi đã sửa');
  await expect(chat.locator('.cx-msg-user')).toHaveCount(2);
  await expect(chat.getByText('Eve E2E: Câu hỏi thứ hai')).toHaveCount(0);

  await expect(answers).toHaveCount(2);

  // Save the answer as a Second Brain note.
  await answers.last().getByRole('button', { name: 'Save as note' }).click();
  await expect(answers.last().getByRole('link', { name: /^tro-chuyen\// })).toBeVisible();

  const history = page.getByRole('navigation', { name: 'Chat history' });
  await expect(history.getByRole('listitem')).toHaveCount(1);
  // Row actions sit in the "..." menu of the row, like ma_nguon-mau.
  const more = history.getByRole('button', { name: /^More actions for "/ });
  await history.getByRole('listitem').first().hover();
  await more.click();
  await page.getByRole('menuitem', { name: 'Pin to top' }).click();
  await expect(history.getByRole('heading', { name: 'Pinned' })).toBeVisible();
  const download = page.waitForEvent('download');
  await more.click();
  await page.getByRole('menuitem', { name: 'Export as .md' }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/^eve-one-[a-z0-9-]+\.md$/);
  const markdown = await readFile(await file.path(), 'utf8');
  expect(markdown).toMatch(/^# /);
  expect(markdown).toContain('## You · ');

  // Full-text search over history.
  const search = page.getByRole('searchbox', { name: 'Search history' });
  await search.fill('đã sửa');
  await search.press('Enter');
  const results = page.getByRole('list', { name: 'Search results' });
  await expect(results.locator('mark').first()).toBeVisible();
  await results.getByRole('button').first().click();
  await expect(search).toHaveValue('');
  await expect(history.getByRole('listitem')).toHaveCount(1);

  // A new chat starts empty; the old one is still listed.
  await page.getByRole('button', { name: 'New chat' }).click();
  await expect(chat.getByText('Send Eve One your first question.')).toBeVisible();

  // Archive leaves the list; the archived view brings the chat back.
  await more.click();
  await page.getByRole('menuitem', { name: 'Archive' }).click();
  await expect(history.getByRole('listitem')).toHaveCount(0);
  await history.getByRole('button', { name: /^Archived/ }).click();
  await expect(history.getByText('Viewing archived chats')).toBeVisible();
  await more.click();
  await page.getByRole('menuitem', { name: 'Move back to the list' }).click();
  await expect(history.getByText('No archived chats yet.')).toBeVisible();
  await history.getByRole('button', { name: 'Back to chats' }).click();
  await expect(history.getByRole('listitem')).toHaveCount(1);

  // Delete asks inside the menu, not with a browser dialog, and offers Archive instead.
  await more.click();
  await page.getByRole('menuitem', { name: 'Delete', exact: true }).click();
  await expect(page.getByRole('menu')).toContainText('It cannot be undone.');
  await expect(page.getByRole('menuitem', { name: 'Archive' })).toBeVisible();
  await page.getByRole('menuitem', { name: 'Delete for good' }).click();
  await expect(history.getByRole('listitem')).toHaveCount(0);
  done();
});

test('chat: reload keeps the conversation (stored server-side)', async ({ page }) => {
  await openEnglish(page);
  await goTo(page, 'Work with Eve');
  const chat = page.getByRole('region', { name: 'Work with Eve' });
  await expect(chat.getByRole('status')).toHaveText('Connected');
  const box = chat.getByRole('textbox', { name: /Message Eve/ });
  await box.fill('Persist me');
  await box.press('Enter');
  await expect(chat.locator('.cx-msg-assistant').last()).toContainText('Eve E2E: Persist me');
  await page.reload();
  await page
    .getByRole('navigation', { name: 'Chat history' })
    .getByRole('button', { name: /Persist me/ })
    .first()
    .click();
  await expect(chat.locator('.cx-msg-assistant').last()).toContainText('Eve E2E: Persist me');
});
