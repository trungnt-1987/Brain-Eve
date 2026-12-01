// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, openAccountMenu, watchErrors } from './helpers';

test('language: Vietnamese by default, English on request, choice survives reload', async ({
  page,
}) => {
  const done = watchErrors(page);
  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('lang', 'vi');
  await expect(page.getByRole('heading', { name: /^Chào buổi (sáng|chiều|tối), anh /i })).toBeVisible();
  await expectAccessibleBasics(page);

  // The language is in the account menu at the foot of the sidebar (M9.2 UI review G1).
  await (await openAccountMenu(page)).getByRole('combobox', { name: 'Ngôn ngữ' }).selectOption('en');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.getByRole('heading', { name: /^Good (morning|afternoon|evening), /i })).toBeVisible();
  await expect(
    page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Chat', exact: true }),
  ).toBeVisible();

  await page.reload();
  await expect(page.getByRole('heading', { name: /^Good (morning|afternoon|evening), /i })).toBeVisible();
  await expectAccessibleBasics(page);

  await (await openAccountMenu(page)).getByRole('combobox', { name: 'Language' }).selectOption('vi');
  await expect(page.getByRole('heading', { name: /^Chào buổi (sáng|chiều|tối), anh /i })).toBeVisible();
  done();
});
