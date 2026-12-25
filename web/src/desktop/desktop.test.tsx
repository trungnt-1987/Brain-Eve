// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Eve for Windows: what the page says to its window, what it does with the window's news, the
// first start, the first PIN and Cài đặt > Eve trên Windows.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import type { SessionInfo } from '../api';
import { setNoSecret } from '../auth/twoFactor';
import { StepUpField } from '../components/StepUpField';
import { TotpPrompt } from '../components/TotpPrompt';
import { handleScreens, openScreen, press, say } from './bridge';
import { ClaudeMissing, ClaudeWindow } from './ClaudeWindow';
import { FirstRun } from './FirstRun';
import { ProtectDialog } from './ProtectDialog';
import { UpdateLine } from './UpdateLine';
import { WindowFrame } from './WindowFrame';
import { WindowsSection } from './WindowsSection';

vi.mock('./bridge', async (original) => ({ ...(await original<typeof import('./bridge')>()), say: vi.fn() }));

const session: SessionInfo = {
  username: 'may-ban',
  role: 'owner',
  csrf_token: 'c',
  locked: false,
  pin_set: false,
  pin_unlock: false,
  lock_minutes: 15,
  quick_unlock_days: 7,
  two_factor: false,
  desktop: true,
  no_secret: true,
  first_run: true,
};
const desktop = {
  version: '0.1.29',
  close: null,
  lock_with_windows: true,
  level: 'balanced',
  limit_mb: 2048,
  memory_mb: 412,
  cpu_percent: 0.4,
  autostart: 'off',
  home: 'C:\\Users\\Lan\\EveBrain',
  size_mb: 1229,
  pin_set: false,
};

type Answer = unknown | ((body: Record<string, unknown>) => unknown);
let answers: Record<string, Answer>;
let calls: { what: string; body: Record<string, unknown> }[];
let words: string[];

