// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, openEnglish, watchErrors } from './helpers';

test('chat: stream an answer, find it in history search, delete the conversation', async ({
  page,
}) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Chat');
  const chat = page.getByRole('region', { name: 'Chat' });
  await expect(chat.getByRole('status')).toHaveText('Connected');
  await expect(chat.getByRole('combobox', { name: 'Engine' })).toHaveValue('ollama');
  await expectAccessibleBasics(page);

  const box = chat.getByRole('textbox', { name: /Type a message/ });
  await box.fill('Xin chào Eve, kiểm thử E2E số một');
  await box.press('Enter');
  await expect(chat.locator('.msg-user')).toContainText('kiểm thử E2E số một');
  await expect(chat.locator('.msg-assistant').last()).toContainText(
    'Eve E2E: Xin chào Eve, kiểm thử E2E số một',
  );
  await expect(chat.locator('.msg-assistant footer').last()).toContainText('qwen3:4b');

  // Second turn in the same conversation.
  await box.fill('Câu hỏi thứ hai');
  await chat.getByRole('button', { name: 'Send' }).click();
  await expect(chat.locator('.msg-assistant').last()).toContainText('Eve E2E: Câu hỏi thứ hai');

  const history = page.getByRole('list', { name: 'Chat history' });
  await expect(history.getByRole('listitem')).toHaveCount(1);

  // Full-text search over history.
  const search = page.getByRole('searchbox', { name: 'Search history' });
  await search.fill('thứ hai');
  await search.press('Enter');
  const results = page.getByRole('list', { name: 'Search results' });
  await expect(results.locator('mark').first()).toBeVisible();
  await results.getByRole('button').first().click();
  await search.fill('');
  await search.press('Enter');

  // A new chat starts empty; the old one is still listed.
  await page.getByRole('button', { name: 'New chat' }).click();
  await expect(chat.getByText('Send Eve One your first question.')).toBeVisible();

  page.once('dialog', (d) => void d.accept());
  await history.getByRole('button', { name: 'Delete chat' }).first().click();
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
  await expect(chat.locator('.msg-assistant').last()).toContainText('Eve E2E: Persist me');
  await page.reload();
  await page.getByRole('list', { name: 'Chat history' }).getByRole('button').first().click();
  await expect(chat.locator('.msg-assistant').last()).toContainText('Eve E2E: Persist me');
});
