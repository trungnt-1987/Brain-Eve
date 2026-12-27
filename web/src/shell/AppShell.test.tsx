// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { setBrain, setCsrfToken } from '../api';
import { type BrainInfo } from '../brains/api';
import { BrainsValueProvider } from '../brains/BrainsContext';
import i18n from '../i18n';
import { BRAIN, DISPLAY_DEFAULTS, jsonResponse, routedFetch, SESSION, withoutBrainPrefix } from '../test-utils';
import { asPhone, asTurningPhone } from '../test-phone';
import { setTheme } from '../ui/theme';
import { useKept } from '../ui/useKept';
import { usePhone } from '../ui/usePhone';
import { AppShell } from './AppShell';

const CARD = {
  id: 'k1',
  title: 'Cấu hình VLAN',
  description: '',
  column: 'backlog',
  position: 0,
  priority: 'high',
  labels: ['mạng'],
  due_at: null,
  source: 'web',
  version: 1,
  completed_at: null,
  created_at: '2026-11-18T00:00:00Z',
  updated_at: '2026-11-18T00:00:00Z',
};

const ITEM = {
  id: 7,
  kind: 'webhook',
  level: 'info',
  category: 'webhook',
  title: '[Grafana] CPU cao',
  body: '{"value": 97}',
  source_ref: 'webhook:abc',
  untrusted: true,
  read: false,
  archived: false,
  created_at: '2026-11-18T01:00:00Z',
};

const JOB = {
  id: 'j1',
  name: 'Kiểm tra backup',
  schedule_kind: 'cron',
  cron: '0 8 * * 1',
  run_at: null,
  interval_minutes: null,
  timezone: 'Asia/Ho_Chi_Minh',
  action: 'remind',
  payload: 'Xem Active Backup',
  provider: null,
  enabled: true,
  next_run_at: '2026-11-23T01:00:00Z',
  last_run_at: null,
  last_status: null,
  last_error: null,
  run_count: 0,
  created_at: '2026-11-18T00:00:00Z',
};

let api: ReturnType<typeof routedFetch>;

function bodyOf(call: number): unknown {
  const init = api.fn.mock.calls[call]?.[1];
  return init?.body ? JSON.parse(String(init.body)) : undefined;
}

function callsTo(key: string): number[] {
  return api.fn.mock.calls
    .map((c, i) => [`${c[1]?.method ?? 'GET'} ${withoutBrainPrefix(String(c[0])).split('?')[0]}`, i] as const)
    .filter(([k]) => k === key)
    .map(([, i]) => i);
}

