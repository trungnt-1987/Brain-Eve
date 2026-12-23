// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Kênh nhắn tin > Zalo cá nhân with several accounts (M12a, like ma_nguon-mau's "Zalo Agent
// MCP"). The E2E stack has no Zalo sidecar, so the test plays it: the channel list says the
// sidecar is deployed and the account endpoints answer from a small in-page fake. It checks the
// warning, that the sidecar secret and webhook stay hidden, the QR dialog over the dimmed page
// and the account list, and saves screenshots for the owner's review.
import { expect, test, type Page, type Route } from '@playwright/test';

import { axeProblems } from './a11y';
import { goTo, openVietnamese, watchErrors } from './helpers';

const SHOTS = 'screenshots/zalo';
// A made-up 29x29 pattern, not a real login code: it only shows where the QR code sits.
const QR =
  'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAB0AAAAdCAAAAABz+DjTAAAAtElEQVR4nGVSBxKAMAzi/5+OgzCq1esKDWQAGnN/zw/N3D7jXQggbm8xOnP/AnVrK9/yNPO18m4KKKQZ8LuNNpDyFL3AweHEpl5Ws6FQuBJDs9ErlihGKw2KczGRLf9FF6gOiv/HBPtXkaJoUNzoOulBSmsvq9y+U5piPh8mo0j82wYuSVql1KpqpT195OwdXr9jKt4porSsZXTXJTsmPKwJti3KTbWC8ori0NYRnv2VhHK6AOHXd5e0+pNMAAAAAElFTkSuQmCC';

type Account = Record<string, unknown> & { id: string };

function account(id: string, extra: Record<string, unknown>): Account {
  return { id, nickname: '', zalo_name: '', chat: false, state: 'logged_out', login_running: false, qr: null, reason: null, ...extra };
}

async function fakeSidecar(page: Page): Promise<{ accounts: Account[] }> {
  const fake = {
    accounts: [
      account('a1b2c3d4e5f6', { nickname: 'Zalo bán hàng', zalo_name: 'Trung Shop', chat: true, state: 'logged_in' }),
      account('0123456789ab', { nickname: 'Kho', zalo_name: 'Kho Hà Nội', state: 'logged_out', reason: 'session_expired' }),
    ],
  };
  let polls = 0;
  await page.route(/\/api(\/b\/[a-z0-9]{8})?\/channels$/, async (route: Route) => {
    try {
      const response = await route.fetch();
      const list = (await response.json()) as Record<string, unknown>[];
      for (const channel of list) {
        if (channel.id === 'zalo_personal') Object.assign(channel, { available: true, enabled: true, missing_secrets: [] });
      }
      await route.fulfill({ response, json: list });
    } catch {
      // The page closed while the list was reloading (end of the test).
    }
  });
  await page.route(/\/channels\/zalo_personal\/accounts(\/.*)?$/, async (route: Route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/^.*\/accounts/, '');
    const method = request.method();
    if (method === 'GET' && path === '') return route.fulfill({ json: fake.accounts });
    if (method === 'POST' && path === '') {
      const body = request.postDataJSON() as { nickname: string; accept_risk: boolean };
      expect(body.accept_risk).toBe(true);
      const added = account('ffffffffffff', { nickname: body.nickname, login_running: true });
      fake.accounts.push(added);
      return route.fulfill({ status: 201, json: added });
    }
    const found = fake.accounts.find((a) => path.startsWith(`/${a.id}`));
    if (!found) return route.fulfill({ status: 404, json: { error: { code: 'not_found', message: 'x' } } });
    if (method === 'GET') {
      // The login moves on with each poll: QR, scanned, then logged in.
      polls += 1;
      if (found.id === 'ffffffffffff') {
        if (polls <= 3) Object.assign(found, { state: 'qr', qr: QR });
        else if (polls === 4) Object.assign(found, { state: 'scanned', qr: null });
        else Object.assign(found, { state: 'logged_in', login_running: false, zalo_name: 'Trung CSKH' });
      }
      return route.fulfill({ json: found });
    }
    if (method === 'PUT' && path.endsWith('/name')) {
      found.nickname = (request.postDataJSON() as { nickname: string }).nickname;
      return route.fulfill({ json: found });
    }
    if (method === 'POST' && path.endsWith('/cancel')) return route.fulfill({ json: found });
    return route.fulfill({ json: found });
  });
  return fake;
}

