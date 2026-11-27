// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { setBrain, setCsrfToken } from '../api';
import { type BrainInfo } from '../brains/api';
import { BrainsValueProvider } from '../brains/BrainsContext';
import i18n from '../i18n';
import { BRAIN, DISPLAY_DEFAULTS, jsonResponse, routedFetch, SESSION, withoutBrainPrefix } from '../test-utils';
import { setTheme } from '../ui/theme';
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
  engine: null,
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
  it('opens on Overview with the brand, the screen list and the unread count on the bell', async () => {
    renderShell('/');
    expect(screen.getByRole('heading', { level: 1, name: 'Tổng quan' })).toBeInTheDocument();
    expect(screen.getByText(/^Chào buổi (sáng|chiều|tối), anh Trung$/)).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Eve' })).toBeInTheDocument();
    expect(nav('Tổng quan')).toHaveAttribute('aria-current', 'page');
    expect(document.title).toBe('Tổng quan · Eve One');
    const bell = await screen.findByRole('link', { name: 'Thông báo, 1 chưa đọc' });
    expect(within(bell).getByText('1')).toBeInTheDocument();
    expect(within(screen.getByRole('navigation', { name: 'Điều hướng chính' })).queryByRole('link', { name: /Thông báo/ })).toBeNull();
  });

  it('toggles light and dark from the top bar', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(screen.getByRole('button', { name: 'Chuyển sang chế độ Tối' }));
    expect(document.documentElement.dataset.theme).toBe('dark');
    await user.click(screen.getByRole('button', { name: 'Chuyển sang chế độ Sáng' }));
    expect(document.documentElement.dataset.theme).toBe('light');
  });

  it('keeps old inbox links working', () => {
    renderShell('/inbox');
    expect(screen.getByRole('heading', { level: 1, name: 'Thông báo' })).toBeInTheDocument();
  });

  it('gives each screen its own URL and sends unknown paths to Overview', async () => {
    const user = userEvent.setup();
    renderShell('/no-such-screen');
    expect(screen.getByRole('heading', { level: 1, name: 'Tổng quan' })).toBeInTheDocument();
    await user.click(nav('Sao lưu'));
    expect(screen.getByRole('heading', { level: 1, name: 'Sao lưu' })).toBeInTheDocument();
    expect(nav('Sao lưu')).toHaveAttribute('aria-current', 'page');
    expect(screen.getByText(/Sao lưu tự động trên máy chủ vẫn chạy/)).toBeInTheDocument();
  });

  it('collapses the sidebar to icons and remembers it', async () => {
    const user = userEvent.setup();
    const { container } = renderShell();
    await user.click(screen.getByRole('button', { name: 'Thu gọn thanh bên' }));
    expect(container.querySelector('.app')).toHaveClass('collapsed');
    expect(window.localStorage.getItem('eve.sidebar.collapsed')).toBe('1');
    expect(screen.getByRole('button', { name: 'Mở rộng thanh bên' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('groups the sidebar like ma_nguon-mau and remembers a folded group', async () => {
    const user = userEvent.setup();
    renderShell();
    const navEl = screen.getByRole('navigation', { name: 'Điều hướng chính' });
    expect(within(navEl).getAllByRole('link').map((l) => l.textContent)).toEqual([
      'Trò chuyện',
      'Dự án',
      'Tổng quan',
      'Second Brain',
      'Tự học',
      'Công việc',
      'Nhắc hẹn',
      'Kết nối MCP',
      'Kênh nhắn tin',
      'Quản lý bộ não',
      'Engine AI',
      'Sao lưu',
      'Công cụ',
      'Cài đặt',
      'Tài khoản',
    ].map((name) => expect.stringContaining(name)));
    const work = within(navEl).getByRole('button', { name: 'Việc' });
    expect(work).toHaveAttribute('aria-expanded', 'true');
    await user.click(work);
    expect(work).toHaveAttribute('aria-expanded', 'false');
    expect(window.localStorage.getItem('eve.nav.closed')).toBe('["work"]');
    expect(within(navEl).queryByRole('link', { name: 'Công việc' })).toBeNull();
    await user.click(work);
    expect(nav('Công việc')).toBeInTheDocument();
  });

  it('shows a planned screen with its subtitle', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(nav('Sao lưu'));
    expect(screen.getByRole('heading', { level: 1, name: 'Sao lưu' })).toBeInTheDocument();
    expect(screen.getByText(/Màn hình Sao lưu \(trạng thái/)).toBeInTheDocument();
  });

  it('brain picker lists the Brains, keeps upload off for now and closes on Escape', async () => {
    const user = userEvent.setup();
    renderShell();
    const button = screen.getByRole('button', { name: 'Bộ não đang dùng: Brain chính. Mở danh sách' });
    await user.click(button);
    const dialog = screen.getByRole('dialog', { name: 'Chọn bộ não' });
    expect(within(dialog).getByRole('button', { name: /Brain chính/ })).toHaveFocus();
    expect(within(dialog).getByText('1/10')).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Tạo bộ não' })).toBeEnabled();
    expect(within(dialog).getByRole('button', { name: 'Tải lên bộ não (.zip)' })).toBeDisabled();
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
    expect(within(dialog).getByRole('button', { name: /Brain chính/ })).toHaveAttribute('aria-current', 'true');
    expect(within(dialog).getByText('Tạm dừng')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: /Công ty/ }));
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

  it('switches language from the sidebar foot and signs out from Account', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.selectOptions(screen.getByRole('combobox', { name: 'Ngôn ngữ' }), 'en');
    expect(await screen.findByRole('heading', { level: 1, name: 'Overview' })).toBeInTheDocument();
    await user.click(within(screen.getByRole('navigation', { name: 'Main navigation' })).getByRole('link', { name: 'Account' }));
    expect(screen.getByText('trung')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(signOut).toHaveBeenCalledTimes(1);
  });

  it('opens Settings from the top bar and switches the colour mode there', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(within(screen.getByRole('banner')).getByRole('link', { name: 'Cài đặt' }));
    expect(screen.getByRole('heading', { level: 1, name: 'Cài đặt' })).toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: 'Sáng' }));
    expect(document.documentElement.dataset.theme).toBe('light');
    await user.click(screen.getByRole('radio', { name: 'Hệ thống' }));
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });

  it('lists inbox items and flags external data', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(await within(screen.getByRole('banner')).findByRole('link', { name: /^Thông báo/ }));
    expect(await screen.findByText('[Grafana] CPU cao')).toBeInTheDocument();
    expect(screen.getByText('Dữ liệu bên ngoài, chưa kiểm chứng')).toBeInTheDocument();
    expect(screen.getByText(/không hỗ trợ thông báo đẩy/)).toBeInTheDocument();
    api.queue('PATCH /api/inbox/7', jsonResponse(200, { ...ITEM, read: true }));
    await user.click(screen.getByRole('button', { name: 'Đã đọc' }));
    await waitFor(() => expect(callsTo('PATCH /api/inbox/7')).toHaveLength(1));
    expect(bodyOf(callsTo('PATCH /api/inbox/7')[0] as number)).toEqual({ read: true });
    const init = api.fn.mock.calls[callsTo('PATCH /api/inbox/7')[0] as number]?.[1];
    expect((init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
  });

  it('adds and moves Kanban cards', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(nav('Công việc'));
    const backlog = await screen.findByTestId('col-backlog');
    expect(await within(backlog).findByText('Cấu hình VLAN')).toBeInTheDocument();
    expect(within(backlog).getByText('Cao')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Việc mới…'), 'Mới');
    await user.click(screen.getByRole('button', { name: 'Thêm thẻ' }));
    await waitFor(() => expect(callsTo('POST /api/kanban/cards')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/kanban/cards')[0] as number)).toEqual({ title: 'Mới' });

    await user.click(within(backlog).getByRole('button', { name: 'Chuyển sang phải' }));
    await waitFor(() => expect(callsTo('POST /api/kanban/cards/k1/move')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/kanban/cards/k1/move')[0] as number)).toEqual({
      version: 1,
      column: 'todo',
      index: 0,
    });
  });

  it('reloads the board after a version conflict', async () => {
    const user = userEvent.setup();
    api.queue('POST /api/kanban/cards/k1/move', jsonResponse(409, { error: { code: 'conflict', message: 'x' } }));
    renderShell();
    await user.click(nav('Công việc'));
    const backlog = await screen.findByTestId('col-backlog');
    await within(backlog).findByText('Cấu hình VLAN');
    await user.click(within(backlog).getByRole('button', { name: 'Chuyển sang phải' }));
    expect(await screen.findByText(/vừa được sửa ở nơi khác/)).toBeInTheDocument();
    await waitFor(() => expect(callsTo('GET /api/kanban').length).toBeGreaterThan(1));
  });

  it('creates a cron reminder and a webhook whose secret is shown once', async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(nav('Nhắc hẹn'));
    expect(await screen.findByText('Kiểm tra backup')).toBeInTheDocument();
    expect(screen.getByText('Múi giờ: Asia/Ho_Chi_Minh')).toBeInTheDocument();

    const [jobName, webhookName] = screen.getAllByLabelText('Tên') as [HTMLElement, HTMLElement];
    await user.type(jobName, 'Họp tuần');
    await user.selectOptions(screen.getByLabelText('Kiểu lịch'), 'cron');
    await user.type(screen.getByLabelText('Nội dung'), 'Chuẩn bị báo cáo');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    await waitFor(() => expect(callsTo('POST /api/jobs')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/jobs')[0] as number)).toEqual({
      name: 'Họp tuần',
      schedule: { kind: 'cron', cron: '0 8 * * 1-5' },
      action: 'remind',
      payload: 'Chuẩn bị báo cáo',
    });

    await user.type(webhookName, 'Grafana');
    await user.click(screen.getByRole('button', { name: 'Tạo webhook' }));
    expect(await screen.findByText('s3cr3t-value')).toBeInTheDocument();
    expect(screen.getByText('/webhooks/in/w1')).toBeInTheDocument();
  });

  it('creates a reminder in the time zone chosen in Settings › Display (M9.2)', async () => {
    api.queue('GET /api/auth/display', jsonResponse(200, { ...DISPLAY_DEFAULTS, timezone: 'Europe/Berlin' }));
    const user = userEvent.setup();
    renderShell('/reminders');
    expect(await screen.findByText('Múi giờ: Europe/Berlin')).toBeInTheDocument();
    const [jobName] = screen.getAllByLabelText('Tên') as [HTMLElement];
    await user.type(jobName, 'Họp tuần');
    await user.selectOptions(screen.getByLabelText('Kiểu lịch'), 'cron');
    await user.type(screen.getByLabelText('Nội dung'), 'Chuẩn bị');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    await waitFor(() => expect(callsTo('POST /api/jobs')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/jobs')[0] as number)).toMatchObject({
      schedule: { kind: 'cron', cron: '0 8 * * 1-5', timezone: 'Europe/Berlin' },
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
    renderShell();
    await user.click(nav('Nhắc hẹn'));
    await screen.findByText('Kiểm tra backup');

    const [jobName] = screen.getAllByLabelText('Tên') as [HTMLElement];
    await user.type(jobName, 'Họp');
    await user.type(screen.getByLabelText('Thời điểm'), '2020-01-01T08:00');
    await user.type(screen.getByLabelText('Nội dung'), 'Chuẩn bị');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));

    expect(await screen.findByText('Có lỗi: Thời điểm nhắc phải ở tương lai.')).toBeInTheDocument();
    expect(screen.queryByText(/must be in the future/)).not.toBeInTheDocument();
  });

  it('hides the content until asked, and locks from the top bar', async () => {
    const user = userEvent.setup();
    const { container } = renderShell();
    await user.click(screen.getByRole('button', { name: 'Ẩn nội dung' }));
    const veil = screen.getByRole('dialog', { name: 'Nội dung đang được ẩn' });
    expect(container.querySelector('.app > .main')).toHaveAttribute('inert');
    await user.click(within(veil).getByRole('button', { name: 'Hiện nội dung' }));
    expect(screen.queryByRole('dialog', { name: 'Nội dung đang được ẩn' })).toBeNull();
    expect(container.querySelector('.app > .main')).not.toHaveAttribute('inert');
    await user.click(screen.getByRole('button', { name: 'Khoá' }));
    expect(lock).toHaveBeenCalledTimes(1);
  });
});
