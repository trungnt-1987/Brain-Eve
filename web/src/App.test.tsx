// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import './i18n';
import i18n from './i18n';
import { App } from './App';
import { setBrain } from './api';
import {
  BRAIN,
  BRAINS,
  CHAT_DEFAULTS,
  DISPLAY_DEFAULTS,
  FakeWebSocket,
  jsonResponse,
  SESSION,
  withoutBrainPrefix,
} from './test-utils';

const fetchMock = vi.fn<typeof fetch>();

// The sign-in screen first asks whether the first setup is still open (A11/D2); here an owner exists.
function ownerExists(): Response {
  return jsonResponse(200, { has_owner: true, code_pending: false, expires_at: null });
}

// After sign-in the app loads the Brains, then the screen its data; answer those by URL.
function fallback(key: string, init?: RequestInit): Response {
  if (key === 'GET /api/auth/setup') return ownerExists();
  if (key === 'GET /api/brains') return jsonResponse(200, BRAINS);
  if (key === 'GET /api/auth/display') return jsonResponse(200, DISPLAY_DEFAULTS);
  if (key === 'PATCH /api/auth/display')
    return jsonResponse(200, { ...DISPLAY_DEFAULTS, ...(JSON.parse(String(init?.body)) as object) });
  const handler = CHAT_DEFAULTS[key];
  return handler ? handler(init) : jsonResponse(404, {});
}

function withChat(): void {
  fetchMock.mockImplementation((input, init) => {
    const key = `${init?.method ?? 'GET'} ${withoutBrainPrefix(String(input))}`;
    if (key === 'POST /api/auth/logout') return Promise.resolve(jsonResponse(204, null));
    return Promise.resolve(fallback(key, init));
  });
}

beforeEach(async () => {
  fetchMock.mockReset();
  window.history.replaceState(null, '', '/');
  vi.stubGlobal('fetch', fetchMock);
  vi.stubGlobal('WebSocket', FakeWebSocket);
  withChat();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setBrain(null);
});

async function fillLogin() {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText('Tên đăng nhập'), 'trung');
  await user.type(screen.getByLabelText('Mật khẩu'), 'correct horse battery');
  return user;
}

const CODE_LABEL = 'Mã xác thực (6 số) hoặc mã khôi phục';

