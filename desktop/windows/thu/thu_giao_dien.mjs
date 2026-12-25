// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Uses the real Eve window on a GitHub Windows machine the way a person does: the first start,
// the three window buttons, closing, the PIN, the settings page, and every program that travels in
// the package. thu_goi.ps1 opens WebView2's debugging port for it with a test-only policy.
// Usage: node thu_giao_dien.mjs <first|second|update|updated> <picture folder> <program folder>
import { execFileSync } from 'node:child_process';
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';

const { chromium } = createRequire(path.join(process.cwd(), 'x.js'))('playwright-core');
const [part, pictures, program] = process.argv.slice(2);
const NEXT = '9.9.9'; // the version thu_goi.ps1 makes to update to
const PIN = '739204';
const PASSWORD = 'troi xanh may trang 27';
let failed = 0;

const errors = [];
let browser, page;
/** Take hold of the window. Again after a reload or a lock: the page tells the window of those
 * with an address the window refuses, and Playwright waits for the end of that journey for ever. */
async function attach() {
  await browser?.close();
  // noDefaults: Playwright would take the downloads for itself and keep the page "in front".
  browser = await chromium.connectOverCDP('http://127.0.0.1:9222', { timeout: 30_000, noDefaults: true });
  page = browser.contexts()[0].pages().find((one) => !one.url().includes('/api/'));
  page.setDefaultTimeout(15_000);
  page.on('pageerror', (e) => errors.push(e.message));
}
// A page that just opened still says its first words ("ready", the language) to the window.
await new Promise((done) => setTimeout(done, 3000));
await attach();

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
async function until(what, ms = 15_000, name = 'something') {
  const end = Date.now() + ms;
  for (;;) {
    const got = await what();
    if (got) return got;
    if (Date.now() > end) throw new Error(`waited too long for ${name}`);
    await sleep(250);
  }
}
const pwsh = (command) =>
  execFileSync('pwsh', ['-NoProfile', '-Command', command], { encoding: 'utf8', timeout: 30_000 }).trim();
/** The windows of Eve as Windows sees them. MainWindowHandle and the title alone are not enough:
 * the program has helper windows, and WebView2 gives its own ones the title of the page. */
const code = `using System; using System.Text; using System.Runtime.InteropServices; using System.Collections.Generic;
public static class Eve {
  delegate bool Each(IntPtr h, IntPtr x);
  [DllImport("user32.dll")] static extern bool EnumWindows(Each each, IntPtr x);
  [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
  [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);
  [DllImport("user32.dll")] static extern bool IsZoomed(IntPtr h);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int how);
  [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr h, uint what, IntPtr a, IntPtr b);
  [DllImport("user32.dll")] static extern IntPtr SendMessageTimeout(IntPtr h, uint what, IntPtr a, IntPtr b, uint how, uint ms, out IntPtr said);
  public static bool Answers(IntPtr h) { IntPtr said; return SendMessageTimeout(h, 0, IntPtr.Zero, IntPtr.Zero, 2, 3000, out said) != IntPtr.Zero; }
  public static string State(IntPtr h) { return !IsWindowVisible(h) ? "hidden" : IsIconic(h) ? "minimized" : IsZoomed(h) ? "maximized" : "normal"; }
  public static List<string> All = new List<string>();
  public static IntPtr Front, Question;
  public static IntPtr Main(uint eve) {
    IntPtr found = IntPtr.Zero; Front = IntPtr.Zero; Question = IntPtr.Zero;
    EnumWindows((h, x) => {
      uint pid; GetWindowThreadProcessId(h, out pid);
      var title = new StringBuilder(200); GetWindowText(h, title, 200);
      var kind = new StringBuilder(200); GetClassName(h, kind, 200);
      if (pid == eve || title.ToString().Contains("EveBrain")) All.Add(pid + " [" + kind + "] '" + title + "' " + State(h));
      if (pid == eve && kind.ToString() == "#32770" && IsWindowVisible(h)) Question = h;
      if (pid == eve && kind.ToString() == "Tauri Window" && title.ToString() == "EveBrain") {
        if (Front == IntPtr.Zero) Front = h;
        found = h; // the last one: a file opens in front of it
      }
      return true;
    }, IntPtr.Zero);
    return found;
  }
}`;
const library = path.join(pictures, '..', 'eve-windows.dll');
if (!existsSync(library)) {
  writeFileSync(`${library}.cs`, code);
  pwsh(`Add-Type -Path '${library}.cs' -OutputAssembly '${library}'`);
}
const ask = (what) => pwsh(`Add-Type -Path '${library}'; $h = [Eve]::Main((Get-Process EveBrain)[0].Id); ${what}`);
/** What Windows says of the main window. The page cannot tell: the debugging port keeps it "seen". */
const placed = () => ask('[Eve]::State($h)');
const windows = () => ask('[Eve]::All -join " | "');
/** Whether the program still handles its windows. */
const answers = () => ask('[Eve]::Answers($h)') === 'True';
/** The whole screen, also what Windows and WebView2 draw over the page. */
const screen = (name) =>
  console.log(
    pwsh(`Add-Type -AssemblyName System.Windows.Forms, System.Drawing; $a = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
      $p = [System.Drawing.Bitmap]::new($a.Width, $a.Height); [System.Drawing.Graphics]::FromImage($p).CopyFromScreen($a.Location, [System.Drawing.Point]::Empty, $a.Size)
      $m = [System.IO.MemoryStream]::new(); $p.Save($m, [System.Drawing.Imaging.ImageFormat]::Jpeg); 'PICTURE ${name} ' + [Convert]::ToBase64String($m.ToArray())`),
  );