beforeEach(async () => {
  api = routedFetch({
    'GET /api/inbox/unread-count': () => jsonResponse(200, { count: 1 }),
    'GET /api/inbox': () => jsonResponse(200, [ITEM]),
    'GET /api/kanban': () => jsonResponse(200, { backlog: [CARD], todo: [], doing: [], done: [] }),
    'POST /api/kanban/cards': () => jsonResponse(201, { ...CARD, id: 'k2', title: 'Mới' }),
    'POST /api/kanban/cards/k1/move': () => jsonResponse(200, { ...CARD, column: 'todo', version: 2 }),
    'GET /api/jobs/meta': () =>
      jsonResponse(200, { timezone: 'Asia/Ho_Chi_Minh', now: '2026-11-18T08:00:00+07:00', scheduler_running: true }),
    'GET /api/jobs': () => jsonResponse(200, [JOB]),
    'POST /api/jobs': () => jsonResponse(201, JOB),
    'GET /api/webhooks': () => jsonResponse(200, []),
    'GET /api/mcp/servers': () => jsonResponse(200, []),
    'GET /api/mcp/catalog': () => jsonResponse(200, []),
    'POST /api/webhooks': () =>
      jsonResponse(201, {
        endpoint: {
          id: 'w1',
          name: 'Grafana',
          scheme: 'eve',
          action: 'inbox',
          enabled: true,
          received_count: 0,
          last_received_at: null,
          created_at: '2026-11-18T00:00:00Z',
          path: '/webhooks/in/w1',
        },
        secret: 's3cr3t-value',
      }),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  window.localStorage.clear();
  setTheme('system');
  signOut.mockReset();
  lock.mockReset();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setBrain(null);
});

const signOut = vi.fn();
const lock = vi.fn();
const reload = vi.fn(() => Promise.resolve());

function renderShell(path = '/overview', brains: BrainInfo[] = [BRAIN], maxBrains = 10) {
  setBrain(BRAIN.id);
  return render(
    <BrainsValueProvider value={{ current: BRAIN, brains, maxBrains, reload }}>
      <MemoryRouter initialEntries={[path]}>
        <AppShell session={SESSION} onSignOut={signOut} onLock={lock} onSessionChange={vi.fn()} />
      </MemoryRouter>
    </BrainsValueProvider>,
  );
}

function nav(name: string | RegExp) {
  return within(screen.getByRole('navigation', { name: 'Điều hướng chính' })).getByRole('link', { name });
}


describe('AppShell', () => {
  it('takes the number of unread notices from the live stream, not from a request of its own (DEV4-10)', async () => {
    let ready: (event: { data: string }) => void = () => undefined;
    vi.stubGlobal(
      'EventSource',
      class {
        onerror = null;
        close() {}
        addEventListener(name: string, run: typeof ready) {
          if (name === 'ready') ready = run;
        }
      },
    );
    renderShell();
    await screen.findByText(/^Chào buổi/);
    act(() => ready({ data: '{"unread": 7}' }));
    expect(await screen.findByRole('button', { name: /7/ })).toBeInTheDocument();
    expect(vi.mocked(fetch).mock.calls.filter(([url]) => String(url).includes('unread-count'))).toHaveLength(0);
  });

  it('opens on Overview with the brand, the screen list and the unread count on the bell', async () => {
    renderShell('/');
    expect(screen.getByRole('heading', { level: 1, name: 'Tổng quan' })).toBeInTheDocument();
    expect(screen.getByText(/^Chào buổi (sáng|chiều|tối), Trung$/)).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Eve Brain' })).toBeInTheDocument();
    expect(nav('Tổng quan')).toHaveAttribute('aria-current', 'page');
    expect(document.title).toBe('Tổng quan · Eve Brain');
    const bell = await screen.findByRole('button', { name: 'Thông báo, 1 chưa đọc' });
    expect(within(bell).getByText('1')).toBeInTheDocument();
    expect(within(screen.getByRole('navigation', { name: 'Điều hướng chính' })).queryByRole('link', { name: /Thông báo/ })).toBeNull();
  });

  it('toggles light and dark from the icon at the foot of the sidebar (M12)', async () => {
    const user = userEvent.setup();
    renderShell();
    const banner = within(screen.getByRole('banner'));
    // The top bar keeps the Brain picker, "Phê duyệt" (Đợt 3, 3A), the bell, light/dark (M12 03/12,
    // beside the lock) and Lock.
    // The picker is named by hidden text (WCAG 2.5.3), the others by aria-label.
    const names = banner.getAllByRole('button').map((b) => b.getAttribute('aria-label') ?? b.querySelector('.visually-hidden')?.textContent);
    expect(names).toEqual([
      'Bộ não đang dùng: Brain chính. Mở danh sách',
      expect.stringMatching(/^Phê duyệt/),
      expect.stringMatching(/^Thông báo/),
      'Chuyển sang chế độ Tối',
      'Khoá màn hình',
    ]);
    await user.click(banner.getByRole('button', { name: 'Chuyển sang chế độ Tối' }));
    expect(document.documentElement.dataset.theme).toBe('dark');
    await user.click(banner.getByRole('button', { name: 'Chuyển sang chế độ Sáng' }));
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(banner.queryByRole('link')).toBeNull();
    // No second copy of light/dark in the sidebar foot (Cổng 3, UI-017).
    const tools = within(screen.getByRole('group', { name: 'Ngôn ngữ' }));
    expect(tools.queryByRole('button', { name: /chế độ/ })).toBeNull();
  });

  it('"Cài đặt hệ thống" opens Settings at once; avatar + name share a row with the icon tools, above the version (M12 03/12)', async () => {
    const user = userEvent.setup();
    const { container } = renderShell('/overview');
    expect(screen.queryByRole('button', { name: /mở menu tài khoản$/ })).toBeNull();
    const link = screen.getByRole('link', { name: 'Cài đặt hệ thống' });
    expect(link).toHaveAttribute('href', '/settings');
    const foot = container.querySelector('.side-foot');
    // Settings link, then the row of who is signed in with the language on the right, then the
    // version line. The lock is in the top bar (and in the menu sheet of a phone, v0.1.29).
    expect(foot?.querySelector('.am-btn + .foot-row + .side-meta')).not.toBeNull();
    const row = foot?.querySelector('.foot-row') as HTMLElement;
    expect(row.querySelector('.am-me + .foot-tools')).not.toBeNull();
    expect(row.querySelector('.am-me')).toHaveTextContent('trung');
    expect(row.querySelector('.am-me')).not.toHaveAttribute('title');
    expect(row).not.toHaveTextContent('Chủ sở hữu');
    const tools = within(row.querySelector('.foot-tools') as HTMLElement);
    expect(tools.queryByRole('button', { name: 'Khoá màn hình' })).toBeNull();
    expect(tools.getByRole('button', { name: /^Ngôn ngữ: Tiếng Việt/ })).toHaveTextContent('VI');
    // The version line shows the version only; "Đăng xuất" moved into Cài đặt hệ thống (v0.1.13).
    const meta = foot?.querySelector('.side-meta') as HTMLElement;
    expect(meta).not.toHaveTextContent('Eve');
    expect(within(meta).queryByRole('button', { name: 'Đăng xuất' })).toBeNull();
    await user.click(link);
    expect(await screen.findByRole('heading', { level: 1, name: 'Cài đặt' }, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Cài đặt hệ thống' })).toHaveAttribute('aria-current', 'page');
  });

  it('keeps old inbox links working', async () => {
    renderShell('/inbox');
    expect(await screen.findByRole('heading', { level: 1, name: 'Thông báo' }, { timeout: 8000 })).toBeInTheDocument();
  });

  it('gives each screen its own URL and sends unknown paths to Overview', async () => {
    const user = userEvent.setup();
    renderShell('/no-such-screen');
    expect(screen.getByRole('heading', { level: 1, name: 'Tổng quan' })).toBeInTheDocument();
    await user.click(nav('Tự học'));
    expect(await screen.findByRole('heading', { level: 1, name: 'Tự học' }, { timeout: 8000 })).toBeInTheDocument();
    expect(nav('Tự học')).toHaveAttribute('aria-current', 'page');
  });

  it('collapses the sidebar to icons and remembers it', async () => {
    const user = userEvent.setup();
    const { container } = renderShell();
    await user.click(screen.getByRole('button', { name: 'Thu gọn thanh bên' }));
    expect(container.querySelector('.app')).toHaveClass('collapsed');
    expect(window.localStorage.getItem('eve.sidebar.collapsed')).toBe('1');
    expect(screen.getByRole('button', { name: 'Mở rộng thanh bên' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('has the daily screens on top, then the groups "Công việc", "Trợ lý AI" and "Kết nối", and remembers one folded (G1, A2)', async () => {
    const user = userEvent.setup();
    renderShell();
    const navEl = screen.getByRole('navigation', { name: 'Điều hướng chính' });
    expect(within(navEl).getAllByRole('link').map((l) => l.textContent)).toEqual([
      'Tổng quan',
      'Trò chuyện',
      'Second Brain',
      'Tệp tin',
      'Dự án',
      'Nhiệm vụ',
      'Cuộc họp',
      'Việc định kỳ',
      'Trợ lý',
      'Team',
      'Chatbot',
      'Kỹ năng',
      'Tự học',
      'Kết nối MCP',
      'Kênh nhắn tin',
      'Webhook',
      'Eve Store',
    ]);
    // Nothing that is not built yet is in the menu (G5).
    expect(within(navEl).queryByText('Sắp có')).toBeNull();
    expect(within(navEl).getByRole('button', { name: 'Công việc' })).toHaveAttribute('aria-expanded', 'true');
    expect(within(navEl).getByRole('button', { name: 'Trợ lý AI' })).toHaveAttribute('aria-expanded', 'true');
    const group = within(navEl).getByRole('button', { name: 'Kết nối' });
    expect(group).toHaveAttribute('aria-expanded', 'true');
    await user.click(group);
    expect(group).toHaveAttribute('aria-expanded', 'false');
    expect(window.localStorage.getItem('eve.nav.closed')).toBe('["learn"]');
    expect(within(navEl).queryByRole('link', { name: 'Kết nối MCP' })).toBeNull();
    await user.click(group);
    expect(nav('Kết nối MCP')).toBeInTheDocument();
  });

  it('gives channels and webhooks screens of their own; "Kết nối MCP" has two tabs (M12 03/12)', async () => {
    const user = userEvent.setup();
    renderShell('/connections/webhooks');
    // The old tab address lands on the new screen.
    expect(await screen.findByRole('heading', { level: 1, name: 'Webhook' }, { timeout: 8000 })).toBeInTheDocument();
    expect(nav('Webhook')).toHaveAttribute('aria-current', 'page');
    expect(nav('Kết nối MCP')).not.toHaveAttribute('aria-current');
    await user.click(nav('Kênh nhắn tin'));
    expect(await screen.findByRole('heading', { level: 1, name: 'Kênh nhắn tin' }, { timeout: 8000 })).toBeInTheDocument();
    await user.click(nav('Kết nối MCP'));
    expect(await screen.findByRole('heading', { level: 1, name: 'Kết nối MCP' }, { timeout: 8000 })).toBeInTheDocument();
    const tabs = within(await screen.findByRole('navigation', { name: 'Kết nối MCP' }));
    expect(tabs.getAllByRole('link').map((l) => l.getAttribute('href'))).toEqual(['/connections', '/connections/library']);
    expect(await tabs.findByRole('link', { name: 'Đang kết nối 0' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('region', { name: 'Đang kết nối' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Thư viện MCP' })).toBeNull();
    await user.click(tabs.getByRole('link', { name: 'Thư viện MCP' }));
    expect(tabs.getByRole('link', { name: 'Thư viện MCP' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('region', { name: 'Thư viện MCP' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Đang kết nối' })).toBeNull();
    expect(nav('Kết nối MCP')).toHaveAttribute('aria-current', 'page');
  });

  it('puts a red dot on "Đang kết nối" when an enabled MCP server failed', async () => {
    api.queue(
      'GET /api/mcp/servers',
      jsonResponse(200, [{ id: 'gh', name: 'GitHub', enabled: true, last_error: 'boom', transport: 'http', url: 'https://x', default_level: 'readonly', trust_annotations: false, secrets: [], tools: [] }]),
    );
    renderShell('/connections/library');
    const tabs = within(await screen.findByRole('navigation', { name: 'Kết nối MCP' }));
    expect(await tabs.findByRole('link', { name: 'Đang kết nối (cần xem)' })).toHaveAttribute('href', '/connections');
  });

  it('opens the admin screens as sections of Settings, from their old addresses too (G3, G5)', async () => {
    renderShell('/backup');
    expect(await screen.findByRole('heading', { level: 1, name: 'Cài đặt' }, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: 'Sao lưu' })).toBeInTheDocument();
    expect(screen.getByText('Trạng thái, lịch sử và nơi lưu bản sao lưu.')).toBeInTheDocument();
    const sections = within(screen.getByRole('navigation', { name: 'Các mục cài đặt' }));
    const system = within(sections.getByRole('list', { name: 'Hệ thống' }));
    expect(system.getAllByRole('link').map((l) => l.getAttribute('href'))).toEqual([
      '/settings/brains',
      '/settings/usage',
      '/settings/backup',
      '/settings/tools',
      '/settings/remote',
      '/settings/update',
    ]);
    // "Giới thiệu" heads the whole list (v0.1.16), then "Models AI" (M12 03/12).
    expect(sections.getAllByRole('link')[0]).toHaveTextContent('Giới thiệu');
    expect(sections.getAllByRole('link')[1]).toHaveTextContent('Models AI');
    expect(sections.getByRole('link', { name: 'Models AI' })).not.toHaveClass('set-soon');
    expect(system.queryByText('Sắp có')).toBeNull();
    expect(system.getByRole('link', { name: 'Bộ não' })).not.toHaveClass('set-soon');
    expect(system.getByRole('link', { name: 'Sao lưu' })).toHaveAttribute('aria-current', 'page');
  });

  it('brain picker lists the Brains with their actions, create, upload and folder, and closes on Escape (M12)', async () => {
    const user = userEvent.setup();
    renderShell();
    const button = screen.getByRole('button', { name: 'Bộ não đang dùng: Brain chính. Mở danh sách' });
    await user.click(button);
    const dialog = screen.getByRole('dialog', { name: 'Chọn bộ não' });
    expect(within(dialog).getByRole('button', { name: /^Brain chính/ })).toHaveFocus();
    expect(within(dialog).getByRole('button', { name: 'Tạo bộ não' })).toBeEnabled();
    expect(within(dialog).getByRole('button', { name: 'Tải lên bộ não (.zip)' })).toBeEnabled();
    expect(within(dialog).getByRole('button', { name: 'Mở thư mục ngoài' })).toBeEnabled();
    expect(within(dialog).getByRole('button', { name: 'Đổi tên Brain chính' })).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Tải về Brain chính (.zip)' })).toBeInTheDocument();
    // The default Brain cannot be deleted from here.
    expect(within(dialog).getByRole('button', { name: /Không xoá được bộ não mặc định/ })).toBeDisabled();
    expect(within(dialog).getByRole('link', { name: 'Quản lý' })).toHaveAttribute('href', '/settings/brains');
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(button).toHaveFocus();
    await user.click(button);
    await user.click(screen.getByRole('heading', { level: 1 }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('brain picker opens another Brain on the same screen with a full page load', async () => {
    const assign = vi.fn();
    vi.stubGlobal('location', { ...window.location, assign });
    const other = { ...BRAIN, id: 'work0002', label: 'Công ty', position: 1, is_default: false, paused: true };
    const user = userEvent.setup();
    renderShell('/tasks', [BRAIN, other]);
    await user.click(screen.getByRole('button', { name: /Bộ não đang dùng/ }));
    const dialog = screen.getByRole('dialog', { name: 'Chọn bộ não' });
    expect(within(dialog).getByRole('button', { name: /^Brain chính/ })).toHaveAttribute('aria-current', 'true');
    expect(within(dialog).getByText(/Tạm dừng/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: /^Công ty/ }));
    expect(assign).toHaveBeenCalledWith('/b/work0002/tasks');
  });

  it('brain picker creates a Brain and opens it, and shows the server error', async () => {
    const assign = vi.fn();
    vi.stubGlobal('location', { ...window.location, assign });
    api.queue('POST /api/brains', jsonResponse(409, { error: { code: 'conflict', message: 'x' } }));
    api.queue('POST /api/brains', jsonResponse(201, { ...BRAIN, id: 'new00003', label: 'Gia đình', is_default: false }));
    const user = userEvent.setup();
    renderShell();
    await user.click(screen.getByRole('button', { name: /Bộ não đang dùng/ }));
    await user.click(screen.getByRole('button', { name: 'Tạo bộ não' }));
    const name = screen.getByLabelText('Tên bộ não mới');
    expect(name).toHaveFocus();
    await user.type(name, 'Gia đình');
    await user.click(screen.getByRole('button', { name: 'Tạo và mở' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Đã có bộ não trùng tên.');
    expect(assign).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Tạo và mở' }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith('/b/new00003/overview'));
    // The Brains list is shared by all Brains, so it is not under /api/b/<id>.
    expect(api.fn.mock.calls.filter((c) => String(c[0]) === '/api/brains')).toHaveLength(2);
    expect(bodyOf(callsTo('POST /api/brains')[0] ?? -1)).toEqual({ label: 'Gia đình' });
  });

  it('brain picker turns create off at the limit', async () => {
    const user = userEvent.setup();
    renderShell('/overview', [BRAIN], 1);
    await user.click(screen.getByRole('button', { name: /Bộ não đang dùng/ }));
    expect(screen.getByRole('button', { name: 'Tạo bộ não' })).toBeDisabled();
    expect(screen.getByText(/Đã đủ 1 bộ não/)).toBeInTheDocument();
  });

  it('sends screen requests under the Brain of the page', async () => {
    renderShell('/tasks');
    expect(await screen.findByText('Cấu hình VLAN')).toBeInTheDocument();
    const urls = api.fn.mock.calls.map((c) => String(c[0]));
    expect(urls).toContain('/api/b/main0001/kanban');
    expect(urls.some((u) => u === '/api/kanban')).toBe(false);
  });

  it('switches language with VI/EN at the foot, opens Settings from System settings and signs out (M12)', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(screen.getByRole('button', { name: /^Ngôn ngữ: Tiếng Việt/ }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Overview' })).toBeInTheDocument();
    await user.click(screen.getByRole('link', { name: 'System settings' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Settings' }, { timeout: 8000 })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Language: English/ })).toHaveTextContent('EN');
    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(signOut).toHaveBeenCalledTimes(1);
  });

  it('sends the old Account address to its Settings section', async () => {
    renderShell('/account');
    expect(await screen.findByRole('heading', { level: 2, name: 'Tài khoản và bảo mật' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1, name: 'Cài đặt' })).toBeInTheDocument();
    expect(within(screen.getByRole('main')).getByText('trung')).toBeInTheDocument();
  });

  it('opens Settings from "Cài đặt hệ thống" and switches the colour mode there', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(screen.getByRole('link', { name: 'Cài đặt hệ thống' }));
    expect(screen.getByRole('heading', { level: 1, name: 'Cài đặt' })).toBeInTheDocument();
    // A narrow screen (as in this test browser) lists the sections first.
    await user.click(within(screen.getByRole('navigation', { name: 'Các mục cài đặt' })).getByRole('link', { name: /Hiển thị/ }));
    await user.click(screen.getByRole('radio', { name: 'Sáng' }));
    expect(document.documentElement.dataset.theme).toBe('light');
    await user.click(screen.getByRole('radio', { name: 'Hệ thống' }));
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });

  it('lists inbox items and flags external data', async () => {
    const user = userEvent.setup();
    renderShell();
    // The bell opens its box (round 11, T1); the full page is one link away.
    await user.click(await within(screen.getByRole('banner')).findByRole('button', { name: /^Thông báo/ }));
    const box = await screen.findByRole('dialog', { name: 'Thông báo' });
    expect(await within(box).findByText('[Grafana] CPU cao')).toBeInTheDocument();
    await user.click(within(box).getByRole('link', { name: 'Mở trang Thông báo' }));
    expect(screen.queryByRole('dialog', { name: 'Thông báo' })).toBeNull();
    expect(await screen.findByRole('button', { name: '[Grafana] CPU cao' })).toBeInTheDocument();
    expect(screen.getByText('Dữ liệu bên ngoài, chưa kiểm chứng')).toBeInTheDocument();
    api.queue('PATCH /api/inbox/7', jsonResponse(200, { ...ITEM, read: true }));
    await user.click(screen.getByRole('button', { name: 'Đã đọc: [Grafana] CPU cao' }));
    await waitFor(() => expect(callsTo('PATCH /api/inbox/7')).toHaveLength(1));
    expect(bodyOf(callsTo('PATCH /api/inbox/7')[0] as number)).toEqual({ read: true });
    const init = api.fn.mock.calls[callsTo('PATCH /api/inbox/7')[0] as number]?.[1];
    expect((init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
  });

  it('adds a task and moves it with the keyboard, with "Hoàn tác" (round 10)', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(nav('Nhiệm vụ'));
    expect(screen.getByRole('heading', { level: 1, name: 'Nhiệm vụ' })).toBeInTheDocument();
    const backlog = await screen.findByTestId('col-backlog');
    const open = await within(backlog).findByRole('button', { name: 'Mở thẻ Cấu hình VLAN' });
    expect(within(backlog).getByText('Ưu tiên cao')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Tất cả/ })).toHaveAttribute('aria-pressed', 'true');

    await user.type(screen.getByLabelText('Thêm việc…'), 'Mới');
    await user.click(screen.getByRole('button', { name: 'Thêm' }));
    await waitFor(() => expect(callsTo('POST /api/kanban/cards')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/kanban/cards')[0] as number)).toEqual({ title: 'Mới' });

    open.focus();
    await user.keyboard('{Alt>}{ArrowRight}{/Alt}');
    await waitFor(() => expect(callsTo('POST /api/kanban/cards/k1/move')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/kanban/cards/k1/move')[0] as number)).toEqual({
      version: 1,
      column: 'todo',
      index: 10000,
    });
    expect(await screen.findByText('Đã chuyển "Cấu hình VLAN" sang Cần làm.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    await waitFor(() => expect(callsTo('POST /api/kanban/cards/k1/move')).toHaveLength(2));
    expect(bodyOf(callsTo('POST /api/kanban/cards/k1/move')[1] as number)).toEqual({
      version: 2,
      column: 'backlog',
      index: 0,
    });
  });

  it('reloads the board after a version conflict', async () => {
    const user = userEvent.setup();
    api.queue('POST /api/kanban/cards/k1/move', jsonResponse(409, { error: { code: 'conflict', message: 'x' } }));
    renderShell('/tasks');
    const backlog = await screen.findByTestId('col-backlog');
    const open = await within(backlog).findByRole('button', { name: 'Mở thẻ Cấu hình VLAN' });
    open.focus();
    await user.keyboard('{Alt>}{ArrowRight}{/Alt}');
    expect(await screen.findByText('Thẻ vừa đổi ở nơi khác; đã tải lại.')).toBeInTheDocument();
    await waitFor(() => expect(callsTo('GET /api/kanban').length).toBeGreaterThan(1));
  });

  it('creates a weekly reminder from the friendly schedule on "Eve làm" (round 10, E4)', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(nav('Nhiệm vụ'));
    await user.click(screen.getByRole('tab', { name: 'Eve làm' }));
    expect(await screen.findByText('Kiểm tra backup')).toBeInTheDocument();
    expect(screen.getByText('Thứ Hai, lúc 08:00')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Việc mới cho Eve' }));
    expect(screen.getByText('Múi giờ: Asia/Ho_Chi_Minh')).toBeInTheDocument();
    expect(screen.getByText('Thứ Hai đến Thứ Bảy, lúc 08:00')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Tên'), 'Họp tuần');
    await user.type(screen.getByLabelText('Nội dung nhắc'), 'Chuẩn bị báo cáo');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    await waitFor(() => expect(callsTo('POST /api/jobs')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/jobs')[0] as number)).toEqual({
      name: 'Họp tuần',
      payload: 'Chuẩn bị báo cáo',
      action: 'remind',
      schedule: { kind: 'cron', cron: '0 8 * * 1-6' },
    });
  });

  it('makes a webhook on the Webhook screen and shows the secret once', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(nav('Webhook'));
    expect(screen.getByRole('heading', { level: 1, name: 'Webhook' })).toBeInTheDocument();
    // D1/F3, F7 (M12a): an empty list shows a box with the button; the form has a label and a
    // line of help per field, and the signature details stay folded.
    await user.click(await screen.findByRole('button', { name: 'Tạo webhook đầu tiên' }));
    expect(screen.getByLabelText('Cách xác thực')).toHaveValue('eve');
    expect(screen.getByLabelText('Gửi tới')).toHaveAccessibleDescription('Nơi mỗi sự kiện hiện ra trong Eve.');
    await user.type(screen.getByLabelText('Tên'), 'Grafana');
    await user.click(screen.getByRole('button', { name: 'Tạo webhook' }));
    expect(await screen.findByText('s3cr3t-value')).toBeInTheDocument();
    expect(screen.getByText(`${window.location.origin}/webhooks/in/w1`)).toBeInTheDocument();
  });

  it('sends old reminder links to "Eve làm" and uses the zone of Settings › Display (M9.2)', async () => {
    api.queue('GET /api/auth/display', jsonResponse(200, { ...DISPLAY_DEFAULTS, timezone: 'Europe/Berlin' }));
    const user = userEvent.setup();
    renderShell('/reminders');
    expect(await screen.findByText('Kiểm tra backup')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Eve làm' })).toHaveAttribute('aria-selected', 'true');
    await user.click(screen.getByRole('button', { name: 'Việc mới cho Eve' }));
    expect(await screen.findByText('Múi giờ: Europe/Berlin')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Tên'), 'Họp tuần');
    await user.type(screen.getByLabelText('Nội dung nhắc'), 'Chuẩn bị');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    await waitFor(() => expect(callsTo('POST /api/jobs')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/jobs')[0] as number)).toMatchObject({
      schedule: { kind: 'cron', cron: '0 8 * * 1-6', timezone: 'Europe/Berlin' },
    });
  });

  it('paints the account palette in the shell and drops it on sign-out', async () => {
    api.queue('GET /api/auth/display', jsonResponse(200, { ...DISPLAY_DEFAULTS, palette: 'violet' }));
    const view = renderShell();
    await waitFor(() => expect(document.documentElement.dataset.palette).toBe('violet'));
    view.unmount();
    expect(document.documentElement.dataset.palette).toBeUndefined();
  });

  it('shows a Vietnamese message when a reminder time is in the past (N-2)', async () => {
    const user = userEvent.setup();
    api.queue(
      'POST /api/jobs',
      jsonResponse(400, { error: { code: 'run_at_in_past', message: 'run_at must be in the future' } }),
    );
    renderShell('/tasks?tab=eve');
    await screen.findByText('Kiểm tra backup');
    await user.click(screen.getByRole('button', { name: 'Việc mới cho Eve' }));
    await user.type(screen.getByLabelText('Tên'), 'Họp');
    await user.click(screen.getByRole('radio', { name: 'Một lần' }));
    await user.type(screen.getByLabelText('Ngày giờ'), '2020-01-01T08:00');
    await user.type(screen.getByLabelText('Nội dung nhắc'), 'Chuẩn bị');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));

    expect(await screen.findByText('Thời điểm nhắc phải ở tương lai.')).toBeInTheDocument();
    expect(screen.queryByText(/must be in the future/)).not.toBeInTheDocument();
    expect(bodyOf(callsTo('POST /api/jobs')[0] as number)).toMatchObject({
      schedule: { kind: 'once', run_at: '2020-01-01T08:00' },
    });
  });

  it('locks from the top bar; there is no "Ẩn nội dung" any more (M12)', async () => {
    const user = userEvent.setup();
    const { container } = renderShell();
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: 'Khoá màn hình' }));
    expect(lock).toHaveBeenCalledTimes(1);
    await user.keyboard('{Control>}{Shift>}H{/Shift}{/Control}');
    expect(screen.queryByRole('dialog', { name: 'Nội dung đang được ẩn' })).toBeNull();
    expect(container.querySelector('.app > .main')).not.toHaveAttribute('inert');
  });

  describe('phone bottom bar (PR10, P4)', () => {
    function bar() {
      return within(screen.getByRole('navigation', { name: 'Điều hướng nhanh' }));
    }

    it('reads Thêm, Dự án, Nhiệm vụ, Trò chuyện, Tổng quan from left to right, without Thông báo', async () => {
      renderShell('/tasks');
      const items = [...screen.getByRole('navigation', { name: 'Điều hướng nhanh' }).querySelectorAll('.bb-item')];
      expect(items.map((el) => el.getAttribute('aria-label') ?? el.textContent)).toEqual([
        'Thêm, mở toàn bộ menu',
        'Dự án',
        'Nhiệm vụ',
        'Trò chuyện',
        'Tổng quan',
      ]);
      expect(bar().getByRole('link', { name: 'Dự án' })).toHaveAttribute('href', '/projects');
      expect(bar().getByRole('link', { name: 'Tổng quan' })).toHaveAttribute('href', '/overview');
      expect(bar().getByRole('link', { name: 'Trò chuyện' })).toHaveAttribute('href', '/chat');
      expect(bar().getByRole('link', { name: 'Nhiệm vụ' })).toHaveAttribute('aria-current', 'page');
      expect(bar().getByRole('button', { name: 'Thêm, mở toàn bộ menu' })).toHaveAttribute('aria-expanded', 'false');
      // Notifications live on the bell of the top bar only (owner 04/12).
      expect(bar().queryByRole('link', { name: /Thông báo/ })).toBeNull();
      expect(await screen.findByRole('button', { name: /Thông báo/ })).toBeInTheDocument();
      // The ☰ button of the top bar is gone: "Thêm" is the one way to the whole menu.
      expect(screen.queryByRole('button', { name: 'Mở menu' })).toBeNull();
    });

    describe('on a phone (v0.1.29)', () => {
      beforeEach(() => asPhone());

      const more = () => bar().getByRole('button', { name: 'Thêm, mở toàn bộ menu' });
      const sheet = () => screen.findByRole('dialog', { name: 'Menu' });

      it('has no sidebar: one top bar with the screen, the Brain, "Phê duyệt", the bell and "⋯"', async () => {
        const { container } = renderShell('/tasks');
        expect(document.documentElement).toHaveClass('phone-ui');
        expect(container.querySelector('.side')).toBeNull();
        const banner = within(screen.getByRole('banner'));
        expect(banner.getByRole('heading', { level: 1, name: 'Nhiệm vụ' })).toBeInTheDocument();
        expect(banner.getByRole('button', { name: /Bộ não đang dùng: Brain chính/ })).toBeInTheDocument();
        expect(await banner.findByRole('button', { name: /^Thông báo/ })).toBeInTheDocument();
        // "Phê duyệt" stands right before the bell, as on a computer (v0.1.31).
        const approvals = banner.getByRole('button', { name: /^Phê duyệt/ });
        expect(container.querySelector('.pb-bell .ap-button + .nt-bell')?.previousElementSibling).toBe(approvals);
        // Light/dark and the lock moved into the menu.
        expect(banner.queryByRole('button', { name: 'Khoá màn hình' })).toBeNull();
        expect(banner.queryByRole('button', { name: /chế độ/ })).toBeNull();
      });

      it('forgets what a form of the phone held once another screen is opened on its side', async () => {
        const user = userEvent.setup();
        const turn = asTurningPhone();
        function Typed() {
          const [text, setText] = useKept('shell.test', '');
          return <input aria-label="Ô thử" value={text} onChange={(e) => setText(e.target.value)} />;
        }
        const OnPhone = () => (usePhone() ? <Typed /> : null);
        setBrain(BRAIN.id);
        render(
          <BrainsValueProvider value={{ current: BRAIN, brains: [BRAIN], maxBrains: 10, reload }}>
            <MemoryRouter initialEntries={['/projects']}>
              <AppShell session={SESSION} onSignOut={signOut} onLock={lock} onSessionChange={vi.fn()} />
              <OnPhone />
            </MemoryRouter>
          </BrainsValueProvider>,
        );
        const typed = () => screen.getByRole('textbox', { name: 'Ô thử' });
        await user.type(typed(), 'mật khẩu');
        turn(false);
        turn(true);
        expect(typed()).toHaveValue('mật khẩu');
        turn(false);
        await user.click(nav('Tệp tin'));
        await waitFor(() => expect(document.title).toMatch(/^Tệp tin/));
        turn(true);
        expect(typed()).toHaveValue('');
      });

      it('keeps the line under the title behind "⋯ > Giải thích trang này"', async () => {
        const user = userEvent.setup();
        renderShell('/tasks');
        const help = i18n.t('sub.tasks');
        expect(screen.queryByText(help)).toBeNull();
        await user.click(await screen.findByRole('button', { name: 'Thao tác của trang' }));
        await user.click(screen.getByRole('button', { name: 'Giải thích trang này' }));
        expect(within(screen.getByRole('dialog', { name: 'Giải thích: Nhiệm vụ' })).getByText(help)).toBeInTheDocument();
      });

      it('"Thêm" opens the menu sheet with the focus inside, Escape gives it back to "Thêm"', async () => {
        const user = userEvent.setup();
        renderShell();
        await user.click(more());
        const box = await sheet();
        expect(box).toHaveFocus();
        expect(more()).toHaveAttribute('aria-expanded', 'true');
        for (const name of ['Second Brain', 'Tệp tin', 'Việc định kỳ', 'Phê duyệt', 'Chatbot', 'Tự học']) {
          expect(within(box).getByRole('link', { name })).toBeInTheDocument();
        }
        // What the bottom bar has already is not repeated.
        expect(within(box).queryByRole('link', { name: 'Trò chuyện' })).toBeNull();
        await user.keyboard('{Escape}');
        expect(screen.queryByRole('dialog', { name: 'Menu' })).toBeNull();
        expect(more()).toHaveFocus();
      });

      it('following a link of the menu closes it and moves the focus to the new screen', async () => {
        const user = userEvent.setup();
        renderShell();
        await user.click(more());
        await user.click(within(await sheet()).getByRole('link', { name: 'Webhook' }));
        expect(screen.queryByRole('dialog', { name: 'Menu' })).toBeNull();
        expect(await screen.findByRole('heading', { level: 1, name: 'Webhook' })).toBeInTheDocument();
        expect(screen.getByRole('main')).toHaveFocus();
      });

      it('changes light/dark and language, locks and opens Settings from the foot of the menu', async () => {
        const user = userEvent.setup();
        renderShell();
        await user.click(more());
        const box = within(await sheet());
        await user.click(box.getByRole('button', { name: 'Chuyển sang chế độ Tối' }));
        expect(document.documentElement.dataset.theme).toBe('dark');
        expect(box.getByRole('button', { name: /^Ngôn ngữ: Tiếng Việt/ })).toBeInTheDocument();
        expect(box.getByRole('link', { name: 'Cài đặt hệ thống' })).toHaveAttribute('href', '/settings');
        await user.click(box.getByRole('button', { name: 'Khoá màn hình' }));
        expect(lock).toHaveBeenCalledTimes(1);
      });
    });
  });
});
