// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { createHmac } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { expect, type Locator, type Page } from '@playwright/test';

export const PASSWORD = 'E2e-only-Passw0rd-not-real';
const OWNER_FILE = fileURLToPath(new URL('../.e2e/data/e2e-owner.json', import.meta.url));

export function owner(): { username: string; totp_secret: string } {
  return JSON.parse(readFileSync(OWNER_FILE, 'utf-8'));
}

function base32(secret: string): Buffer {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const ch of secret.replace(/=+$/, '').toUpperCase()) {
    const v = alphabet.indexOf(ch);
    if (v < 0) throw new Error('bad base32');
    bits += v.toString(2).padStart(5, '0');
  }
  const bytes = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) bytes.push(parseInt(bits.slice(i, i + 8), 2));
  return Buffer.from(bytes);
}

/** RFC 6238 code (SHA-1, 30 s, 6 digits) for the given time step. */
export function totp(secret: string, step = Math.floor(Date.now() / 30_000)): string {
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));
  const mac = createHmac('sha1', base32(secret)).update(counter).digest();
  const offset = mac[mac.length - 1] & 0x0f;
  const code = (mac.readUInt32BE(offset) & 0x7fffffff) % 1_000_000;
  return code.toString().padStart(6, '0');
}

/** Wrong code that is guaranteed not to match the current window. */
export function wrongTotp(secret: string): string {
  const now = Math.floor(Date.now() / 30_000);
  const valid = new Set([-1, 0, 1].map((d) => totp(secret, now + d)));
  for (let n = 0; ; n++) {
    const candidate = n.toString().padStart(6, '0');
    if (!valid.has(candidate)) return candidate;
  }
}

/** Open the drawer on a phone (it holds the whole menu, behind "More" in the bottom bar). */
async function openDrawer(page: Page): Promise<void> {
  const more = page
    .getByRole('navigation', { name: /^(Quick navigation|Điều hướng nhanh)$/ })
    .getByRole('button', { name: /^(More, open the full menu|Thêm, mở toàn bộ menu)$/ });
  if ((await more.isVisible()) && (await more.getAttribute('aria-expanded')) !== 'true') await more.click();
}

/** Open the account menu at the foot of the sidebar (M9.2 UI review G1): Settings, light/dark,
 * hide, language, lock, sign out. */
export async function openAccountMenu(page: Page): Promise<Locator> {
  await openDrawer(page);
  const menu = page.getByRole('group', { name: /^(Account menu|Menu tài khoản)$/ });
  if (!(await menu.isVisible()))
    await page.getByRole('button', { name: /(open the account menu|mở menu tài khoản)$/ }).click();
  await expect(menu).toBeVisible();
  return menu;
}

/** Switch the UI language and wait until the page shows it. */
export async function useEnglish(page: Page): Promise<void> {
  // VI/EN button at the foot of the sidebar (M12).
  if ((await page.locator('html').getAttribute('lang')) !== 'en') {
    await openDrawer(page);
    await page.getByRole('button', { name: /^Ngôn ngữ: Tiếng Việt/ }).click();
  }
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
}

/** Collect browser console errors and failed requests; assert none at the end. */
export function watchErrors(page: Page): () => void {
  const problems: string[] = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') problems.push(`console: ${msg.text()}`);
  });
  page.on('pageerror', (err) => problems.push(`pageerror: ${err.message}`));
  return () => expect(problems, problems.join('\n')).toEqual([]);
}

/** Follow a sidebar link; on a phone the sidebar is a drawer behind "More" in the bottom bar.
 * Settings is in the account menu (M9.2 UI review G1). */
export async function goTo(page: Page, name: string): Promise<void> {
  if (name === 'Settings' || name === 'Cài đặt') {
    const menu = await openAccountMenu(page);
    // The menu item says "General settings" / "Cài đặt chung" (Trung 30/11); the page is "Settings".
    await menu
      .getByRole('link', { name: name === 'Settings' ? 'General settings' : 'Cài đặt chung', exact: true })
      .click();
  } else {
    await openDrawer(page);
    await page
      .getByRole('navigation', { name: /^(Main navigation|Điều hướng chính)$/ })
      .getByRole('link', { name, exact: true })
      .click();
  }
  await expect(page.getByRole('heading', { level: 1, name, exact: true })).toBeVisible();
}