test('zalo personal: several accounts, QR dialog over the dimmed page', async ({ page }) => {
  test.setTimeout(60_000);
  const done = watchErrors(page);
  await page.setViewportSize({ width: 1280, height: 900 });
  await fakeSidecar(page);
  await openVietnamese(page);
  await goTo(page, 'Kênh nhắn tin');
  await page.getByRole('tab', { name: 'Zalo cá nhân' }).click();
  const panel = page.getByRole('tabpanel');

  await expect(panel.getByText(/Tuyệt đối không sử dụng với mục đích Spam/)).toBeVisible();
  await expect(panel.getByText('Webhook (nâng cao)')).toHaveCount(0);
  await expect(panel.getByLabel('Sidecar secret')).toHaveCount(0);
  await expect(panel.getByText('Tài khoản chủ', { exact: true })).toBeVisible();
  const list = panel.getByRole('region', { name: 'Tài khoản Zalo' });
  await expect(list.getByRole('listitem')).toHaveCount(2);
  await expect(list.getByText('Chat với Eve', { exact: true })).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/1-danh-sach.png`, fullPage: true });
  expect(await axeProblems(page, 'zalo accounts')).toEqual([]);

  // Rename in place.
  await list.getByRole('button', { name: 'Đổi tên Kho' }).click();
  const input = list.getByRole('textbox', { name: 'Đổi tên Kho' });
  await input.fill('Kho tổng');
  await page.screenshot({ path: `${SHOTS}/2-doi-ten.png` });
  await input.press('Enter');
  await expect(list.getByText('Kho tổng')).toBeVisible();

  // Add: warning and nickname first, then the QR code, then done.
  await list.getByRole('button', { name: 'Thêm tài khoản' }).click();
  const dialog = page.getByRole('dialog', { name: 'Kết nối Zalo cá nhân' });
  await expect(dialog.getByText(/Tuyệt đối không sử dụng/)).toBeVisible();
  await dialog.getByLabel('Tên gợi nhớ (tuỳ chọn)').fill('Zalo CSKH');
  await page.screenshot({ path: `${SHOTS}/3-hop-them.png` });
  expect(await axeProblems(page, 'zalo dialog')).toEqual([]);
  await dialog.getByRole('button', { name: 'Tôi hiểu rủi ro, hiện mã QR' }).click();
  await expect(dialog.getByRole('img', { name: 'Mã QR đăng nhập Zalo' })).toBeVisible();
  await expect(dialog.getByText(/biểu tượng QR góc trên/)).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/4-ma-qr.png` });
  expect(await axeProblems(page, 'zalo QR')).toEqual([]);
  await expect(dialog.getByText(/Đã quét/)).toBeVisible({ timeout: 10_000 });
  await expect(dialog.getByText('Đã kết nối Zalo CSKH.')).toBeVisible({ timeout: 10_000 });
  await page.screenshot({ path: `${SHOTS}/5-da-ket-noi.png` });
  await expect(dialog).toHaveCount(0, { timeout: 5_000 });
  await expect(list.getByRole('listitem')).toHaveCount(3);
  await page.screenshot({ path: `${SHOTS}/6-ba-tai-khoan.png`, fullPage: true });

  // Phone width (v0.1.29): the channels are chips there, not tabs, so the list stands on its own;
  // the same dialog comes up as a sheet that fits.
  await page.setViewportSize({ width: 390, height: 844 });
  await page
    .getByRole('region', { name: 'Tài khoản Zalo' })
    .getByRole('button', { name: 'Thêm tài khoản' })
    .click();
  await expect(dialog).toBeVisible();
  await page.screenshot({ path: `${SHOTS}/7-dien-thoai.png` });
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  done();
});