describe('App', () => {
  it('signs in, sends CSRF token on logout and returns to login', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, { error: { code: 'unauthenticated', message: 'x' } }))
      .mockResolvedValueOnce(ownerExists())
      .mockResolvedValueOnce(jsonResponse(200, SESSION));
    render(<App />);
    const user = await fillLogin();
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    expect(await screen.findByText(/^Chào buổi (sáng|chiều|tối), Trung$/)).toBeInTheDocument();

    const loginCall = fetchMock.mock.calls[2];
    expect(loginCall?.[0]).toBe('/api/auth/login');
    // Two-factor sign-in is optional (5B): no code box until the server asks for one.
    expect(JSON.parse(String(loginCall?.[1]?.body))).toEqual({
      username: 'trung',
      password: 'correct horse battery',
      totp: '',
    });

    // Sign out from the last row of Cài đặt hệ thống (v0.1.13).
    await user.click(screen.getByRole('link', { name: 'Cài đặt hệ thống' }));
    await user.click(await screen.findByRole('button', { name: 'Đăng xuất' }, { timeout: 8000 }));
    const logoutCall = fetchMock.mock.calls.find(([url]) => url === '/api/auth/logout');
    const logoutHeaders = logoutCall?.[1]?.headers as Record<string, string>;
    expect(logoutHeaders['X-CSRF-Token']).toBe('tok');
    expect(await screen.findByRole('heading', { name: 'Đăng nhập' })).toBeInTheDocument();
  });

  it('lets go of everything when another tab signs out', async () => {
    const tabs: { onmessage: ((event: { data: unknown }) => void) | null }[] = [];
    vi.stubGlobal(
      'BroadcastChannel',
      class {
        onmessage: ((event: { data: unknown }) => void) | null = null;
        constructor() {
          tabs.push(this);
        }
        postMessage() {}
        close() {}
      },
    );
    fetchMock.mockResolvedValueOnce(jsonResponse(200, SESSION));
    const over = vi.fn();
    window.addEventListener('eve:sign-out', over);
    render(<App />);
    await screen.findByText(/^Chào buổi (sáng|chiều|tối), Trung$/);
    act(() => tabs.forEach((tab) => tab.onmessage?.({ data: { type: 'signed-out' } })));
    expect(await screen.findByRole('heading', { name: 'Đăng nhập' })).toBeInTheDocument();
    expect(over).toHaveBeenCalled();
    window.removeEventListener('eve:sign-out', over);
  });

  it('shows the lockout message with minutes', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, { error: { code: 'unauthenticated', message: 'x' } }))
      .mockResolvedValueOnce(ownerExists())
      .mockResolvedValueOnce(
        jsonResponse(403, { error: { code: 'account_locked', message: 'x' } }, { 'Retry-After': '600' }),
      );
    render(<App />);
    const user = await fillLogin();
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('10 phút');
    expect(screen.getByLabelText('Mật khẩu')).toHaveValue('');
  });

  it('asks for the code only when the account has two-factor on, then sends it', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, { error: { code: 'unauthenticated', message: 'x' } }))
      .mockResolvedValueOnce(ownerExists())
      .mockResolvedValueOnce(jsonResponse(400, { error: { code: 'totp_required', message: 'x' } }))
      .mockResolvedValueOnce(jsonResponse(200, SESSION));
    render(<App />);
    expect(await screen.findByLabelText('Tên đăng nhập')).toBeInTheDocument();
    expect(screen.queryByLabelText(CODE_LABEL)).not.toBeInTheDocument();
    const user = await fillLogin();
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    const box = await screen.findByLabelText(CODE_LABEL);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByLabelText('Mật khẩu')).toHaveValue('correct horse battery');
    await user.type(box, '123');
    // UI-022: the button stays on; a short code is named at the field and nothing is sent.
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Nhập mã xác thực');
    expect(box).toHaveFocus();
    expect(fetchMock).toHaveBeenCalledTimes(3);
    await user.type(box, '456');
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    expect(await screen.findByText(/^Chào buổi (sáng|chiều|tối), Trung$/)).toBeInTheDocument();
    expect(JSON.parse(String(fetchMock.mock.calls[3]?.[1]?.body))).toEqual({
      username: 'trung',
      password: 'correct horse battery',
      totp: '123456',
    });
  });

  it('restores an existing session and switches language', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(200, SESSION),
    );
    render(<App />);
    expect(await screen.findByText(/^Chào buổi (sáng|chiều|tối), Trung$/)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /^Ngôn ngữ: Tiếng Việt/ }));
    await waitFor(() => expect(screen.getByText(/^Good (morning|afternoon|evening), Trung$/)).toBeInTheDocument());
    expect(document.documentElement.lang).toBe('en');
    expect(window.localStorage.getItem('eve.lang')).toBe('en');
  });

  it('falls back to a generic error for unknown failures', async () => {
    fetchMock
      .mockResolvedValueOnce(jsonResponse(401, {}))
      .mockResolvedValueOnce(ownerExists())
      .mockResolvedValueOnce(new Response('oops', { status: 502 }));
    render(<App />);
    const user = await fillLogin();
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Không đăng nhập được');
  });
});

