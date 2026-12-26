// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, goToConnections, goToSettings, openEnglish, watchErrors } from './helpers';

test('learning page: three tabs, a proposal tested, approved in the dialog and undone (round 11)', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Self-learning');
  // Nothing waits, so "Eve remembers" opens first (H1).
  await expect(page.getByRole('tab', { name: /Eve remembers/ })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByText('Eve does not remember anything yet.')).toBeVisible();
  await expectAccessibleBasics(page);

  await page.getByRole('tab', { name: /Waiting for you/ }).click();
  await expect(page.getByText('No proposal is waiting for you.')).toBeVisible();
  await page.getByText('Write a proposal yourself').click();
  await page.getByLabel('Proposal title').fill('E2E check list');
  await page.getByLabel('Target note').fill('skills/e2e-check.md');
  await page.getByLabel('New content (Markdown)').fill('1. Back up\n2. Check the backup');
  await page.getByRole('button', { name: 'Create proposal' }).click();
  const card = page.getByRole('article', { name: 'E2E check list' });
  await expect(card.getByRole('button', { name: 'Approve' })).toBeDisabled();
  await expect(page.getByRole('tab', { name: /Waiting for you/ })).toContainText('1');
  await expectAccessibleBasics(page);

  // H4: test first; Approve opens the Eve One dialog naming the file (H5).
  await card.getByRole('button', { name: 'Test' }).click();
  await expect(card.getByText('Test passed', { exact: true })).toBeVisible();
  await card.getByRole('button', { name: 'Approve' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Approve "E2E check list"?' });
  await expect(dialog.getByText('skills/e2e-check.md')).toBeVisible();
  await expectAccessibleBasics(page);
  await dialog.getByRole('button', { name: 'Approve and apply' }).click();
  await expect(page.getByText('Proposal applied.')).toBeVisible();
  await page.getByText('Handled (1)').click();
  await card.getByRole('button', { name: 'Undo' }).click();
  await expect(page.getByText('Proposal undone.')).toBeVisible();

  // H6, M12: switch off next to the status, then back on, so the rest of the suite learns as before.
  const learning = page.getByRole('switch', { name: 'Self-learning' });
  // The switch follows the server's answer, so click and wait rather than uncheck()/check().
  await learning.click();
  await expect(learning).not.toBeChecked();
  await expect(page.getByText('Off', { exact: true })).toBeVisible();
  await expectAccessibleBasics(page);
  await learning.click();
  await expect(learning).toBeChecked();
  await expect(page.getByText('On', { exact: true })).toBeVisible();
  await goTo(page, 'Overview');
  done();
});

test('tools in Settings, MCP connections in two tabs, channels on their own screen', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goTo(page, 'Chat');
  const chat = page.getByRole('region', { name: 'Chat', exact: true });
  await expect(chat.getByRole('button', { name: 'Tools', exact: true })).toHaveCount(0);
  // Tool calls in chat are on by default since v0.0.3 (B1): the chat panel has its Tools section
  // with the way to Settings. (Before, this checked the section was absent, which also passed
  // by luck when it ran before the provider list arrived.)
  await expect(
    page.getByRole('complementary', { name: 'About this chat' }).getByRole('link', { name: 'Manage tools' }),
  ).toBeVisible();
  // The admin screens are sections of Settings (M9.2 UI review G3).
  await goToSettings(page, 'Tools');
  await expect(page.getByRole('tab', { name: /Tools/ })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('switch', { name: 'Enable Read a web page' })).toBeVisible();
  await expectAccessibleBasics(page);
  await page.getByRole('tab', { name: /Plugins/ }).click();
  await expect(page.getByRole('button', { name: 'Rescan' })).toBeVisible();
  await expectAccessibleBasics(page);
  // "MCP connections" has two tabs, channels and webhooks are screens of their own (M12 03/12).
  await goToConnections(page, 'MCP library');
  await expect(page.getByRole('region', { name: 'MCP library' })).toBeVisible();
  // A read-only catalog server is added in one step (no token, no TOTP); nothing is contacted
  // until "Connect" is pressed.
  const learn = page.locator('.conn-card').filter({ hasText: 'Microsoft Learn' }).last();
  await learn.getByRole('button', { name: 'Add' }).click();
  await page.getByRole('form', { name: 'Add Microsoft Learn' }).getByRole('button', { name: 'Add' }).click();
  await expect(learn.getByText('added', { exact: true })).toBeVisible();
  await goToConnections(page, 'Connected');
  const mine = page.getByRole('region', { name: 'Connected' });
  // One tab per connection (v0.1.19): open the tab of the server just added.
  await mine.getByRole('tab', { name: 'Microsoft Learn' }).click();
  await expect(mine.getByRole('article', { name: 'Microsoft Learn' })).toBeVisible();
  await expect(mine.getByText('Default: Read only')).toBeVisible();
  await expectAccessibleBasics(page);
  await mine.getByRole('button', { name: 'Delete Microsoft Learn' }).click();
  await mine.getByRole('group').getByRole('button', { name: 'Delete' }).click();
  await expect(mine.getByText('No MCP server yet', { exact: false })).toBeVisible();
  await goTo(page, 'Messaging channels');
  // One tab per channel (layout like ma_nguon-mau, 26/11).
  await expect(page.getByRole('tab', { name: 'Telegram' })).toHaveAttribute('aria-selected', 'true');
  const telegram = page.getByRole('tabpanel');
  await expect(telegram.getByText('not set up')).toBeVisible();
  await expect(telegram.getByRole('switch', { name: 'Turn Telegram on or off' })).toBeDisabled();
  // A token is write-only and needs the password or PIN (no TOTP since M12): never sent without it.
  // v0.1.24: a token without its bot id is refused before the password is asked.
  await telegram.getByLabel('Bot token').fill('a'.repeat(35));
  await telegram.getByRole('button', { name: 'Save and turn on' }).click();
  await expect(telegram.getByText(/including the digits before the colon/)).toBeVisible();
  await expect(telegram.getByRole('form', { name: 'Confirm' })).toHaveCount(0);
  await telegram.getByLabel('Bot token').fill(`123456789:${'a'.repeat(30)}`);
  await telegram.getByRole('button', { name: 'Save and turn on' }).click();
  const confirm = telegram.getByRole('form', { name: 'Confirm' });
  await expect(confirm).toBeVisible();
  await expect(confirm.getByLabel('Password or PIN')).toBeVisible();
  await expectAccessibleBasics(page);
  await telegram.getByRole('button', { name: 'Cancel' }).click();
  // Messenger is no owner channel any more (v0.1.14): Pages connect in the Meta card.
  await expect(page.getByRole('tab', { name: 'Messenger' })).toHaveCount(0);
  await page.getByRole('tab', { name: 'Personal Zalo' }).click();
  // Zalo personal is always deployed since v0.1.0 (the sidecar is always there, as in ma_nguon-mau):
  // the tab shows the owner field instead of "not deployed".
  await expect(page.getByRole('tabpanel').getByText('Owner account')).toBeVisible();
  await expect(page.getByRole('tabpanel').getByText('not deployed', { exact: true })).toHaveCount(0);
  done();
});
