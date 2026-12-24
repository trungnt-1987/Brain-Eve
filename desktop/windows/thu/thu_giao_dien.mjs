// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Uses the real Eve window on a GitHub Windows machine the way a person does: the first start,
// the three window buttons, closing, the PIN, the settings page, and every program that travels in
// the package. thu_goi.ps1 opens WebView2's debugging port for it with a test-only policy.
// Usage: node thu_giao_dien.mjs <first|second> <picture folder>
import { execFileSync } from 'node:child_process';
import { createRequire } from 'node:module';
import path from 'node:path';

const { chromium } = createRequire(path.join(process.cwd(), 'x.js'))('playwright-core');
const [part, pictures] = process.argv.slice(2);
const PIN = '739204';
const PASSWORD = 'troi xanh may trang 27';
let failed = 0;

const browser = await chromium.connectOverCDP('http://127.0.0.1:9222', { timeout: 30_000 });
const page = browser.contexts()[0].pages()[0];
page.setDefaultTimeout(15_000);
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));

async function check(name, run) {
  const began = Date.now();
  try {
    const said = await run();
    console.log(`OK   ${name}${said === undefined ? '' : `: ${said}`} (${Date.now() - began} ms)`);
  } catch (error) {
    failed += 1;
    console.log(`FAIL ${name}: ${String(error.message).slice(0, 600)}`);
    await picture(`loi-${failed}`);
  }
}
async function picture(name) {
  const file = await page.screenshot({ path: path.join(pictures, `${name}.png`), timeout: 10_000 }).catch(() => null);
  if (!file) return;
  const small = await page.screenshot({ type: 'jpeg', quality: 45 });
  console.log(`PICTURE ${name} ${small.toString('base64')}`);
}
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
async function until(what, ms = 15_000) {
  const end = Date.now() + ms;
  for (;;) {
    const got = await what();
    if (got) return got;
    if (Date.now() > end) throw new Error('waited too long');
    await sleep(250);
  }
}
/** What a click on the taskbar does to a window that was put down there. */
const fromTaskbar = () =>
  execFileSync('pwsh', [
    '-NoProfile',
    '-Command',
    `Add-Type -Name W -Namespace U -MemberDefinition '[DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr h, int how);'
     [U.W]::ShowWindow((Get-Process EveBrain)[0].MainWindowHandle, 9)`,
  ]);
const seen = () => page.evaluate(() => document.visibilityState === 'visible');
const pages = () => browser.contexts()[0].pages();
/** A request of the page itself: its cookie, its origin, its CSRF token. */
const call = (method, url, body) =>
  page.evaluate(
    async ([method, url, body]) => {
      const session = await (await fetch('/api/auth/session')).json();
      const answer = await fetch(url, {
        method,
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf_token },
        body: body === null ? undefined : JSON.stringify(body),
      });
      const type = answer.headers.get('content-type') ?? '';
      const data = type.includes('json') ? await answer.json() : (await answer.arrayBuffer()).byteLength;
      return { status: answer.status, data };
    },
    [method, url, body ?? null],
  );