describe('App lock', () => {
  it('shows the lock screen when an API call finds the session locked, then opens with the PIN', async () => {
    const calls: string[] = [];
    fetchMock.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${withoutBrainPrefix(String(input))}`;
      calls.push(key);
      if (key === 'GET /api/auth/session') return Promise.resolve(jsonResponse(200, { ...SESSION, pin_set: true, pin_unlock: true }));
      if (key === 'POST /api/auth/unlock') {
        const body = JSON.parse(String(init?.body)) as { pin: string };
        return Promise.resolve(
          body.pin === '482916'
            ? jsonResponse(200, { ...SESSION, pin_set: true, pin_unlock: true })
            : jsonResponse(401, { error: { code: 'wrong_pin', message: 'x', details: { remaining: 4 } } }),
        );
      }
      if (key.startsWith('GET /api/inbox/unread-count'))
        return Promise.resolve(jsonResponse(423, { error: { code: 'session_locked', message: 'x' } }));
      return Promise.resolve(fallback(key, init));
    });
    render(<App />);
    expect(await screen.findByRole('heading', { name: 'Eve đang khoá' })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Điều hướng chính' })).toBeNull();

    const user = userEvent.setup();
    // The box stays one that can hold the cursor while Eve answers (RQA1-05).
    let wasDisabled = false;
    const box = screen.getByLabelText('PIN 6 số');
    new MutationObserver(() => (wasDisabled ||= box.hasAttribute('disabled'))).observe(box, { attributes: true });
    await user.type(box, '111111');
    expect(await screen.findByRole('alert')).toHaveTextContent('Sai PIN. Còn 4 lần thử.');
    expect(box).toHaveFocus();
    expect(wasDisabled).toBe(false);
    await user.keyboard('222222');
    await waitFor(() => expect(calls.filter((c) => c === 'POST /api/auth/unlock')).toHaveLength(2));
    await waitFor(() => expect(box).toHaveValue(''));
    for (const digit of '482916') await user.click(screen.getByRole('button', { name: digit }));
    // Unlocked: the app is back (its bell poll is locked in this test, so it locks again).
    await waitFor(() => expect(calls.filter((c) => c === 'POST /api/auth/unlock')).toHaveLength(3));
  });

  it('locks from the top bar and tells the server', async () => {
    fetchMock.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${withoutBrainPrefix(String(input))}`;
      if (key === 'GET /api/auth/session') return Promise.resolve(jsonResponse(200, SESSION));
      if (key === 'POST /api/auth/lock') return Promise.resolve(jsonResponse(204, null));
      return Promise.resolve(fallback(key, init));
    });
    render(<App />);
    const user = userEvent.setup();
    await user.click(within(await screen.findByRole('banner')).getByRole('button', { name: 'Khoá màn hình' }));
    expect(await screen.findByRole('heading', { name: 'Eve đang khoá' })).toBeInTheDocument();
    // No PIN yet: password and code, and a hint to set a PIN.
    expect(screen.getByLabelText('Mật khẩu')).toBeInTheDocument();
    expect(screen.getByText(/Chưa đặt PIN/)).toBeInTheDocument();
    const lockCall = fetchMock.mock.calls.find(([url]) => url === '/api/auth/lock');
    expect((lockCall?.[1]?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
  });

  it('goes back to sign-in with a notice when wrong PINs end the session', async () => {
    fetchMock.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${withoutBrainPrefix(String(input))}`;
      if (key === 'GET /api/auth/session')
        return Promise.resolve(jsonResponse(200, { ...SESSION, locked: true, pin_set: true, pin_unlock: true }));
      if (key === 'POST /api/auth/unlock')
        return Promise.resolve(jsonResponse(401, { error: { code: 'unauthenticated', message: 'x' } }));
      return Promise.resolve(jsonResponse(404, {}));
    });
    const over = vi.fn(); // forgets what was typed
    window.addEventListener('eve:session-ended', over);
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('PIN 6 số'), '999999');
    expect(await screen.findByRole('heading', { name: 'Đăng nhập' })).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Nhập sai PIN quá nhiều lần');
    expect(over).toHaveBeenCalled();
    window.removeEventListener('eve:session-ended', over);
  });

  it('switches to password and code when the PIN was switched off', async () => {
    fetchMock.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${withoutBrainPrefix(String(input))}`;
      if (key === 'GET /api/auth/session')
        return Promise.resolve(jsonResponse(200, { ...SESSION, locked: true, pin_set: true, pin_unlock: true }));
      if (key === 'POST /api/auth/unlock')
        return Promise.resolve(jsonResponse(409, { error: { code: 'pin_unavailable', message: 'x' } }));
      return Promise.resolve(jsonResponse(404, {}));
    });
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('PIN 6 số'), '482916');
    expect(await screen.findByRole('alert')).toHaveTextContent('PIN đã tắt');
    expect(screen.getByLabelText('Mật khẩu')).toBeInTheDocument();
  });
});