beforeEach(() => {
  window.__EVE_DESKTOP__ = true;
  words = [];
  calls = [];
  answers = { 'GET /api/desktop': desktop, 'GET /api/auth/display': { timezone: null }, 'GET /api/auth/session': { ...session, no_secret: false, pin_set: true } };
  vi.spyOn(window, 'open').mockImplementation((url) => {
    words.push(String(url));
    return null;
  });
  vi.spyOn(window.screen, 'availWidth', 'get').mockReturnValue(1920);
  vi.stubGlobal('fetch', (url: string, init: RequestInit = {}) => {
    const what = `${init.method ?? 'GET'} ${String(url).split('?')[0]}`;
    const body = init.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
    calls.push({ what, body });
    const answer = answers[what];
    if (answer === undefined) return Promise.resolve(new Response(null, { status: 204 }));
    const value = typeof answer === 'function' ? (answer as (b: unknown) => unknown)(body) : answer;
    if (value instanceof Response) return Promise.resolve(value);
    return Promise.resolve(new Response(JSON.stringify(value), { status: 200, headers: { 'Content-Type': 'application/json' } }));
  });
});
afterEach(() => {
  cleanup();
  setNoSecret(false);
  delete window.__EVE_DESKTOP__;
  window.localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const news = (detail: object) => act(() => void window.dispatchEvent(new CustomEvent('eve-desktop', { detail })));
const sent = (what: string) => calls.filter((c) => c.what === what).map((c) => c.body);
const frame = (over: Partial<SessionInfo> = {}, onLocked = vi.fn()) => {
  render(<WindowFrame session={{ ...session, ...over }} onLocked={onLocked} onSessionChange={vi.fn()} />);
  return onLocked;
};

describe('the window', () => {
  it('has the three buttons of Windows', () => {
    frame();
    for (const name of ['Thu nhỏ', 'Phóng to', 'Đóng']) fireEvent.click(screen.getByRole('button', { name }));
    expect(words).toEqual(['eve-window:minimize', 'eve-window:maximize', 'eve-window:close']);
  });

  it('says nothing in a browser', () => {
    delete window.__EVE_DESKTOP__;
    press('close');
    expect(words).toEqual([]);
  });

  it('asks once what closing means, saves the answer and does it', async () => {
    frame();
    news({ kind: 'close' });
    fireEvent.click(screen.getByRole('button', { name: 'Chạy tiếp ở khay' }));
    await waitFor(() => expect(words).toEqual(['eve-window:tray']));
    expect(sent('PATCH /api/desktop')).toEqual([{ close: 'tray' }]);
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('Escape takes the first press of the X back', () => {
    frame();
    news({ kind: 'close' });
    fireEvent.keyDown(screen.getByRole('alertdialog'), { key: 'Escape' });
    expect(words).toEqual(['eve-window:stay']);
    expect(sent('PATCH /api/desktop')).toEqual([]);
  });

  it('locks with the window, together with the windows of files', () => {
    const locked = frame({ locked: true });
    news({ kind: 'locked' });
    expect(locked).toHaveBeenCalled();
    expect(say).toHaveBeenCalledWith('locked');
    news({ kind: 'pin' });
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('can be closed for good while Eve is locked', async () => {
    frame({ locked: true });
    news({ kind: 'close' });
    fireEvent.click(screen.getByRole('button', { name: 'Thoát hẳn' }));
    await waitFor(() => expect(words).toContain('eve-window:quit'));
  });

  it('keeps a wanted screen until Eve can open it', () => {
    const open = vi.fn();
    openScreen('/tasks');
    const stop = handleScreens(open);
    expect(open).toHaveBeenCalledWith('/tasks');
    openScreen('/settings/windows');
    expect(open).toHaveBeenLastCalledWith('/settings/windows');
    stop();
  });
});

describe('the first PIN', () => {
  const fill = (pin: string, again: string, password: string, passwordAgain: string) => {
    fireEvent.change(screen.getByLabelText('Mã PIN, 6 số'), { target: { value: pin } });
    fireEvent.change(screen.getByLabelText('Nhập lại mã PIN'), { target: { value: again } });
    fireEvent.change(screen.getByLabelText('Mật khẩu Eve, từ 12 ký tự'), { target: { value: password } });
    fireEvent.change(screen.getByLabelText('Nhập lại mật khẩu'), { target: { value: passwordAgain } });
    fireEvent.click(screen.getByRole('button', { name: 'Lưu và bật khoá' }));
  };

  it('needs both twice, then comes with the password', async () => {
    const done = vi.fn();
    render(<ProtectDialog username="may-ban" onClose={vi.fn()} onDone={done} />);
    fill('739204', '739205', 'trời xanh mây trắng', 'trời xanh mây trắng');
    expect(screen.getByRole('alert').textContent).toContain('mã PIN chưa giống');
    fill('739204', '739204', 'trời xanh mây trắng', 'trời xanh');
    expect(screen.getByRole('alert').textContent).toContain('mật khẩu chưa giống');
    fill('739204', '739204', 'trời xanh mây trắng', 'trời xanh mây trắng');
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(sent('POST /api/desktop/protect')).toEqual([{ pin: '739204', password: 'trời xanh mây trắng' }]);
  });

  it('says which of the two is too easy', async () => {
    answers['POST /api/desktop/protect'] = () =>
      new Response(JSON.stringify({ error: { code: 'weak_pin', message: 'x' } }), { status: 422, headers: { 'Content-Type': 'application/json' } });
    render(<ProtectDialog username="may-ban" onClose={vi.fn()} onDone={vi.fn()} />);
    fill('123456', '123456', 'trời xanh mây trắng', 'trời xanh mây trắng');
    expect((await screen.findByRole('alert')).textContent).toContain('Mã PIN này quá dễ đoán');
  });
});

describe('confirming a step before there is a PIN', () => {
  it('asks for nothing', () => {
    setNoSecret(true);
    const change = vi.fn();
    const confirm = vi.fn();
    render(
      <>
        <StepUpField value="" onChange={change} codeLabel="Mã" />
        <TotpPrompt title="Bật toàn quyền" confirmLabel="Bật" onConfirm={confirm} onCancel={vi.fn()} />
      </>,
    );
    expect(document.querySelector('input')).toBeNull();
    expect(change).toHaveBeenCalledWith('windows');
    fireEvent.click(screen.getByRole('button', { name: 'Bật' }));
    expect(confirm).toHaveBeenCalledWith('windows');
  });
});

describe('the first start', () => {
  it('asks for the name and the zone, then how Eve runs, never for a Model', async () => {
    answers['PATCH /api/desktop'] = desktop;
    answers['POST /api/auth/welcome/done'] = session;
    const done = vi.fn();
    render(<FirstRun session={session} onDone={done} />);
    expect(screen.getByLabelText<HTMLSelectElement>('Múi giờ').value).toBe('Asia/Ho_Chi_Minh');
    fireEvent.change(screen.getByLabelText('Eve gọi người dùng là'), { target: { value: 'Lan' } });
    fireEvent.click(screen.getByRole('button', { name: 'Tiếp tục' }));

    await screen.findByRole('heading', { name: 'Eve chạy trên máy này như thế nào' });
    const auto = screen.getByRole<HTMLInputElement>('switch', { name: 'Chạy cùng Windows' });
    expect(auto.checked).toBe(true); // the owner's decision: on unless it is switched off here
    fireEvent.click(screen.getByRole('button', { name: 'Bắt đầu dùng Eve' }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(sent('PATCH /api/desktop')).toEqual([{ close: 'tray', autostart: true }]);
    expect(sent('POST /api/desktop/first-run/done')).toHaveLength(1);
    expect(say).toHaveBeenCalledWith('taskbar');
  });

  it.each([
    ['switched off here', 'off', { close: 'tray', autostart: false }],
    ['switched off here, before Windows said anything', 'unknown', { close: 'tray', autostart: false }],
    ['switched off in Windows itself', 'blocked', { close: 'tray' }],
  ])('does not start with Windows when it is %s', async (_, autostart, told) => {
    answers['GET /api/desktop'] = { ...desktop, autostart };
    answers['PATCH /api/desktop'] = desktop;
    answers['POST /api/auth/welcome/done'] = session;
    const done = vi.fn();
    render(<FirstRun session={session} onDone={done} />);
    fireEvent.click(screen.getByRole('button', { name: 'Tiếp tục' }));
    const auto = await screen.findByRole<HTMLInputElement>('switch', { name: 'Chạy cùng Windows' });
    if (autostart !== 'blocked') fireEvent.click(auto);
    await waitFor(() => expect(auto.checked).toBe(false));
    fireEvent.click(screen.getByRole('button', { name: 'Bắt đầu dùng Eve' }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(sent('PATCH /api/desktop')).toEqual([told]);
  });

  it('keeps what was chosen when one goes back', async () => {
    answers['PATCH /api/desktop'] = desktop;
    answers['POST /api/auth/welcome/done'] = session;
    const done = vi.fn();
    render(<FirstRun session={session} onDone={done} />);
    const next = () => fireEvent.click(screen.getByRole('button', { name: 'Tiếp tục' }));
    fireEvent.change(screen.getByLabelText('Eve gọi người dùng là'), { target: { value: 'Lan' } });
    fireEvent.change(screen.getByLabelText('Múi giờ'), { target: { value: 'Asia/Tokyo' } });
    next();
    for (const name of ['Chạy cùng Windows', 'Đóng cửa sổ thì thu xuống khay']) fireEvent.click(await screen.findByRole('switch', { name }));
    fireEvent.click(screen.getByRole('button', { name: 'Quay lại' }));
    expect(screen.getByLabelText<HTMLInputElement>('Eve gọi người dùng là').value).toBe('Lan');
    next();
    expect((await screen.findByRole<HTMLInputElement>('switch', { name: 'Chạy cùng Windows' })).checked).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Bắt đầu dùng Eve' }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(sent('PATCH /api/auth/display')).toEqual([{ timezone: 'Asia/Tokyo' }, { timezone: 'Asia/Tokyo' }]);
    expect(sent('PATCH /api/desktop')).toEqual([{ close: 'quit', autostart: false }]);
  });

  it('offers the zone that was saved before Eve was closed half way', async () => {
    answers['GET /api/auth/display'] = { timezone: 'Asia/Tokyo' };
    render(<FirstRun session={session} onDone={vi.fn()} />);
    await waitFor(() => expect(screen.getByLabelText<HTMLSelectElement>('Múi giờ').value).toBe('Asia/Tokyo'));
  });
});

const update = {
  version: null,
  size_mb: 0,
  done_mb: 0,
  waiting: false,
  when: null,
  phase: 'idle',
  problem: null,
  checked_at: '2026-12-24T09:00:00Z',
  check_ok: true,
  newer: [],
};
const newer = {
  ...update,
  version: '0.1.34',
  size_mb: 640,
  newer: [
    {
      tag: 'eve-v0.1.34',
      version: '0.1.34',
      commit: 'c',
      date: '2026-12-24',
      migrations: null,
      signed: true,
      sections: [{ kind: 'features', title: 'Tính năng', items: [{ title: 'Lịch tuần', summary: 'Xem việc theo tuần.' }] }],
    },
  ],
};

describe('a newer version', () => {
  const offered = async (state: object = newer) => {
    answers['GET /api/desktop/update'] = state;
    answers['POST /api/desktop/update'] = (body: { when: string }) => ({ ...newer, when: body.when });
    render(<UpdateLine />);
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
  };

  it('says nothing while this is the newest one', async () => {
    await offered(update);
    expect(screen.queryByRole('status')).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('offers it with what is new, and installs it only when asked', async () => {
    await offered();
    expect((await screen.findByRole('status')).textContent).toContain('Eve 0.1.34 đã sẵn sàng. Cài mất khoảng 1 phút, Eve sẽ mở lại.');
    fireEvent.click(screen.getByRole('button', { name: 'Có gì mới' }));
    const dialog = screen.getByRole('dialog', { name: 'Có gì mới trong Eve 0.1.34' });
    expect(dialog.textContent).toContain('Lịch tuần');
    expect(dialog.textContent).toContain('640 MB');
    fireEvent.keyDown(dialog, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(sent('POST /api/desktop/update')).toEqual([]);
    answers['GET /api/desktop/update'] = { ...newer, when: 'now', phase: 'downloading', done_mb: 160 };
    fireEvent.click(screen.getByRole('button', { name: 'Cập nhật ngay' }));
    await waitFor(() => expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('25'));
    expect(sent('POST /api/desktop/update')).toEqual([{ when: 'now' }]);
    expect(screen.queryByRole('button', { name: 'Tối nay' })).toBeNull();
    answers['GET /api/desktop/update'] = { ...newer, when: 'now', phase: 'downloading', done_mb: 640, waiting: true };
    expect(await screen.findByText(/đang ghi âm cuộc họp/, {}, { timeout: 3000 })).toBeInTheDocument();
  });

  it('"Tối nay" is said once and can be taken back', async () => {
    await offered();
    fireEvent.click(await screen.findByRole('button', { name: 'Tối nay' }));
    expect(await screen.findByText('Eve 0.1.34 sẽ được cài sau 22:00, khi không ai dùng máy.')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Bỏ hẹn' }));
    expect(await screen.findByRole('button', { name: 'Tối nay' })).toBeTruthy();
    expect(sent('POST /api/desktop/update')).toEqual([{ when: 'tonight' }, { when: null }]);
    cleanup();
    await offered({ ...newer, when: 'tonight' }); // the next start of Eve
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('stays hidden for that version, not for the next one', async () => {
    await offered();
    fireEvent.click(await screen.findByRole('button', { name: 'Ẩn thông báo của bản này' }));
    expect(screen.queryByRole('status')).toBeNull();
    cleanup();
    await offered();
    expect(screen.queryByRole('status')).toBeNull();
    cleanup();
    await offered({ ...newer, version: '0.1.35' });
    expect(await screen.findByRole('status')).toBeTruthy();
  });

  it('says once that a hidden version did not work', async () => {
    await offered();
    fireEvent.click(await screen.findByRole('button', { name: 'Ẩn thông báo của bản này' }));
    cleanup();
    await offered({ ...newer, phase: 'failed', problem: 'disk' }); // tried from the settings
    expect(await screen.findByRole('alert')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Ẩn thông báo của bản này' }));
    expect(screen.queryByRole('alert')).toBeNull();
    cleanup();
    await offered({ ...newer, phase: 'failed', problem: 'disk' });
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('says why it did not work and that Eve still runs', async () => {
    await offered({ ...newer, phase: 'failed', problem: 'disk' });
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toContain('Bản đang dùng vẫn chạy bình thường. Ổ đĩa không đủ chỗ.');
    expect(screen.getByRole('button', { name: 'Thử lại' })).toBeTruthy();
  });

  it('asks for the new terms with the button that shows them', async () => {
    await offered({ ...newer, phase: 'failed', problem: 'terms' });
    expect((await screen.findByRole('alert')).textContent).toContain('Bản này có điều khoản mới');
    expect(screen.getByRole('button', { name: 'Cập nhật ngay' })).toBeTruthy();
  });

  it('is looked for from the settings', async () => {
    answers['GET /api/desktop/update'] = update;
    answers['POST /api/desktop/update/check'] = newer;
    answers['GET /api/system/update/brief'] = { available: true, version: '0.1.34', running: null };
    render(<WindowsSection session={session} onSessionChange={vi.fn()} />);
    expect(await screen.findByText(/Không có bản mới\. Kiểm tra lúc/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Kiểm tra bản mới' }));
    expect(await screen.findByRole('button', { name: 'Cập nhật ngay' })).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Tối nay' })).toBeTruthy();
  });
});

describe('Claude Code', () => {
  const code = { phase: 'downloading', problem: null, size_mb: 161, done_mb: 40 };
  const shown = (over: object = {}) => {
    answers['GET /api/desktop/claude-code'] = { ...code, ...over };
    render(<ClaudeWindow onDone={vi.fn()} />);
  };

  it('shows how far the download is, without a button that cannot work yet', async () => {
    shown();
    expect(await screen.findByText(/Đang tải Claude Code: 40 trên 161 MB/)).toBeTruthy();
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('25');
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('is fetched later when the setup left it out', async () => {
    shown({ phase: 'absent', done_mb: 0 });
    answers['POST /api/desktop/claude-code'] = { ...code, phase: 'waiting', done_mb: 0 };
    fireEvent.click(await screen.findByRole('button', { name: 'Tải Claude Code' }));
    expect(await screen.findByText('Eve đang chuẩn bị tải Claude Code.')).toBe(document.activeElement);
  });

  it('says why it did not arrive', async () => {
    shown({ phase: 'failed', problem: 'blocked' });
    expect((await screen.findByRole('alert')).textContent).toContain('phần mềm diệt virus');
    expect(screen.getByRole('button', { name: 'Thử lại' })).toBeTruthy();
  });

  it('does not take a failed look for a Claude Code that came with Eve', async () => {
    answers['GET /api/desktop/claude-code'] = new Response(JSON.stringify({ detail: 'busy' }), { status: 503 });
    render(<ClaudeWindow onDone={vi.fn()} />);
    await waitFor(() => expect(sent('GET /api/desktop/claude-code')).toHaveLength(1));
    await act(async () => undefined);
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('is offered on a card that is signed in already, only while it is missing', async () => {
    answers['GET /api/desktop/claude-code'] = { ...code, phase: 'absent', done_mb: 0 };
    render(<ClaudeMissing />);
    expect(await screen.findByRole('button', { name: 'Tải Claude Code' })).toBeTruthy();
    cleanup();
    answers['GET /api/desktop/claude-code'] = { ...code, phase: 'ready' };
    const { container } = render(<ClaudeMissing />);
    await act(async () => undefined);
    expect(container.textContent).toBe('');
  });

  it('signs in as soon as it is there, also when it came with Eve', async () => {
    shown({ phase: 'ready' });
    expect(await screen.findByRole('button', { name: 'Mở cửa sổ đăng nhập' })).toBeTruthy();
    cleanup();
    answers['GET /api/desktop/claude-code'] = new Response(JSON.stringify({ detail: 'not found' }), { status: 404 });
    render(<ClaudeWindow onDone={vi.fn()} />);
    expect(await screen.findByRole('button', { name: 'Mở cửa sổ đăng nhập' })).toBeTruthy();
  });
});

describe('Cài đặt > Eve trên Windows', () => {
  it('shows this computer and saves each change at once', async () => {
    answers['PATCH /api/desktop'] = (body: object) => ({ ...desktop, ...body });
    render(<WindowsSection session={session} onSessionChange={vi.fn()} />);
    await screen.findByText('Đang dùng: 412 MB trên giới hạn 2 GB');
    expect(screen.getByText('C:\\Users\\Lan\\EveBrain, đang dùng 1,2 GB')).toBeTruthy();
    fireEvent.click(screen.getByRole('radio', { name: 'Tiết kiệm' }));
    await screen.findByText('Mỗi lúc một việc nền. Hợp máy 8 GB RAM.');
    fireEvent.click(screen.getByRole('button', { name: 'Mở thư mục' }));
    fireEvent.click(screen.getByRole('button', { name: 'Mở nhật ký' }));
    expect(sent('PATCH /api/desktop')).toEqual([{ level: 'save' }]);
    expect(calls.map((c) => c.what)).toEqual(expect.arrayContaining(['POST /api/desktop/show/data', 'POST /api/desktop/show/log']));
    // Locking with Windows waits for a PIN.
    expect(screen.queryByRole('switch', { name: /Khoá Eve/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Đặt mã PIN' }));
    expect(screen.getByRole('dialog', { name: 'Đặt mã PIN để khoá Eve' })).toBeTruthy();
  });

  it('says where start-up is switched off in Windows itself', async () => {
    answers['GET /api/desktop'] = { ...desktop, autostart: 'blocked' };
    render(<WindowsSection session={{ ...session, pin_set: true, no_secret: false }} onSessionChange={vi.fn()} />);
    const auto = await screen.findByRole<HTMLInputElement>('switch', { name: 'Chạy cùng Windows' });
    expect(auto.disabled).toBe(true);
    expect(screen.getByText(/Settings > Apps > Startup/)).toBeTruthy();
    expect(screen.getByRole('switch', { name: 'Khoá Eve khi Windows khoá màn hình' })).toBeTruthy();
  });
});