/** Open one tab of "Connections": MCP, Messaging channels or Webhooks (M9.2 UI review G2). */
export async function goToConnections(page: Page, tab: string): Promise<void> {
  await goTo(page, 'Connections');
  const tabs = page.getByRole('navigation', { name: 'Kinds of connection' });
  await tabs.getByRole('link', { name: tab, exact: true }).click();
  await expect(tabs.getByRole('link', { name: tab, exact: true })).toHaveAttribute('aria-current', 'page');
}

/** Open one section of Settings (M9 PR9): on a phone the section list comes first. */
export async function goToSettings(page: Page, section: string): Promise<void> {
  await goTo(page, 'Settings');
  await page
    .getByRole('navigation', { name: 'Settings sections' })
    .getByRole('link', { name: section, exact: true })
    .click();
  await expect(page.getByRole('heading', { level: 2, name: section, exact: true }).first()).toBeAttached();
}

/** Open the app in English (stored language survives reloads, like a real user's choice). */
export async function openEnglish(page: Page): Promise<void> {
  await openIn(page, 'en');
  await expect(page.getByRole('heading', { name: /^Good (morning|afternoon|evening), /i })).toBeVisible();
}

/** Open the app in Vietnamese, the owner's language (screenshots for the phone checklist, PR10c). */
export async function openVietnamese(page: Page): Promise<void> {
  await openIn(page, 'vi');
  await expect(page.getByRole('heading', { name: /^Chào buổi (sáng|chiều|tối), /i })).toBeVisible();
}

async function openIn(page: Page, language: 'en' | 'vi'): Promise<void> {
  await page.addInitScript((lang) => window.localStorage.setItem('eve.lang', lang), language);
  await page.goto('/');
  // The language is also saved for the account (M9.2) and wins over this browser's choice,
  // so set it for the account as well, the way the app does it, then load again.
  await page.evaluate(async (lang) => {
    const session = (await (await fetch('/api/auth/session')).json()) as { csrf_token: string };
    await fetch('/api/auth/display', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token },
      body: JSON.stringify({ language: lang }),
    });
  }, language);
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('lang', language);
}

/**
 * Basic accessibility checks (WCAG 2.1 A: 1.1.1, 1.3.1, 3.1.1, 4.1.2) without extra
 * dependencies: page language set, every visible form control and button has an
 * accessible name, images have alt text, ids are unique.
 */
export async function expectAccessibleBasics(page: Page): Promise<void> {
  const issues = await page.evaluate(() => {
    const out: string[] = [];
    if (!document.documentElement.lang) out.push('html without lang');
    const visible = (el: Element) => {
      const r = (el as HTMLElement).getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    };
    const named = (el: Element) => {
      const h = el as HTMLElement;
      if (h.getAttribute('aria-label')?.trim()) return true;
      const by = h.getAttribute('aria-labelledby');
      if (by && by.split(/\s+/).some((id) => document.getElementById(id)?.textContent?.trim())) return true;
      if ('labels' in h && (h as HTMLInputElement).labels?.length) {
        const labels = Array.from((h as HTMLInputElement).labels ?? []);
        if (labels.some((l) => l.textContent?.trim())) return true;
      }
      if (h.tagName === 'BUTTON' && h.textContent?.trim()) return true;
      if (h.getAttribute('title')?.trim()) return true;
      return false;
    };
    for (const el of document.querySelectorAll('input:not([type=hidden]), select, textarea, button')) {
      if (visible(el) && !named(el)) out.push(`unnamed ${el.outerHTML.slice(0, 120)}`);
    }
    for (const img of document.querySelectorAll('img')) {
      if (!img.hasAttribute('alt')) out.push(`img without alt ${img.src}`);
    }
    const ids = new Map<string, number>();
    for (const el of document.querySelectorAll('[id]')) ids.set(el.id, (ids.get(el.id) ?? 0) + 1);
    for (const [id, n] of ids) if (n > 1) out.push(`duplicate id ${id}`);
    return out;
  });
  expect(issues, issues.join('\n')).toEqual([]);
}
