// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt (M9 PR9, round 12 S1 to S7): the section frame, password change, signed-in devices,
// security log, the "?" shortcut list and Giới thiệu.
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { request, setCsrfToken } from '../../api';
import { postSession } from '../../auth/sessionChannel';
import i18n from '../../i18n';
import { jsonResponse, routedFetch, SESSION, THIS_DEVICE } from '../../test-utils';
import { AboutSection } from './AboutSection';
import { DeviceList } from './DeviceList';
import { PasswordForm } from './PasswordForm';
import { SecurityLog } from './SecurityLog';
import { SettingsPage } from './SettingsPage';
import { ShortcutsHotkey } from './shortcuts';
import { strength } from './strength';

vi.mock('../../auth/sessionChannel', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../auth/sessionChannel')>()),
  postSession: vi.fn(),
}));

let api: ReturnType<typeof routedFetch>;

/** Pretend the window is a computer (wide) or a phone. */
function screenIs(wide: boolean) {
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: wide && query === '(min-width: 760px)',
    media: query,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
}

function Where() {
  return <output data-testid="where">{useLocation().pathname}</output>;
}

function renderSettings(path: string) {
  const page = <SettingsPage session={SESSION} onSignOut={vi.fn()} onLock={vi.fn()} onSessionChange={vi.fn()} />;
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/settings" element={page} />
        <Route path="/settings/:section" element={page} />
        <Route path="*" element={null} />
      </Routes>
      <Where />
    </MemoryRouter>,
  );
}

const where = () => screen.getByTestId('where').textContent;
const calls = (method: string, start: string) =>
  api.fn.mock.calls.filter(([url, init]) => (init?.method ?? 'GET') === method && String(url).startsWith(start));

beforeEach(async () => {
  api = routedFetch();
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  vi.mocked(postSession).mockClear();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Settings frame', () => {
  it('opens the first section on a computer and keeps the section list beside it', async () => {
    screenIs(true);
    renderSettings('/settings');
    await waitFor(() => expect(where()).toBe('/settings/display'));
    const list = screen.getByRole('navigation', { name: 'Các mục cài đặt' });
    expect(within(list).getAllByRole('link').map((l) => l.textContent)).toEqual([
      'Hiển thị',
      'Thông báo',
      'Phím tắt',
      'Tài khoản và bảo mật',
      'Bộ não',
      'Models',
      'Sao lưu',
      'Công cụ',
      'Cập nhật',
    ]);
    expect(within(list).getByRole('link', { name: 'Hiển thị' })).toHaveAttribute('aria-current', 'page');
    // M9.2 UI review G3: the admin screens are sections; all of them are built now (M10, M11, PR11).
    expect(within(list).getByRole('link', { name: 'Models' })).toHaveAttribute('href', '/settings/models');
    expect(within(list).queryByText('Sắp có')).toBeNull();
    expect(within(list).getByRole('link', { name: 'Bộ não' })).toHaveAttribute('href', '/settings/brains');
    expect(screen.queryByRole('link', { name: 'Cài đặt' })).toBeNull(); // no way back needed
  });

  it('sends the old "Giới thiệu" address to the foot of "Cập nhật" (M12)', async () => {
    screenIs(true);
    renderSettings('/settings/about');
    await waitFor(() => expect(where()).toBe('/settings/update'));
  });

  it('shows the list first on a phone, then one section with a way back', async () => {
    screenIs(false);
    const user = userEvent.setup();
    renderSettings('/settings');
    expect(where()).toBe('/settings');
    expect(screen.queryByRole('heading', { name: 'Phím tắt' })).toBeNull();
    await user.click(screen.getByRole('link', { name: 'Phím tắt' }));
    expect(where()).toBe('/settings/shortcuts');
    expect(screen.getByRole('heading', { level: 2, name: 'Phím tắt' })).toBeInTheDocument();
    await user.click(screen.getByRole('link', { name: 'Cài đặt' }));
    expect(where()).toBe('/settings');
  });

  it('sends an unknown section back to the list', async () => {
    screenIs(false);
    renderSettings('/settings/nope');
    await waitFor(() => expect(where()).toBe('/settings'));
  });
});

