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
import { FirstRun } from './FirstRun';
import { ProtectDialog } from './ProtectDialog';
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
  home: 'C:\\Users\\Lan\\Eve Brain',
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
  answers = { 'GET /api/desktop': desktop, 'GET /api/auth/session': { ...session, no_secret: false, pin_set: true } };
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
  const card = (id: string, label: string) => ({ id, label, kind: 'api', connected: false });

  it('goes through its three steps', async () => {
    answers['GET /api/models/page'] = { cards: [card('anthropic', 'Anthropic'), card('openai', 'OpenAI')], order: [] };
    answers['GET /api/desktop/ollama'] = { url: 'http://127.0.0.1:11434', models: ['qwen3:8b'] };
    answers['PATCH /api/desktop'] = desktop;
    answers['POST /api/auth/welcome/done'] = session;
    const done = vi.fn();
    render(<FirstRun session={session} onDone={done} />);
    fireEvent.change(screen.getByLabelText('Eve gọi người dùng là'), { target: { value: 'Lan' } });
    fireEvent.click(screen.getByRole('button', { name: 'Tiếp tục' }));

    await screen.findByRole('heading', { name: 'Kết nối một Model' });
    await screen.findByText('Đã tìm thấy');
    const next = screen.getByRole<HTMLButtonElement>('button', { name: 'Tiếp tục' });
    expect(next.disabled).toBe(true);
    fireEvent.click(screen.getByRole('radio', { name: /Ollama trên máy này/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Kết nối' }));
    await screen.findByText('Đã kết nối Ollama.');
    fireEvent.click(next);

    await screen.findByRole('heading', { name: 'Eve chạy trên máy này như thế nào' });
    const auto = screen.getByRole<HTMLInputElement>('switch', { name: 'Chạy cùng Windows' });
    expect(auto.checked).toBe(false);
    fireEvent.click(auto);
    fireEvent.click(screen.getByRole('button', { name: 'Bắt đầu dùng Eve' }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(sent('PATCH /api/desktop')).toEqual([{ close: 'tray', autostart: true }]);
    expect(sent('POST /api/desktop/first-run/done')).toHaveLength(1);
  });

  it('can pass the Model and says when a key is refused', async () => {
    answers['GET /api/models/page'] = { cards: [card('anthropic', 'Anthropic')], order: [] };
    answers['GET /api/desktop/ollama'] = { url: null, models: [] };
    answers['POST /api/models/anthropic/accounts'] = () => new Response(JSON.stringify({ error: { code: 'bad_key', message: 'x' } }), { status: 422 });
    render(<FirstRun session={session} onDone={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Tiếp tục' }));
    await screen.findByRole('option', { name: 'Anthropic' });
    fireEvent.click(screen.getByRole('button', { name: 'Kết nối' }));
    expect(screen.getByRole('alert').textContent).toBe('Cần nhập API key.');
    fireEvent.change(screen.getByLabelText('API key'), { target: { value: 'sai' } });
    fireEvent.click(screen.getByRole('button', { name: 'Kết nối' }));
    await waitFor(() => expect(screen.getByRole('alert').textContent).toContain('không nhận API key này'));
    fireEvent.click(screen.getByRole('button', { name: 'Để sau' }));
    await screen.findByRole('heading', { name: 'Eve chạy trên máy này như thế nào' });
  });
});

describe('Cài đặt > Eve trên Windows', () => {
  it('shows this computer and saves each change at once', async () => {
    answers['PATCH /api/desktop'] = (body: object) => ({ ...desktop, ...body });
    render(<WindowsSection session={session} onSessionChange={vi.fn()} />);
    await screen.findByText('Đang dùng: 412 MB trên giới hạn 2 GB');
    expect(screen.getByText('C:\\Users\\Lan\\Eve Brain, đang dùng 1,2 GB')).toBeTruthy();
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
