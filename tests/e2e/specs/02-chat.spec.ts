// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, openEnglish, watchErrors } from './helpers';

test('chat: stream, edit, pin, save as note, search and delete', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Chat');
  const chat = page.getByRole('region', { name: 'Chat' });
  await expect(chat.getByRole('status')).toHaveText('Connected');
  // Model button like ma_nguon-mau: a searchable list grouped by engine, the current model ticked.
  const modelButton = chat.getByRole('button', { name: 'Model: Qwen3 4b' });
  await modelButton.click();
  const picker = chat.getByRole('dialog', { name: 'Choose a model' });
  await expect(picker.getByRole('button', { name: 'qwen3:4b' })).toHaveAttribute('aria-current', 'true');
  await expectAccessibleBasics(page);
  await page.keyboard.press('Escape');
  await expect(picker).toHaveCount(0);
  await expect(modelButton).toBeFocused();
  // Ollama takes no thinking level: the Effort list says so instead of showing the slider.
  await chat.getByRole('button', { name: 'Thinking level: Medium' }).click();
  await expect(chat.getByText(/does not take a thinking level yet/)).toBeVisible();
  await page.keyboard.press('Escape');
  await expectAccessibleBasics(page);

  const box = chat.getByRole('textbox', { name: /Type a message/ });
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
  await history.getByRole('listitem').first().hover();
  await history.getByRole('button', { name: /^Pin "/ }).click();
  await expect(history.getByRole('heading', { name: 'Pinned' })).toBeVisible();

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

  // Delete asks inside the row, not with a browser dialog.
  await history.getByRole('listitem').first().hover();
  await history.getByRole('button', { name: /^Delete "/ }).click();
  const ask = history.getByRole('group', { name: 'Delete chat' });
  await expect(ask).toContainText('Delete for good?');
  await ask.getByRole('button', { name: 'Delete', exact: true }).click();
  await expect(history.getByRole('listitem')).toHaveCount(0);
  done();
});

test('chat: reload keeps the conversation (stored server-side)', async ({ page }) => {
  await openEnglish(page);
  await goTo(page, 'Chat');
  const chat = page.getByRole('region', { name: 'Chat' });
  await expect(chat.getByRole('status')).toHaveText('Connected');
  const box = chat.getByRole('textbox', { name: /Type a message/ });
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
