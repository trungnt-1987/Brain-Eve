// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Uses the real Eve window on a GitHub Windows machine the way a person does: the first start,
// the three window buttons, closing, the PIN, the settings page, and every program that travels in
// the package. thu_goi.ps1 opens WebView2's debugging port for it with a test-only policy.
// Usage: node thu_giao_dien.mjs <first|second> <picture folder>
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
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
const pwsh = (command) =>
  execFileSync('pwsh', ['-NoProfile', '-Command', command], { encoding: 'utf8', timeout: 30_000 }).trim();
/** By its title: MainWindowHandle may be a helper window of the same program. */
const user32 = `$m = '[DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern '
    Add-Type -Name W -Namespace U -MemberDefinition ($m + 'System.IntPtr FindWindow(string kind, string title);' +
      $m + 'bool IsIconic(System.IntPtr h);' + $m + 'bool IsZoomed(System.IntPtr h);' +
      $m + 'bool IsWindowVisible(System.IntPtr h);' + $m + 'bool ShowWindow(System.IntPtr h, int how);')
    $h = [U.W]::FindWindow([NullString]::Value, 'Eve Brain')`;
/** What Windows says of the main window. The page cannot tell: the debugging port keeps it "seen". */
const placed = () =>
  pwsh(`${user32}
    if (-not [U.W]::IsWindowVisible($h)) { 'hidden' } elseif ([U.W]::IsIconic($h)) { 'minimized' } elseif ([U.W]::IsZoomed($h)) { 'maximized' } else { 'normal' }`);
/** What a click on the taskbar does to a window that was put down there. */
const fromTaskbar = () =>
  pwsh(`${user32}
    [void][U.W]::ShowWindow($h, 9)`);
/** Whether the page draws again: ten frames in a row. */
const draws = () =>
  page.evaluate(
    () =>
      new Promise((done) => {
        let left = 10;
        const frame = () => (left-- ? requestAnimationFrame(frame) : done(true));
        requestAnimationFrame(frame);
        setTimeout(() => done(false), 5000);
      }),
  );
const zaloRuns = () => pwsh(`@(Get-Process node -ErrorAction SilentlyContinue | Where-Object Path -like '*EveOne.EveBrain*').Count`) !== '0';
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
      const text = await answer.text();
      const type = answer.headers.get('content-type') ?? '';
      return { status: answer.status, data: text && type.includes('json') ? JSON.parse(text) : text.length };
    },
    [method, url, body ?? null],
  );
/** Put a file in the owner's folder the way the Files screen does. Returns its path. */
const upload = (name, base64) =>
  page.evaluate(
    async ([name, base64]) => {
      const session = await (await fetch('/api/auth/session')).json();
      const answer = await fetch(`/api/files/upload?name=${encodeURIComponent(name)}`, {
        method: 'POST',
        headers: { 'X-CSRF-Token': session.csrf_token },
        body: Uint8Array.from(atob(base64), (c) => c.charCodeAt(0)),
      });
      const said = await answer.json();
      if (answer.status !== 201) throw new Error(JSON.stringify(said));
      return said.path;
    },
    [name, base64],
  );
const openWindow = (url) => page.evaluate((url) => void window.open(url), url);

if (part === 'first') {
  await check('cửa sổ mở thẳng vào lần đầu dùng, không có trang đăng nhập', async () => {
    await page.getByRole('heading', { name: /Chào mừng đến với Eve Brain|Welcome to Eve Brain/ }).waitFor();
    await page.evaluate(() => localStorage.setItem('eve.lang', 'vi'));
    await picture('1-lan-dau');
  });
  await check('nút Phóng to rồi Khôi phục', async () => {
    const before = placed();
    await page.locator('.dk-buttons button').nth(1).click();
    await until(() => placed() === 'maximized');
    await page.locator('.dk-buttons button').nth(1).click();
    await until(() => placed() === 'normal');
    return before;
  });
  await check('nút Thu nhỏ, rồi mở lại từ thanh tác vụ thì thấy lại nội dung', async () => {
    await page.locator('.dk-buttons button').first().click();
    try {
      await until(() => placed() === 'minimized');
      await sleep(1500);
    } finally {
      fromTaskbar(); // whatever happened: the next steps need the window
    }
    await until(() => placed() === 'normal');
    if (!(await draws())) throw new Error('the page stands still');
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
    if (!zaloRuns()) throw new Error('its program is not there');
    await call('PUT', '/api/channels/zalo_personal/enabled', { enabled: false });
    await until(() => !zaloRuns(), 90_000); // it stays a minute after its last use
    return made.slice(0, 160);
  });
  await check('ảnh mở ở cửa sổ riêng', async () => {
    const dot = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
    const at = encodeURIComponent(await upload('ảnh thử.png', dot));
    await openWindow(`/api/files/raw?path=${at}`);
    const shown = await until(() => pages().find((one) => one !== page && one.url().includes('/api/files/raw')));
    await sleep(1500);
    if (!pages().includes(shown)) throw new Error('it closed by itself');
    return `${pages().length} cửa sổ`;
  });
  await check('tệp chỉ để lưu thì vào thư mục Downloads, không để lại cửa sổ trống', async () => {
    const before = pages().length;
    const at = encodeURIComponent(await upload('báo cáo thử.txt', Buffer.from('Xin chào').toString('base64')));
    await openWindow(`/api/files/raw?path=${at}&download=true`);
    const saved = path.join(process.env.USERPROFILE, 'Downloads', 'báo cáo thử.txt');
    await until(() => existsSync(saved) && readFileSync(saved, 'utf8') === 'Xin chào');
    await until(() => pages().length === before);
    await page.locator('.topbar').waitFor();
    return saved;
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
    await until(() => placed() === 'hidden');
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