describe('Đổi mật khẩu', () => {
  /** The form opens in its own dialog over a blurred page (M12). */
  const dialog = () => within(screen.getByRole('dialog', { name: 'Đổi mật khẩu' }));

  async function fill(user: ReturnType<typeof userEvent.setup>, next: string, again = next) {
    await user.click(screen.getByRole('button', { name: 'Đổi mật khẩu' }));
    expect(screen.getByRole('dialog', { name: 'Đổi mật khẩu' })).toHaveAttribute('aria-modal', 'true');
    await user.type(screen.getByLabelText('Mật khẩu hiện tại'), 'old password here');
    await user.type(screen.getByLabelText('Mật khẩu mới'), next);
    await user.type(screen.getByLabelText('Nhập lại mật khẩu mới'), again);
    await user.type(screen.getByLabelText('Mã xác thực 2 lớp (6 số)'), '12a3456');
  }

  it('changes it with the old password and a fresh code, then uses the new CSRF token', async () => {
    api.queue('POST /api/auth/password', jsonResponse(200, { ...SESSION, csrf_token: 'fresh', sessions_ended: 2 }));
    const user = userEvent.setup();
    render(<PasswordForm username="trung" />);
    await fill(user, 'ngựa vằn ăn cỏ trên đồi');
    expect(screen.getByText(/Độ mạnh: /)).toBeInTheDocument();
    await user.click(dialog().getByRole('button', { name: 'Đổi mật khẩu' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã đổi mật khẩu. 2 thiết bị khác đã bị đăng xuất.');
    const [, init] = calls('POST', '/api/auth/password')[0] ?? [];
    expect(JSON.parse(String(init?.body))).toEqual({
      current_password: 'old password here',
      new_password: 'ngựa vằn ăn cỏ trên đồi',
      totp: '123456',
    });
    expect((init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
    expect(postSession).toHaveBeenCalledWith({ type: 'unlocked' });
    // The dialog closes and forgets what was typed.
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.queryByLabelText('Mật khẩu hiện tại')).toBeNull();
    await request('POST', '/api/anything', {}).catch(() => undefined);
    const [, next] = calls('POST', '/api/anything')[0] ?? [];
    expect((next?.headers as Record<string, string>)['X-CSRF-Token']).toBe('fresh');
  });

  it('checks the two entries match before asking the server', async () => {
    const user = userEvent.setup();
    render(<PasswordForm username="trung" />);
    await fill(user, 'ngựa vằn ăn cỏ trên đồi', 'ngựa vằn ăn cỏ trên núi');
    await user.click(dialog().getByRole('button', { name: 'Đổi mật khẩu' }));
    expect(screen.getByRole('alert')).toHaveTextContent('không khớp');
    expect(calls('POST', '/api/auth/password')).toHaveLength(0);
  });

  it('keeps the button off until the new password is long enough', async () => {
    const user = userEvent.setup();
    render(<PasswordForm username="trung" />);
    await fill(user, 'short one');
    expect(dialog().getByRole('button', { name: 'Đổi mật khẩu' })).toBeDisabled();
  });

  it('says why the server refused and asks for a new code', async () => {
    api.queue(
      'POST /api/auth/password',
      jsonResponse(400, { error: { code: 'weak_password', message: 'x', details: { reason: 'common' } } }),
    );
    api.queue('POST /api/auth/password', jsonResponse(400, { error: { code: 'wrong_password', message: 'x' } }));
    const user = userEvent.setup();
    render(<PasswordForm username="trung" />);
    await fill(user, 'matkhau12345678');
    await user.click(dialog().getByRole('button', { name: 'Đổi mật khẩu' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('quá phổ biến');
    expect(screen.getByLabelText('Mã xác thực 2 lớp (6 số)')).toHaveValue('');
    await user.type(screen.getByLabelText('Mã xác thực 2 lớp (6 số)'), '654321');
    await user.click(dialog().getByRole('button', { name: 'Đổi mật khẩu' }));
    expect(await screen.findByText('Mật khẩu hiện tại hoặc mã xác thực không đúng.')).toBeInTheDocument();
  });

  it('closes on Escape without asking the server', async () => {
    const user = userEvent.setup();
    render(<PasswordForm username="trung" />);
    await user.click(screen.getByRole('button', { name: 'Đổi mật khẩu' }));
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(calls('POST', '/api/auth/password')).toHaveLength(0);
  });

  it('scores strength roughly while typing', () => {
    expect(strength('')).toBe(0);
    expect(strength('abcdefghij')).toBe(1);
    expect(strength('111111111111')).toBe(0);
    expect(strength('trung-is-here-2026', 'trung')).toBe(0);
    expect(strength('abcd1234qwer')).toBe(1);
    expect(strength('correcthorsebattery')).toBe(2);
    expect(strength('ngựa vằn ăn cỏ trên đồi')).toBe(4);
  });
});

describe('Thiết bị đang đăng nhập', () => {
  const PHONE = {
    ...THIS_DEVICE,
    ref: 'ffffffffffffffffffffffff',
    current: false,
    device: { browser: 'Samsung Internet', os: 'Android', kind: 'phone' },
    ip: '10.0.0.7',
    locked: true,
    needs_code: true, // signed in after this device
  };
  const OLD_LAPTOP = {
    ...THIS_DEVICE,
    ref: 'eeeeeeeeeeeeeeeeeeeeeeee',
    current: false,
    device: { browser: 'Edge', os: 'Windows', kind: 'desktop' },
    authenticated_at: '2026-11-20T01:00:00Z',
    needs_code: false,
  };

  it('lists every signed-in browser and signs one out with a fresh code', async () => {
    api.queue('GET /api/auth/sessions', jsonResponse(200, { limit: 5, sessions: [THIS_DEVICE, PHONE] }));
    api.queue('POST /api/auth/sessions/ffffffffffffffffffffffff/end', jsonResponse(400, { error: { code: 'wrong_code', message: 'x' } }));
    api.queue('POST /api/auth/sessions/ffffffffffffffffffffffff/end', jsonResponse(204, null));
    const user = userEvent.setup();
    render(<DeviceList />);
    const phone = (await screen.findByText('Samsung Internet trên Android')).closest('li') as HTMLElement;
    expect(within(phone).getByText('Điện thoại')).toBeInTheDocument();
    expect(within(phone).getByText('Đang khoá')).toBeInTheDocument();
    expect(within(phone).getByText('IP 10.0.0.7')).toBeInTheDocument();
    const here = screen.getByText('Chrome trên Windows').closest('li') as HTMLElement;
    expect(within(here).getByText('Thiết bị này')).toBeInTheDocument();
    expect(within(here).queryByRole('button')).toBeNull();
    expect(screen.getByText(/Đăng nhập cùng lúc tối đa 5 thiết bị/)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Đăng xuất Samsung Internet trên Android' }));
    const box = within(phone).getByRole('form', { name: /Đăng xuất Samsung Internet trên Android\?/ });
    const code = within(box).getByLabelText('Mã xác thực 2 lớp (6 số)');
    expect(code).toHaveFocus();
    expect(within(box).getByRole('button', { name: 'Đăng xuất' })).toBeDisabled();
    expect(calls('POST', '/api/auth/sessions/')).toHaveLength(0);
    await user.type(code, '111111');
    await user.click(within(box).getByRole('button', { name: 'Đăng xuất' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Mã xác thực không đúng hoặc đã dùng.');
    expect(code).toHaveValue('');

    await user.type(code, '654321');
    await user.click(within(box).getByRole('button', { name: 'Đăng xuất' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã đăng xuất 1 thiết bị.');
    const [, init] = calls('POST', '/api/auth/sessions/ffffffffffffffffffffffff/end')[1] ?? [];
    expect(JSON.parse(String(init?.body))).toEqual({ totp: '654321' });
    expect((init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
    expect(await screen.findByText('Chỉ có thiết bị này đang đăng nhập.')).toBeInTheDocument();
  });

  it('asks for a code before signing out every other device', async () => {
    api.queue('GET /api/auth/sessions', jsonResponse(200, { limit: 5, sessions: [THIS_DEVICE, PHONE] }));
    api.queue('POST /api/auth/sessions/end-others', jsonResponse(200, { ended: 1 }));
    const user = userEvent.setup();
    render(<DeviceList />);
    await user.click(await screen.findByRole('button', { name: 'Đăng xuất mọi thiết bị khác' }));
    expect(calls('POST', '/api/auth/sessions/end-others')).toHaveLength(0);
    const box = screen.getByRole('form', { name: /Đăng xuất mọi thiết bị khác\?/ });
    await user.click(within(box).getByRole('button', { name: 'Huỷ' }));
    expect(screen.queryByRole('form')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Đăng xuất mọi thiết bị khác' }));
    expect(screen.getByText(/Có thiết bị đăng nhập sau máy anh đang dùng/)).toBeInTheDocument();
    await user.type(screen.getByLabelText('Mã xác thực 2 lớp (6 số)'), '123456{Enter}');
    expect(await screen.findByRole('status')).toHaveTextContent('Đã đăng xuất 1 thiết bị.');
    const [, init] = calls('POST', '/api/auth/sessions/end-others')[0] ?? [];
    expect(JSON.parse(String(init?.body))).toEqual({ totp: '123456' });
  });

  it('signs out a device that signed in earlier without a code (Trung 28/11)', async () => {
    api.queue('GET /api/auth/sessions', jsonResponse(200, { limit: 5, sessions: [THIS_DEVICE, OLD_LAPTOP] }));
    api.queue('POST /api/auth/sessions/eeeeeeeeeeeeeeeeeeeeeeee/end', jsonResponse(204, null));
    api.queue('GET /api/auth/sessions', jsonResponse(200, { limit: 5, sessions: [THIS_DEVICE, OLD_LAPTOP] }));
    api.queue('POST /api/auth/sessions/end-others', jsonResponse(200, { ended: 1 }));
    const user = userEvent.setup();
    render(<DeviceList />);
    const laptop = (await screen.findByText('Edge trên Windows')).closest('li') as HTMLElement;
    expect(within(laptop).getByText(/^Đăng nhập 20\/11\/2026/)).toBeInTheDocument();
    await user.click(within(laptop).getByRole('button', { name: 'Đăng xuất Edge trên Windows' }));
    const box = within(laptop).getByRole('form', { name: 'Đăng xuất Edge trên Windows?' });
    expect(within(box).queryByLabelText('Mã xác thực 2 lớp (6 số)')).toBeNull();
    const yes = within(box).getByRole('button', { name: 'Đăng xuất' });
    // The question takes the focus, not the sign-out button: a second Enter does nothing.
    expect(within(box).getByText('Đăng xuất Edge trên Windows?')).toHaveFocus();
    await user.keyboard('{Enter}');
    expect(calls('POST', '/api/auth/sessions/eeeeeeeeeeeeeeeeeeeeeeee/end')).toHaveLength(0);
    await user.click(yes);
    expect(await screen.findByRole('status')).toHaveTextContent('Đã đăng xuất 1 thiết bị.');
    const [, init] = calls('POST', '/api/auth/sessions/eeeeeeeeeeeeeeeeeeeeeeee/end')[0] ?? [];
    expect(JSON.parse(String(init?.body))).toEqual({});

    await user.click(await screen.findByRole('button', { name: 'Đăng xuất mọi thiết bị khác' }));
    expect(screen.queryByLabelText('Mã xác thực 2 lớp (6 số)')).toBeNull();
    await user.click(within(screen.getByRole('form')).getByRole('button', { name: 'Đăng xuất' }));
    await waitFor(() => expect(calls('POST', '/api/auth/sessions/end-others')).toHaveLength(1));
    const [, others] = calls('POST', '/api/auth/sessions/end-others')[0] ?? [];
    expect(JSON.parse(String(others?.body))).toEqual({});
  });

  it('asks for the code when a device signed in meanwhile', async () => {
    api.queue('GET /api/auth/sessions', jsonResponse(200, { limit: 5, sessions: [THIS_DEVICE, OLD_LAPTOP] }));
    api.queue('POST /api/auth/sessions/end-others', jsonResponse(400, { error: { code: 'totp_required', message: 'x' } }));
    api.queue('GET /api/auth/sessions', jsonResponse(200, { limit: 5, sessions: [THIS_DEVICE, OLD_LAPTOP, PHONE] }));
    api.queue('POST /api/auth/sessions/end-others', jsonResponse(200, { ended: 2 }));
    const user = userEvent.setup();
    render(<DeviceList />);
    await user.click(await screen.findByRole('button', { name: 'Đăng xuất mọi thiết bị khác' }));
    await user.click(within(screen.getByRole('form')).getByRole('button', { name: 'Đăng xuất' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Vừa có thiết bị đăng nhập sau máy này');
    expect(await screen.findByText('Samsung Internet trên Android')).toBeInTheDocument();
    const code = screen.getByLabelText('Mã xác thực 2 lớp (6 số)');
    await user.type(code, '123456{Enter}');
    expect(await screen.findByRole('status')).toHaveTextContent('Đã đăng xuất 2 thiết bị.');
    const [, init] = calls('POST', '/api/auth/sessions/end-others')[1] ?? [];
    expect(JSON.parse(String(init?.body))).toEqual({ totp: '123456' });
  });
});

describe('Nhật ký bảo mật', () => {
  const ENTRIES = [
    {
      id: 9,
      ts: '2026-11-28T07:00:00Z',
      action: 'account.password',
      category: 'account',
      outcome: 'ok',
      ok: true,
      actor: 'trung',
      target: null,
      ip: '192.168.116.1',
      brain_id: null,
      brain: null,
      details: { sessions_ended: 2 },
    },
    {
      id: 8,
      ts: '2026-11-28T06:00:00Z',
      action: 'auth.login',
      category: 'login',
      outcome: 'wrong_password',
      ok: false,
      actor: null,
      target: 'trung',
      ip: '203.0.113.9',
      brain_id: null,
      brain: null,
      details: null,
    },
    {
      id: 7,
      ts: '2026-11-28T05:00:00Z',
      action: 'brain.something_new',
      category: 'data',
      outcome: 'ok',
      ok: true,
      actor: 'trung',
      target: null,
      ip: null,
      brain_id: 'main0001',
      brain: 'Brain chính',
      details: null,
    },
    {
      id: 6,
      ts: '2026-11-28T04:00:00Z',
      action: 'auth.login',
      category: 'login',
      outcome: 'success',
      ok: true,
      actor: 'trung',
      target: null,
      ip: '113.161.72.15',
      brain_id: null,
      brain: null,
      details: { browser: 'Safari', os: 'iOS', kind: 'phone', new_device: true },
    },
  ];

  it('words the details of a sign-out by the device limit and of a refused sign-out', async () => {
    const base = ENTRIES[0] as (typeof ENTRIES)[number];
    const entries = [
      {
        ...base,
        id: 21,
        action: 'account.session_limit',
        target: 'abcdefabcdefabcdefabcdef',
        details: { browser: 'Edge', os: 'Windows', device_ip: '10.0.0.7', signed_in: '2026-11-20T03:00:00Z', limit: 5 },
      },
      {
        ...base,
        id: 20,
        action: 'account.session_end',
        outcome: 'denied',
        ok: false,
        details: { browser: 'Safari', os: 'iOS', reason: 'code_needed' },
      },
    ];
    api.queue('GET /api/auth/security-log', jsonResponse(200, { entries, next_before: null }));
    render(<SecurityLog />);
    const list = await screen.findByRole('list', { name: 'Nhật ký bảo mật' });
    const [limit, refused] = within(list).getAllByRole('listitem') as HTMLElement[];
    expect(limit).toHaveTextContent(/Edge trên Windows · IP máy đó: 10\.0\.0\.7 · đăng nhập lúc 20\/11\/2026 \d\d:00 · limit: 5/);
    expect(limit).not.toHaveTextContent('device_ip');
    expect(refused).toHaveTextContent('Safari trên iOS · thiếu mã 2 lớp');
    expect(refused).not.toHaveTextContent('code_needed');
  });

  it('shows each event in two lines and filters', async () => {
    api.queue('GET /api/auth/security-log', jsonResponse(200, { entries: ENTRIES, next_before: null }));
    const user = userEvent.setup();
    render(<SecurityLog />);
    const list = await screen.findByRole('list', { name: 'Nhật ký bảo mật' });
    const rows = within(list).getAllByRole('listitem');
    expect(within(rows[0] as HTMLElement).getByText('Đổi mật khẩu')).toHaveAttribute('title', 'account.password');
    expect(rows[0]).toHaveTextContent('Người làm: trung · Từ: 192.168.116.1 · sessions_ended: 2');
    expect(rows[3]).toHaveTextContent('Đăng nhập trên thiết bị lạ');
    expect(rows[3]).toHaveTextContent('Safari trên iOS');
    expect(rows[3]).not.toHaveTextContent('new_device');
    expect(rows[3]).toHaveClass('warn');
    expect(within(rows[1] as HTMLElement).getByText('Bị từ chối')).toBeInTheDocument();
    expect(rows[1]).toHaveTextContent('Người làm: trung · Từ: 203.0.113.9');
    // An action without a label shows its code as it is.
    expect(within(rows[2] as HTMLElement).getByText('brain.something_new')).not.toHaveAttribute('title');
    expect(rows[2]).toHaveTextContent('Bộ não: Brain chính');
    expect(String(calls('GET', '/api/auth/security-log')[0]?.[0])).toBe('/api/auth/security-log?days=90&limit=30&important=true');
    // Four events: nothing to open, and nothing older to point at.
    expect(screen.queryByRole('button', { name: /Xem thêm/ })).toBeNull();
    expect(screen.queryByText(/Muốn xem cũ hơn/)).toBeNull();

    api.queue('GET /api/auth/security-log', jsonResponse(200, { entries: [], next_before: null }));
    await user.selectOptions(screen.getByLabelText('Loại'), 'account');
    await user.selectOptions(screen.getByLabelText('Kết quả'), 'denied');
    await user.selectOptions(screen.getByLabelText('Khoảng thời gian'), '7');
    const only = screen.getByRole('checkbox', { name: 'Chỉ sự kiện quan trọng' });
    expect(only).toBeChecked();
    await user.click(only);
    expect(await screen.findByText('Không có sự kiện nào khớp bộ lọc.')).toBeInTheDocument();
    expect(String(calls('GET', '/api/auth/security-log').at(-1)?.[0])).toBe(
      '/api/auth/security-log?days=7&limit=30&category=account&outcome=denied',
    );
  });

  it('shows the 10 newest, opens up to 30 and points to the CSV for older ones', async () => {
    const many = Array.from({ length: 30 }, (_, n) => ({ ...ENTRIES[0], id: 100 - n }));
    api.queue('GET /api/auth/security-log', jsonResponse(200, { entries: many, next_before: 71 }));
    const user = userEvent.setup();
    render(<SecurityLog />);
    const list = await screen.findByRole('list', { name: 'Nhật ký bảo mật' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(10);
    const open = screen.getByRole('button', { name: 'Xem thêm 20 sự kiện' });
    expect(open).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText(/Muốn xem cũ hơn/)).toBeNull();

    await user.click(open);
    expect(within(list).getAllByRole('listitem')).toHaveLength(30);
    expect(screen.getByRole('button', { name: 'Thu gọn' })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Trang này chỉ hiện 30 sự kiện mới nhất. Muốn xem cũ hơn, bấm Tải CSV.')).toBeInTheDocument();
    // Opening does not ask the server again, and the page never asks for older events.
    expect(calls('GET', '/api/auth/security-log')).toHaveLength(1);

    await user.click(screen.getByRole('button', { name: 'Thu gọn' }));
    expect(within(list).getAllByRole('listitem')).toHaveLength(10);
  });

  it('downloads the same rows as a CSV file, and says when it cannot', async () => {
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:eve'), revokeObjectURL: vi.fn() }));
    api.queue(
      'GET /api/auth/security-log.csv',
      new Response('﻿time_utc\n', {
        status: 200,
        headers: { 'Content-Disposition': 'attachment; filename="eve-nhat-ky-bao-mat-20261128-0800.csv"' },
      }),
    );
    api.queue('GET /api/auth/security-log.csv', new Response('nope', { status: 500 }));
    const user = userEvent.setup();
    render(<SecurityLog />);
    await user.selectOptions(screen.getByLabelText('Loại'), 'login');
    await user.click(screen.getByRole('button', { name: 'Tải CSV' }));
    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    const link = click.mock.contexts[0] as HTMLAnchorElement;
    expect(link.download).toBe('eve-nhat-ky-bao-mat-20261128-0800.csv');
    expect(String(calls('GET', '/api/auth/security-log.csv')[0]?.[0])).toBe(
      '/api/auth/security-log.csv?days=90&category=login&important=true',
    );
    await user.click(screen.getByRole('button', { name: 'Tải CSV' }));
    expect(await screen.findByText('Chưa tải được tệp CSV.')).toBeInTheDocument();
    click.mockRestore();
  });
});

describe('Phím tắt', () => {
  function renderHotkey() {
    return render(
      <MemoryRouter initialEntries={['/chat']}>
        <input aria-label="Tin nhắn" />
        <ShortcutsHotkey />
        <Where />
      </MemoryRouter>,
    );
  }

  it('opens the list with "?" and closes it with Esc', async () => {
    const user = userEvent.setup();
    renderHotkey();
    await user.keyboard('?');
    const box = screen.getByRole('dialog', { name: 'Phím tắt' });
    expect(within(box).getByText('Gửi tin nhắn')).toBeInTheDocument();
    expect(within(box).getByRole('button', { name: 'Đóng' })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('leaves "?" alone while typing', async () => {
    const user = userEvent.setup();
    renderHotkey();
    await user.type(screen.getByLabelText('Tin nhắn'), 'sao vậy?');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByLabelText('Tin nhắn')).toHaveValue('sao vậy?');
  });

  it('points to the full list in Settings', async () => {
    const user = userEvent.setup();
    renderHotkey();
    await user.keyboard('?');
    await user.click(screen.getByRole('link', { name: 'Xem trong Cài đặt' }));
    expect(where()).toBe('/settings/shortcuts');
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});

describe('Giới thiệu', () => {
  const ABOUT = {
    version: '0.0.1',
    commit: '15780e1',
    built_at: '2026-11-28T08:00:00Z',
    python: '3.13.1',
    server_timezone: 'Asia/Ho_Chi_Minh',
    core_revision: 'c0003_notify_prefs',
    brains: [{ id: 'main0001', label: 'Brain chính', revision: '0014_learning_settings' }],
    packages: [{ name: 'fastapi', version: '0.125.0', license: 'MIT' }],
  };

  it('shows the version, the license and credit, the server and every library', async () => {
    api.queue('GET /api/system/about', jsonResponse(200, ABOUT));
    render(<AboutSection />);
    expect(await screen.findByText('Asia/Ho_Chi_Minh')).toBeInTheDocument();
    // Version and commit sit at the foot of the sidebar and in "Bản đang chạy", not here (M12).
    expect(screen.queryByText('15780e1')).toBeNull();
    expect(screen.getByText(/tham khảo ý tưởng từ dự án JAVIS OS/)).toBeInTheDocument();
    expect(screen.getByText(/Không sao chép mã nguồn/)).toBeInTheDocument();
    expect(screen.getByText('0014_learning_settings')).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'fastapi' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'react-router' })).toBeInTheDocument();
    const fonts = screen.getByText('Be Vietnam Pro').closest('li') as HTMLElement;
    expect(within(fonts).getByRole('link', { name: 'Toàn văn' })).toHaveAttribute('href', '/licenses/be-vietnam-pro-OFL-1.1.txt');
  });

  it('says plainly when the server cannot be asked', async () => {
    api.queue('GET /api/system/about', jsonResponse(500, { error: { code: 'internal', message: 'x' } }));
    render(<AboutSection />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Không tải được thông tin máy chủ.');
    expect(screen.getByRole('cell', { name: 'react-router' })).toBeInTheDocument();
  });
});
