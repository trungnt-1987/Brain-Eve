// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//
// Black-box security checks through the same proxy path the browser uses (EVE-055,
// OWASP ASVS 4.0.3 V3 session, V4 access control, V5 output encoding, V13 API, V14 headers).
import { expect, request as apiRequest, test } from '@playwright/test';

import { goTo, openEnglish, owner, PASSWORD, wrongTotp } from './helpers';

const API = process.env.E2E_BASE_URL ?? 'http://127.0.0.1:5173';
const DIRECT = 'http://127.0.0.1:8000';

test('API refuses anonymous access to private data', async () => {
  const anon = await apiRequest.newContext({ baseURL: API, storageState: undefined });
  for (const path of [
    '/api/auth/session',
    '/api/brain/notes',
    '/api/chat/conversations',
    // Cài đặt (M9 PR9): devices, the security log and its CSV, server facts.
    '/api/auth/sessions',
    '/api/auth/security-log',
    '/api/auth/security-log.csv',
    '/api/system/about',
  ]) {
    const res = await anon.get(path);
    expect(res.status(), path).toBe(401);
  }
  await anon.dispose();
});

test('hardening headers on API responses, no server banner', async () => {
  const anon = await apiRequest.newContext({ baseURL: DIRECT });
  const res = await anon.get('/api/health', { headers: { Host: '127.0.0.1:8000' } });
  expect(res.ok()).toBeTruthy();
  const h = res.headers();
  expect(h['content-security-policy']).toContain("default-src 'self'");
  expect(h['content-security-policy']).toContain("frame-ancestors 'none'");
  expect(h['x-content-type-options']).toBe('nosniff');
  expect(h['x-frame-options']).toBe('DENY');
  expect(h['referrer-policy']).toBe('no-referrer');
  expect(h['server']).toBeUndefined();
  expect(Object.keys(await res.json()).sort()).toEqual(['status', 'version']);
  await anon.dispose();
});

test('DNS-rebinding guard: unknown Host header is rejected', async () => {
  const anon = await apiRequest.newContext({ baseURL: DIRECT });
  const res = await anon.get('/api/health', { headers: { Host: 'evil.example' } });
  expect(res.status()).toBe(400);
  await anon.dispose();
});

test('CSRF: cross-origin login is refused before credentials are checked', async () => {
  const { username, totp_secret } = owner();
  const anon = await apiRequest.newContext({ baseURL: API });
  const res = await anon.post('/api/auth/login', {
    headers: { Origin: 'https://evil.example' },
    data: { username, password: PASSWORD, totp: wrongTotp(totp_secret) },
  });
  expect(res.status()).toBe(403);
  expect((await res.json()).error?.code ?? (await res.text())).toContain('csrf_origin');
  await anon.dispose();
});

test('CSRF: signed-in state change without X-CSRF-Token is refused', async ({ page }) => {
  await openEnglish(page);
  const res = await page.request.put('/api/brain/notes/memory/csrf-probe.md', {
    headers: { Origin: API },
    data: { body: 'should not be written' },
  });
  expect(res.status()).toBe(403);
  const list = await page.request.get('/api/brain/notes');
  expect(await list.text()).not.toContain('csrf-probe');
});

test('XSS: chat and notes render untrusted HTML as text', async ({ page }) => {
  let dialogs = 0;
  page.on('dialog', (d) => {
    // Leaving a note whose words are still on their way to the server asks first (the page
    // protects them). That question is not script output, and a dismissed one cancels the
    // reload, which then waits for a page that never loads. Only script dialogs count.
    if (d.type() === 'beforeunload') {
      void d.accept();
      return;
    }
    dialogs += 1;
    void d.dismiss();
  });
  await openEnglish(page);
  await goTo(page, 'Chat with Eve');
  const payload = '<img src=x onerror="alert(1)"><script>alert(2)</script>';
  const chat = page.getByRole('region', { name: 'Chat with Eve' });
  await expect(chat.getByRole('status')).toHaveText('Connected');
  const box = chat.getByRole('textbox', { name: /Message Eve/ });
  await box.fill(payload);
  await box.press('Enter');
  await expect(chat.locator('.cx-msg-assistant').last()).toContainText('Eve E2E: <img src=x');
  // Eve's own avatar is the only image allowed in the conversation
  await expect(chat.locator('.cx-messages img:not(.eve-symbol), .cx-messages script')).toHaveCount(0);

  await goTo(page, 'Second Brain');
  await page.getByRole('button', { name: 'New note' }).click();
  const dialog = page.getByRole('dialog', { name: 'New note' });
  await dialog.getByLabel('Note name').fill('xss');
  await dialog.getByLabel('Folder').fill('memory');
  await dialog.getByRole('button', { name: 'Create' }).click();
  await expect(page.getByRole('heading', { name: 'xss' })).toBeVisible();
  await page.getByRole('textbox', { name: 'Markdown content' }).fill(`# T\n\n${payload}`);
  await page.keyboard.press('Control+s');
  await expect(page.getByText('Saved', { exact: true })).toBeVisible({ timeout: 8_000 });
  // "Saved" can still be the label of the empty note: reload only once the server holds the words.
  await expect
    .poll(async () => (await page.request.get('/api/brain/notes/memory/xss.md')).text())
    .toContain('onerror');
  // The address keeps the open note, so the reload shows it rendered.
  await page.reload();
  const article = page.getByRole('article', { name: 'Note: xss' });
  await expect(article.getByRole('heading', { name: 'T', exact: true })).toBeVisible();
  await expect(page.locator('article img, article script')).toHaveCount(0);
  expect(dialogs).toBe(0);
});

test('path traversal in the vault API is refused', async ({ page }) => {
  await openEnglish(page);
  for (const path of ['../../etc/passwd', '..%2F..%2Fetc%2Fpasswd', '.git/config']) {
    const res = await page.request.get(`/api/brain/notes/${path}`);
    expect([400, 403, 404, 422], path).toContain(res.status());
    expect(await res.text()).not.toContain('root:');
    expect(await res.text()).not.toContain('[core]');
  }
});

test('channel webhook with a wrong path token is rejected without detail', async () => {
  const anon = await apiRequest.newContext({ baseURL: API });
  const res = await anon.post('/webhooks/ch/telegram/not-the-token', { data: { update_id: 1 } });
  expect([401, 403, 404]).toContain(res.status());
  expect(await res.text()).not.toMatch(/Traceback|sqlite|token=/i);
  await anon.dispose();
});

test('wrong logins get one generic error without internal detail', async ({
  browser,
}) => {
  // Fresh context: no cookie. Uses a non-existent user so the real owner is never locked.
  const ctx = await browser.newContext({ storageState: undefined, locale: 'en-US' });
  const page = await ctx.newPage();
  await page.addInitScript(() => window.localStorage.setItem('eve.lang', 'en'));
  await page.goto('/');
  for (let i = 0; i < 3; i++) {
    await page.getByLabel('Username').fill('nobody_here');
    await page.getByLabel('Password').fill('Wrong-password-123');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('alert')).toBeVisible();
    // A wrong password never reaches the two-factor step (v0.0.3 Đợt 5, 5B).
    await expect(page.getByLabel(/Two-factor code/)).toHaveCount(0);
  }
  await expect(page.getByRole('alert')).not.toContainText('Traceback');
  await ctx.close();
});