describe('App Brains', () => {
  const work = { ...BRAIN, id: 'work0002', label: 'Công ty', position: 1, is_default: false };

  function withBrains(list = { brains: [...BRAINS.brains, work], max_brains: 10 }): string[] {
    const urls: string[] = [];
    fetchMock.mockImplementation((input, init) => {
      urls.push(String(input));
      const key = `${init?.method ?? 'GET'} ${withoutBrainPrefix(String(input))}`;
      if (key === 'GET /api/auth/session') return Promise.resolve(jsonResponse(200, SESSION));
      if (key === 'GET /api/brains') return Promise.resolve(jsonResponse(200, list));
      return Promise.resolve(fallback(key, init));
    });
    return urls;
  }

  it('puts the default Brain in the address bar and keeps the screen', async () => {
    window.history.replaceState(null, '', '/chat?x=1');
    const urls = withBrains();
    render(<App />);
    expect(await screen.findByRole('button', { name: /Bộ não đang dùng: Brain chính/ })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/b/main0001/chat');
    expect(window.location.search).toBe('?x=1');
    await waitFor(() => expect(urls.some((u) => u.startsWith('/api/b/main0001/chat/conversations'))).toBe(true));
    expect(urls).toContain('/api/models'); // shared by all Brains
  });

  it('opens the Brain named in the address bar', async () => {
    window.history.replaceState(null, '', '/b/work0002/overview');
    const urls = withBrains();
    render(<App />);
    expect(await screen.findByRole('button', { name: /Bộ não đang dùng: Công ty/ })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/b/work0002/overview');
    await waitFor(() => expect(urls.some((u) => u.startsWith('/api/b/work0002/'))).toBe(true));
    expect(urls.some((u) => u.startsWith('/api/b/main0001/'))).toBe(false);
  });

  it('opens the default Brain when the one in the address bar is gone', async () => {
    window.history.replaceState(null, '', '/b/gone0009/tasks');
    withBrains();
    render(<App />);
    expect(await screen.findByRole('button', { name: /Bộ não đang dùng: Brain chính/ })).toBeInTheDocument();
    expect(window.location.pathname).toBe('/b/main0001/tasks');
  });

  it('says so when the Brains cannot be loaded', async () => {
    fetchMock.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${String(input)}`;
      if (key === 'GET /api/auth/session') return Promise.resolve(jsonResponse(200, SESSION));
      return Promise.resolve(jsonResponse(500, {}));
    });
    render(<App />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Không tải được danh sách bộ não.');
    expect(screen.getByRole('button', { name: 'Thử lại' })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Điều hướng chính' })).toBeNull();
  });
});

describe('App update dot', () => {
  function withBrief(available: boolean): void {
    fetchMock.mockImplementation((input, init) => {
      const key = `${init?.method ?? 'GET'} ${withoutBrainPrefix(String(input))}`;
      if (key === 'GET /api/auth/session') return Promise.resolve(jsonResponse(200, SESSION));
      if (key === 'GET /api/system/update/brief')
        return Promise.resolve(
          jsonResponse(200, {
            available,
            version: available ? '0.0.1' : null,
            running: { version: '0.0.0', commit: '56cf7fe', built_at: '2026-12-01T03:04:05Z', tag: null },
          }),
        );
      return Promise.resolve(fallback(key, init));
    });
  }

  it('shows only the version at the foot of the sidebar, the commit in its tooltip (Hỏi đáp 01/12, M12)', async () => {
    withBrief(false);
    render(<App />);
    const line = await screen.findByText('v0.0.0');
    expect(line).toHaveClass('side-ver');
    expect(line).toHaveTextContent(/^v0\.0\.0$/);
    expect(line?.getAttribute('title')).toContain('Bản đang chạy: v0.0.0');
    expect(line?.getAttribute('title')).toContain('Mã commit: 56cf7fe');
    expect(line?.getAttribute('title')).toContain('Build lúc:');
  });

  it('puts the red dot on "Cài đặt hệ thống" and on "Cập nhật" in Settings while a newer release is out', async () => {
    withBrief(true);
    render(<App />);
    const user = userEvent.setup();
    // The update dot of round 13 U8 lives on "Cài đặt hệ thống" (M9.2); since M12 it is a link.
    const link = await screen.findByRole('link', { name: 'Cài đặt hệ thống (có bản mới)' });
    expect(link).toHaveAttribute('href', '/b/main0001/settings');
    await user.click(link);
    const sections = within(await screen.findByRole('navigation', { name: 'Các mục cài đặt' }));
    await user.click(sections.getByRole('link', { name: 'Cập nhật (có bản mới)' }));
    expect(sections.getByRole('link', { name: 'Cập nhật (có bản mới)' })).toHaveAttribute('aria-current', 'page');
  });

  it('shows no dot when the server runs the newest release', async () => {
    withBrief(false);
    render(<App />);
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => String(url) === '/api/system/update/brief')).toBe(true),
    );
    expect(await screen.findByRole('link', { name: 'Cài đặt hệ thống' })).toHaveAttribute('href', '/b/main0001/settings');
  });
});
