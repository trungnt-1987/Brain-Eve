// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, owner, watchErrors } from './helpers';

test('language: Vietnamese by default, English on request, choice survives reload', async ({
  page,
}) => {
  const done = watchErrors(page);
  const { username } = owner();
  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('lang', 'vi');
  await expect(page.getByRole('heading', { name: `Xin chào, ${username}` })).toBeVisible();
  await expectAccessibleBasics(page);

  await page.getByRole('combobox', { name: 'Ngôn ngữ' }).selectOption('en');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.getByRole('heading', { name: `Hello, ${username}` })).toBeVisible();
  await expect(
    page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Chat', exact: true }),
  ).toBeVisible();

  await page.reload();
  await expect(page.getByRole('heading', { name: `Hello, ${username}` })).toBeVisible();
  await expectAccessibleBasics(page);

  await page.getByRole('combobox', { name: 'Language' }).selectOption('vi');
  await expect(page.getByRole('heading', { name: `Xin chào, ${username}` })).toBeVisible();
  done();
});
