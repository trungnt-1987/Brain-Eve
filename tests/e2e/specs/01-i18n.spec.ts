// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, watchErrors } from './helpers';

test('language: Vietnamese by default, English on request, choice survives reload', async ({
  page,
}) => {
  const done = watchErrors(page);
  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('lang', 'vi');
  await expect(page.getByRole('heading', { name: /^Chào buổi (sáng|chiều|tối), anh /i })).toBeVisible();
  await expectAccessibleBasics(page);

  // The language is a VI/EN button at the foot of the sidebar (M12).
  await page.getByRole('button', { name: /^Ngôn ngữ: Tiếng Việt/ }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.getByRole('heading', { name: /^Good (morning|afternoon|evening), /i })).toBeVisible();
  await expect(
    page.getByRole('navigation', { name: 'Main navigation' }).getByRole('link', { name: 'Work with Eve', exact: true }),
  ).toBeVisible();

  await page.reload();
  await expect(page.getByRole('heading', { name: /^Good (morning|afternoon|evening), /i })).toBeVisible();
  await expectAccessibleBasics(page);

  await page.getByRole('button', { name: /^Language: English/ }).click();
  await expect(page.getByRole('heading', { name: /^Chào buổi (sáng|chiều|tối), anh /i })).toBeVisible();
  done();
});