/** What a click on the taskbar does to a window that was put down there. */
const fromTaskbar = () => ask('[void][Eve]::ShowWindow($h, 9)');
/** What the icon in the Start menu does while Eve runs. */
const again = () => pwsh(`Start-Process '${program}\\EveBrain.exe'`);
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
const zaloRuns = () => pwsh(`@(Get-Process node -ErrorAction SilentlyContinue | Where-Object Path -like '${program}\\*').Count`) !== '0';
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
/** Follow a link with the mouse: the web view treats what nobody pressed for differently. */
const follow = async (url, set) => {
  await page.evaluate(
    ([url, set]) => {
      const link = Object.assign(document.createElement('a'), { id: 'thu', href: url, textContent: 'Thử', ...set });
      link.style.cssText = 'position:fixed;left:300px;top:200px;width:200px;height:60px;z-index:99999;background:#fff';
      document.body.append(link);
    },
    [url, set],
  );
  await page.mouse.click(400, 230);
  await page.evaluate(() => document.getElementById('thu')?.remove());
};
const openWindow = (url) => follow(url, { target: '_blank' });

let shownFile;
if (part === 'first') {
  await check('cửa sổ mở thẳng vào lần đầu dùng, không có trang đăng nhập', async () => {
    await page.getByRole('heading', { name: /Chào mừng đến với Eve Brain|Welcome to Eve Brain/ }).waitFor();
    await page.evaluate(() => localStorage.setItem('eve.lang', 'vi'));
    await picture('1-lan-dau');
  });
  await check('nút Phóng to rồi Khôi phục', async () => {
    const before = placed();
    await page.locator('.dk-buttons button').nth(1).click();
    await until(() => placed() === 'maximized', 15_000, 'the large window');
    await page.locator('.dk-buttons button').nth(1).click();
    await until(() => placed() === 'normal');
    return before;
  });
  await check('nút Thu nhỏ, rồi mở lại từ thanh tác vụ thì thấy lại nội dung', async () => {
    await page.locator('.dk-buttons button').first().click();
    try {
      await until(() => placed() === 'minimized', 15_000, 'the window to go down');
      await sleep(1500);
      fromTaskbar();
      await until(() => placed() === 'normal', 15_000, 'the window to come back');
      if (!(await draws())) throw new Error('the page stands still');
    } catch (error) {
      const now = windows();
      again(); // the next steps need the window
      await sleep(3000);
      throw new Error(`${error.message}; ${now}; opened again: ${placed()}, draws: ${await draws()}`);
    }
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
    await page.locator('.dk-way', { hasText: 'Claude Code' }).click();
    await page.locator('.dk-way-form button, .dk-way-form .dk-meter').first().waitFor();
    await picture('2a-claude-code');
    await page.getByRole('button', { name: /Để sau|Later/ }).click();
    await page.getByRole('switch').first().waitFor();
    await picture('3-cach-chay');
    await page.getByRole('button', { name: /Bắt đầu dùng Eve|Start using Eve/ }).click();
    await page.locator('.topbar').waitFor();
    await sleep(1500);
    await picture('4-tong-quan');
  });
  await check('Claude Code tự tải về, không phải bấm gì', async () => {
    const got = await until(async () => {
      const now = (await call('GET', '/api/desktop/claude-code')).data;
      return ['ready', 'failed'].includes(now.phase) && now;
    }, 240_000, 'the download');
    if (got.phase !== 'ready') throw new Error(JSON.stringify(got));
    return `${got.size_mb} MB`;
  });
  await check('các thành phần trong gói', async () => {
    const voice = await call('GET', '/api/voice');
    const text = JSON.stringify(voice.data);
    if (!text.includes('vais1000')) throw new Error(`Piper not offered: ${text.slice(0, 400)}`);
    return 'Piper có giọng tiếng Việt';
  });
  await check('Cuộc họp: đọc một tệp ghi âm bằng ffmpeg của gói', async () => {
    const id = (await call('POST', '/api/meetings', { title: 'Họp thử', consent: true })).data.id;
    const { take } = (await call('POST', `/api/meetings/${id}/takes`)).data;
    const sent = await page.evaluate(async (url) => {
      const samples = 24_000 * 3;
      const wav = new DataView(new ArrayBuffer(44 + samples * 2));
      const word = (at, text) => [...text].forEach((c, i) => wav.setUint8(at + i, c.charCodeAt(0)));
      word(0, 'RIFF'); wav.setUint32(4, 36 + samples * 2, true); word(8, 'WAVEfmt '); wav.setUint32(16, 16, true);
      wav.setUint16(20, 1, true); wav.setUint16(22, 1, true); wav.setUint32(24, 24_000, true); wav.setUint32(28, 48_000, true);
      wav.setUint16(32, 2, true); wav.setUint16(34, 16, true); word(36, 'data'); wav.setUint32(40, samples * 2, true);
      for (let i = 0; i < samples; i++) wav.setInt16(44 + i * 2, 9000 * Math.sin(i / 9), true);
      const session = await (await fetch('/api/auth/session')).json();
      const headers = { 'Content-Type': 'application/octet-stream', 'X-CSRF-Token': session.csrf_token };
      return (await fetch(url, { method: 'PUT', headers, body: wav.buffer })).status;
    }, `/api/meetings/${id}/takes/${take}/parts/0?ms=3000`);
    if (sent !== 204) throw new Error(`the sound was not taken: ${sent}`);
    await call('POST', `/api/meetings/${id}/finish`, { takes: [{ take, parts: 1 }] });
    const done = await until(async () => {
      const now = (await call('GET', `/api/meetings/${id}`)).data;
      return ['saved', 'failed'].includes(now.status) && now;
    }, 60_000, 'the sound');
    if (done.status !== 'saved') throw new Error(JSON.stringify(done).slice(0, 300));
    return `${(await call('GET', `/api/meetings/${id}/audio`)).data} bytes`;
  });
  await check('Cuộc họp: ghi bằng micro, cửa sổ thu xuống khay vẫn ghi', async () => {
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('eve-desktop', { detail: { kind: 'open', url: '/meetings/new' } })));
    await page.getByRole('checkbox').first().click();
    await page.getByRole('button', { name: 'Bắt đầu ghi' }).click();
    await page.getByText('Đang ghi', { exact: true }).first().waitFor();
    await picture('4a-dang-ghi');
    const id = /meetings\/([0-9a-f]{32})/.exec(page.url())?.[1];
    if (!id) throw new Error(`no meeting at ${page.url()}`);
    await page.locator('.dk-buttons button.x').click();
    await until(() => placed() === 'hidden');
    await sleep(15_000);
    again();
    await until(() => placed() === 'normal');
    // Changing the language tells the window so: no question whether to leave the page.
    const questions = [];
    const heard = (dialog) => {
      questions.push(dialog.type());
      return dialog.accept();
    };
    page.on('dialog', heard);
    // Not through Playwright: see attach().
    const speaks = (text) => page.evaluate((text) => document.body.innerText.includes(text), text);
    for (const text of ['End meeting', 'Kết thúc họp']) {
      await page.evaluate(() => document.querySelector('.foot-lang').click());
      await until(() => speaks(text), 15_000, text);
      await sleep(1500);
    }
    await attach();
    if (questions.length) throw new Error(`the page asked: ${questions}`);
    // Quitting now asks first. "No" (IDNO, 7): Eve stays and the recording goes on.
    const asked = () => ask('[Eve]::Question -ne [IntPtr]::Zero') === 'True';
    await page.evaluate(() => void window.open('eve-window:quit'));
    await until(asked, 20_000, 'the question before Eve ends');
    screen('4b-hoi-truoc-khi-thoat');
    ask('[void][Eve]::PostMessage([Eve]::Question, 0x111, [IntPtr]7, [IntPtr]::Zero)');
    await until(() => !asked());
    await page.getByRole('button', { name: 'Kết thúc họp' }).click();
    await page.getByRole('button', { name: 'Kết thúc', exact: true }).click();
    const done = await until(async () => {
      const now = (await call('GET', `/api/meetings/${id}`)).data;
      return ['saved', 'failed'].includes(now.status) && now;
    }, 60_000, 'the sound');
    if (done.status !== 'saved' || done.duration_ms < 14_000) throw new Error(JSON.stringify(done).slice(0, 300));
    return `${Math.round(done.duration_ms / 1000)} s`;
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
    shownFile = encodeURIComponent(await upload('ảnh thử.png', dot));
    await openWindow(`/api/files/raw?path=${shownFile}`);
    const shown = await until(() => pages().find((one) => one !== page && one.url().includes('/api/files/raw')));
    await sleep(1500);
    if (!pages().includes(shown)) throw new Error('it closed by itself');
    ask('[void][Eve]::PostMessage([Eve]::Front, 16, 0, 0)');
    await until(() => !pages().includes(shown), 15_000, 'it to close');
    if (!answers()) throw new Error('the program stands still');
  });
  const downloads = path.join(process.env.USERPROFILE, 'Downloads');
  const arrives = (name) => {
    const saved = path.join(downloads, name);
    return until(() => existsSync(saved) && readFileSync(saved, 'utf8') === 'Xin chào' && saved, 15_000, 'the file').catch((error) => {
      screen('man-hinh');
      throw new Error(`${error.message}; answers: ${answers()}; in Downloads: ${existsSync(downloads) ? readdirSync(downloads).join(', ') : 'no folder'}; windows: ${windows()}`);
    });
  };
  await check('tải một tệp ngay trong cửa sổ chính', async () => {
    const at = encodeURIComponent(await upload('tải thử.txt', Buffer.from('Xin chào').toString('base64')));
    await follow(`/api/files/raw?path=${at}&download=true`, { download: '' });
    return arrives('tải thử.txt');
  });
  await check('tệp chỉ để lưu thì vào thư mục Downloads, không để lại cửa sổ trống', async () => {
    const before = pages().length;
    const at = encodeURIComponent(await upload('báo cáo thử.txt', Buffer.from('Xin chào').toString('base64')));
    await openWindow(`/api/files/raw?path=${at}&download=true`);
    const saved = await arrives('báo cáo thử.txt');
    await until(() => pages().length === before, 15_000, 'the empty window to close');
    await page.locator('.topbar').waitFor();
    if (readdirSync(downloads).some((name) => name.includes('(1)'))) throw new Error('saved twice');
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
    await page.evaluate(() => window.location.reload());
    await sleep(5000);
    await attach();
    await page.locator('.topbar').waitFor();
    await openWindow(`/api/files/raw?path=${shownFile}`);
    await until(() => pages().length === 2, 15_000, 'the file window');
    const at = await page.locator('.topbar-actions button').last().boundingBox();
    await page.mouse.click(at.x + at.width / 2, at.y + at.height / 2);
    await sleep(1500);
    await attach(); // the page has told the window that it is locked
    await page.locator('.pin-input').waitFor();
    await until(() => pages().length === 1, 15_000, 'the file window to close'); // the files close with the lock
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
if (part === 'update') {
  await check('Kiểm tra bản mới, xem Có gì mới', async () => {
    await page.locator('.pin-input').waitFor();
    await page.keyboard.type(PIN, { delay: 40 });
    await page.locator('.topbar').waitFor();
    await call('PATCH', '/api/desktop', { close: 'tray' });
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('eve-desktop', { detail: { kind: 'settings' } })));
    await page.getByRole('button', { name: 'Kiểm tra bản mới' }).click();
    await page.locator('.nudge-band.dk-update').waitFor();
    await sleep(500);
    await picture('8-co-ban-moi');
    await page.locator('.nudge-band.dk-update').getByRole('button', { name: 'Có gì mới' }).click();
    await page.getByRole('dialog').waitFor();
    await sleep(300);
    await picture('9-co-gi-moi');
  });
  await check('Cập nhật ngay: Eve tải, đóng rồi tự mở lại', async () => {
    await page.getByRole('dialog').getByRole('button', { name: 'Cập nhật ngay' }).click();
    await page.getByRole('progressbar').first().waitFor();
    await picture('10-dang-cap-nhat');
  });
}
if (part === 'updated') {
  await check('bản mới giữ mã PIN, dữ liệu và cài đặt', async () => {
    await page.locator('.pin-input').waitFor();
    await page.keyboard.type(PIN, { delay: 40 });
    await page.locator('.topbar').waitFor();
    const { data } = await call('GET', '/api/desktop');
    if (data.version !== NEXT || data.level !== 'save') throw new Error(JSON.stringify(data));
    await page.evaluate(() => window.dispatchEvent(new CustomEvent('eve-desktop', { detail: { kind: 'settings' } })));
    await page.getByText(`Phiên bản ${NEXT}`).waitFor();
    await page.getByRole('button', { name: 'Kiểm tra bản mới' }).click();
    await page.getByText(/Không có bản mới/).waitFor();
    await sleep(300);
    await picture('11-da-cap-nhat');
  });
  await check('nút đóng khi chọn Thoát hẳn', async () => {
    await call('PATCH', '/api/desktop', { close: 'quit' });
    await page.locator('.dk-buttons button.x').click({ noWaitAfter: true });
  });
}
if (errors.length) console.log(`Lỗi trong trang: ${errors.join(' | ')}`);
console.log(failed ? `${failed} mục không đạt` : 'Đạt hết');
process.exit(failed ? 1 : 0);