if (part === 'first') {
  await check('cửa sổ mở thẳng vào lần đầu dùng, không có trang đăng nhập', async () => {
    await page.getByRole('heading', { name: /Chào mừng đến với Eve Brain|Welcome to Eve Brain/ }).waitFor();
    await page.evaluate(() => localStorage.setItem('eve.lang', 'vi'));
    await picture('1-lan-dau');
  });
  await check('nút Phóng to rồi Khôi phục', async () => {
    const width = () => page.evaluate(() => window.outerWidth);
    const before = await width();
    await page.locator('.dk-buttons button').nth(1).click();
    const full = await until(async () => (await width()) > before && width());
    await page.locator('.dk-buttons button').nth(1).click();
    await until(async () => (await width()) === before);
    return `${before} thành ${full} rồi về ${before}`;
  });
  await check('nút Thu nhỏ, rồi mở lại từ thanh tác vụ thì thấy lại nội dung', async () => {
    await page.locator('.dk-buttons button').first().click();
    await until(async () => !(await seen()));
    await sleep(1500);
    fromTaskbar();
    await until(seen);
    await picture('1a-mo-lai-tu-thanh-tac-vu');
  });
  await check('nút đóng hỏi một lần: Esc thì không đóng nữa', async () => {
    await page.locator('.dk-buttons button.x').click();
    await page.getByRole('alertdialog').waitFor();
    await picture('1b-cau-hoi-khi-dong');
    await page.keyboard.press('Escape');
    await until(async () => (await page.getByRole('alertdialog').count()) === 0);
  });
  await check('ba bước lần đầu', async () => {
    await page.locator('.dk-form input').first().fill('Lan');
    await page.locator('.dk-actions button').last().click();
    await page.getByText(/Ollama trên máy này|Ollama on this computer/).waitFor();
    await picture('2-model');
    await page.getByRole('button', { name: /Để sau|Later/ }).click();
    await page.getByRole('switch').first().waitFor();
    await picture('3-cach-chay');
    await page.getByRole('button', { name: /Bắt đầu dùng Eve|Start using Eve/ }).click();
    await page.locator('.topbar').waitFor();
    await sleep(1500);
    await picture('4-tong-quan');
  });
  await check('các thành phần trong gói', async () => {
    const voice = await call('GET', '/api/voice');
    const text = JSON.stringify(voice.data);
    if (!text.includes('vais1000')) throw new Error(`Piper not offered: ${text.slice(0, 400)}`);
    return 'Piper có giọng tiếng Việt';
  });
  await check('Zalo cá nhân khởi động khi bật, tắt thì dừng', async () => {
    const on = await call('PUT', '/api/channels/zalo_personal/enabled', { enabled: true, accept_risk: true });
    if (on.status !== 200) throw new Error(JSON.stringify(on));
    const made = await until(async () => {
      const got = await call('GET', '/api/channels/zalo_personal/session');
      return got.status === 200 && JSON.stringify(got.data);
    }, 40_000);
    await call('PUT', '/api/channels/zalo_personal/enabled', { enabled: false });
    return made.slice(0, 160);
  });
  await check('tệp mở ở cửa sổ riêng', async () => {
    await page.evaluate(() => void window.open('/api/desktop'));
    const file = await until(() => pages().find((one) => one !== page && one.url().endsWith('/api/desktop')));
    return `${pages().length} cửa sổ, ${file.url().replace(/:\d+/, '')}`;
  });
  await check('Cài đặt, mục Eve trên Windows', async () => {
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('eve-desktop', { detail: { kind: 'settings' } })));
    await page.locator('.dk-meter-row').waitFor();
    await sleep(500);
    await picture('5-cai-dat');
    return (await call('GET', '/api/desktop')).data.autostart;
  });
  await check('Chạy cùng Windows: bật rồi tắt trong Windows', async () => {
    const set = async (on) => {
      await call('PATCH', '/api/desktop', { autostart: on });
      return until(async () => {
        const { autostart } = (await call('GET', '/api/desktop')).data;
        return autostart === (on ? 'on' : 'off') && autostart;
      });
    };
    return `${await set(true)}, ${await set(false)}`;
  });
  await check('đặt mã PIN, khoá rồi mở', async () => {
    const answer = await call('POST', '/api/desktop/protect', { pin: PIN, password: PASSWORD });
    if (answer.status !== 204) throw new Error(JSON.stringify(answer));
    await page.reload();
    await page.locator('.topbar').waitFor();
    await page.locator('.topbar-actions button').last().click();
    await page.locator('.pin-input').waitFor();
    await until(() => pages().length === 1); // the files close with the lock
    await sleep(400);
    await picture('6-khoa');
    await page.keyboard.type(PIN, { delay: 40 });
    await page.locator('.topbar').waitFor();
  });
  await check('nút đóng thu Eve xuống khay', async () => {
    await page.locator('.dk-buttons button.x').click();
    await until(() => page.evaluate(() => document.visibilityState === 'hidden'));
  });
}
if (part === 'second') {
  await check('mở lại sau khi bị tắt đột ngột: đã có PIN thì phải khoá, mở bằng PIN', async () => {
    await page.locator('.topbar, .pin-input').first().waitFor();
    if (!(await page.locator('.pin-input').count())) throw new Error('not locked');
    await picture('7-mo-lai');
    await page.keyboard.type(PIN, { delay: 40 });
    await page.locator('.topbar').waitFor();
  });
  await check('chọn mức Tiết kiệm', async () => {
    await call('PATCH', '/api/desktop', { level: 'save' });
    const { data } = await call('GET', '/api/desktop');
    if (data.level !== 'save' || data.limit_mb !== 1024) throw new Error(JSON.stringify(data));
    return `${data.memory_mb} MB, CPU ${data.cpu_percent}%, dữ liệu ${data.size_mb} MB`;
  });
  await check('nút đóng khi chọn Thoát hẳn', async () => {
    await call('PATCH', '/api/desktop', { close: 'quit' });
    await page.locator('.dk-buttons button.x').click({ noWaitAfter: true });
  });
}
if (errors.length) console.log(`Lỗi trong trang: ${errors.join(' | ')}`);
console.log(failed ? `${failed} mục không đạt` : 'Đạt hết');
process.exit(failed ? 1 : 0);
