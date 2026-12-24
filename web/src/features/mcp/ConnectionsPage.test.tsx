// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, asTurningPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import type { CatalogEntry, ServerInfo } from './api';
import { problemText, ConnectionsPage, needsServerTotp } from './ConnectionsPage';

const SERVER: ServerInfo = {
  id: 'n8n',
  name: 'n8n nội bộ',
  transport: 'http',
  enabled: true,
  default_level: 'safe',
  trust_annotations: false,
  command: null,
  args: [],
  env_keys: [],
  url: 'http://192.168.116.20:5678/mcp',
  header_keys: ['Authorization'],
  oauth: false,
  oauth_connected: false,
  tools: ['m__n8n__run'],
  connected: true,
  last_error: null,
};

const LEARN: CatalogEntry = {
  id: 'mslearn',
  name: 'Microsoft Learn',
  url: 'https://learn.microsoft.com/api/mcp',
  auth: 'none',
  default_level: 'readonly',
  trust_annotations: false,
  docs: 'https://learn.microsoft.com/training/support/mcp',
  setup_url: null,
  category: 'docs',
  fields: [],
  needs_totp: false,
};

const GITHUB: CatalogEntry = {
  ...LEARN,
  id: 'github',
  name: 'GitHub',
  url: 'https://api.githubcopilot.com/mcp/',
  auth: 'token',
  default_level: 'full',
  trust_annotations: true,
  setup_url: 'https://github.com/settings/personal-access-tokens/new',
  category: 'dev',
  fields: [{ key: 'token', header: 'Authorization' }],
  needs_totp: true,
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/mcp/servers': () => jsonResponse(200, [SERVER]),
    'GET /api/github': () => jsonResponse(200, { connected: false, state: 'none', login: null, kind: null, backup_uses_it: false }),
    'GET /api/meta': () => jsonResponse(404, { error: { code: 'not_found', message: 'x' } }),
    'GET /api/meta/threads': () => jsonResponse(404, { error: { code: 'not_found', message: 'x' } }),
    'GET /api/meta/threads/signin': () =>
      jsonResponse(404, { error: { code: 'not_found', message: 'x' } }),
    'GET /api/meta/signin': () => jsonResponse(404, { error: { code: 'not_found', message: 'x' } }),
    'GET /api/google': () => jsonResponse(404, { error: { code: 'not_found', message: 'x' } }),
    'GET /api/google/signin': () => jsonResponse(404, { error: { code: 'not_found', message: 'x' } }),
    'GET /api/mcp/catalog': () => jsonResponse(200, [LEARN, GITHUB]),
    'GET /api/mcp/servers/n8n/config': () =>
      jsonResponse(200, { url: SERVER.url, headers: { Authorization: '' }, oauth: false }),
    'POST /api/mcp/servers/from-catalog': () => jsonResponse(201, SERVER),
    'POST /api/mcp/servers': () => jsonResponse(201, SERVER),
    'PUT /api/mcp/servers/n8n': () => jsonResponse(200, SERVER),
    'DELETE /api/mcp/servers/n8n': () => jsonResponse(204, null),
    'POST /api/mcp/servers/n8n/disconnect': () => jsonResponse(200, { ...SERVER, enabled: false }),
    'POST /api/mcp/servers/n8n/connect': () => jsonResponse(200, SERVER),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

function calls(key: string) {
  return api.fn.mock.calls.filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}` === key);
}

function body(key: string, index = 0): unknown {
  return JSON.parse(String(calls(key)[index]?.[1]?.body));
}

function renderPage(view: 'mine' | 'library' = 'mine') {
  return render(
    <MemoryRouter>
      <ConnectionsPage view={view} />
    </MemoryRouter>,
  );
}

/** "Đang kết nối" shows one connection at a time (v0.1.19): open the tab of the n8n server. */
async function renderServerTab(user: ReturnType<typeof userEvent.setup>) {
  renderPage();
  await user.click(await screen.findByRole('tab', { name: /n8n nội bộ/ }));
}

const TOTP_FORM = { name: 'Xác nhận' };

describe('needsServerTotp', () => {
  const http = { transport: 'http' as const, default_level: 'safe' as const, trust_annotations: false };
  it('asks for stdio and for widening only', () => {
    expect(needsServerTotp(null, http)).toBe(false);
    expect(needsServerTotp(null, { ...http, transport: 'stdio' })).toBe(true);
    expect(needsServerTotp(http, { ...http, transport: 'stdio' })).toBe(true);
    expect(needsServerTotp(null, { ...http, default_level: 'full' })).toBe(true);
    expect(needsServerTotp({ ...http, default_level: 'full' }, { ...http, default_level: 'full' })).toBe(false);
    expect(needsServerTotp(http, { ...http, trust_annotations: true })).toBe(true);
    expect(needsServerTotp({ ...http, trust_annotations: true }, http)).toBe(false);
    const full = { ...http, default_level: 'full' as const };
    expect(needsServerTotp({ ...full, enabled: false }, { ...full, enabled: true })).toBe(true);
    expect(needsServerTotp(full, { ...full, enabled: false })).toBe(false);
    expect(needsServerTotp(null, { ...full, enabled: false })).toBe(false);
  });
});

describe('ConnectionsPage', () => {
  it('says in words why a server cannot be reached, never the raw error (QA4-006)', async () => {
    api.queue('GET /api/mcp/servers', jsonResponse(200, [{ ...SERVER, connected: false, tools: [], last_error: 'unreachable' }]));
    const user = userEvent.setup();
    await renderServerTab(user);
    expect(await screen.findByText(/Không tới được địa chỉ của máy chủ/)).toBeInTheDocument();
    // An older server still sends the text of its exception: the page shows the general sentence.
    expect(problemText('unhandled errors in a TaskGroup (1 sub-exception)', i18n.t)).toBe(
      'Không kết nối được với máy chủ. Kiểm tra cấu hình rồi bấm Kết nối lại.',
    );
    expect(problemText('timeout', i18n.t)).toMatch(/không trả lời trong thời gian chờ/);
    await i18n.changeLanguage('en');
    expect(problemText('command_not_found', i18n.t)).toMatch(/was not found on the machine Eve runs on/);
  });

  it('shows connections with secret keys but no values; the library is its own tab (M12 03/12)', async () => {
    const { unmount } = renderPage();
    const card = (await screen.findByText('n8n nội bộ')).closest('.conn-card') as HTMLElement;
    expect(within(card).getByText('Sẵn sàng')).toBeInTheDocument();
    expect(within(card).getByText('Token đã đặt')).toHaveAttribute('title', 'Authorization');
    expect(within(card).getByText('n8n')).toHaveClass('conn-id');
    // The address and the tool count stay off the card (VM test feedback, 26/11).
    expect(within(card).queryByText(/192\.168\.116\.20/)).toBeNull();
    expect(within(card).queryByText(/^\d+ công cụ$/)).toBeNull();
    expect(screen.getByRole('region', { name: 'Đang kết nối' })).toBeInTheDocument();
    expect(screen.queryByText('Microsoft Learn')).toBeNull();
    unmount();
    renderPage('library');
    expect(await screen.findByText('Microsoft Learn')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Thư viện MCP' })).toBeInTheDocument();
    expect(screen.queryByText('n8n nội bộ')).toBeNull();
    expect(screen.getByText(/Windows Server, Active Directory/)).toBeInTheDocument();
    expect(screen.getByText('cần mật khẩu hoặc PIN')).toBeInTheDocument();
  });

  it('filters the library by kind from the chooser next to the add button (v0.1.14)', async () => {
    const user = userEvent.setup();
    renderPage('library');
    await screen.findByText('Microsoft Learn');
    const filter = screen.getByRole('combobox', { name: /Loại/ });
    const names = Array.from(filter.querySelectorAll('option')).map((o) => o.textContent);
    expect(names).toContain('Mạng xã hội');
    expect(names).toContain('Văn phòng');
    await user.selectOptions(filter, 'dev');
    expect(screen.getByText('GitHub')).toBeInTheDocument();
    expect(screen.queryByText('Microsoft Learn')).toBeNull();
    await user.selectOptions(filter, '');
    expect(screen.getByText('Microsoft Learn')).toBeInTheDocument();
  });

  it('adds a read-only catalog server without a code', async () => {
    const user = userEvent.setup();
    renderPage('library');
    await screen.findByText('Microsoft Learn');
    await user.click(screen.getAllByRole('button', { name: 'Thêm' })[0] as HTMLElement);
    const form = screen.getByRole('form', { name: /Thêm Microsoft Learn$/ });
    await user.click(within(form).getByRole('button', { name: 'Thêm' }));
    await waitFor(() => expect(calls('POST /api/mcp/servers/from-catalog')).toHaveLength(1));
    expect(body('POST /api/mcp/servers/from-catalog')).toEqual({ catalog_id: 'mslearn', id: 'mslearn', values: {} });
    expect(screen.queryByRole('form', TOTP_FORM)).toBeNull();
  });

  it('adds GitHub with a token and a TOTP code', async () => {
    const user = userEvent.setup();
    renderPage('library');
    await screen.findByText('GitHub');
    await user.click(screen.getAllByRole('button', { name: 'Thêm' })[1] as HTMLElement);
    const form = screen.getByRole('form', { name: 'Thêm GitHub' });
    expect(within(form).getByText(/Fine-grained token/)).toBeInTheDocument();
    const add = within(form).getByRole('button', { name: 'Thêm' });
    expect(add).toBeDisabled();
    await user.type(within(form).getByLabelText('Personal access token'), 'ghp_x');
    await user.click(add);
    const totp = screen.getByRole('form', TOTP_FORM);
    expect(calls('POST /api/mcp/servers/from-catalog')).toHaveLength(0);
    await user.type(within(totp).getByLabelText(/Mật khẩu hoặc mã PIN/), '123456');
    await user.click(within(totp).getByRole('button', { name: 'Thêm' }));
    await waitFor(() => expect(calls('POST /api/mcp/servers/from-catalog')).toHaveLength(1));
    expect(body('POST /api/mcp/servers/from-catalog')).toEqual({
      catalog_id: 'github',
      id: 'github',
      values: { token: 'ghp_x' },
      code: '123456',
    });
  });

  it('asks for a code before adding a stdio server', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: /Tự thêm máy chủ/ }));
    const form = screen.getByRole('form', { name: 'Tự thêm máy chủ' });
    await user.type(within(form).getByLabelText(/Mã kết nối/), 'local');
    await user.selectOptions(within(form).getByLabelText('Kiểu kết nối'), 'stdio');
    expect(within(form).getByText(/chạy lệnh ngay trên máy chủ Eve/)).toBeInTheDocument();
    await user.type(within(form).getByLabelText('Lệnh'), '/usr/bin/mcp-local');
    await user.click(within(form).getByRole('button', { name: 'Lưu' }));
    const totp = screen.getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mật khẩu hoặc mã PIN/), '654321');
    await user.click(within(totp).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(calls('POST /api/mcp/servers')).toHaveLength(1));
    expect(body('POST /api/mcp/servers')).toMatchObject({
      id: 'local',
      transport: 'stdio',
      code: '654321',
      config: { command: '/usr/bin/mcp-local', args: [], env: {} },
    });
  });

  it('edits a server keeping blank secrets, and opens the prompt when the server asks', async () => {
    const user = userEvent.setup();
    await renderServerTab(user);
    await user.click(await screen.findByRole('button', { name: 'Sửa n8n nội bộ' }));
    const form = screen.getByRole('form', { name: 'Sửa kết nối n8n nội bộ' });
    expect(within(form).getByLabelText(/Mã kết nối/)).toBeDisabled();
    await waitFor(() => expect(within(form).getByLabelText(/^Header/)).toHaveValue('Authorization: '));
    const name = within(form).getByLabelText('Tên hiển thị');
    await user.clear(name);
    await user.type(name, 'n8n');
    api.queue('PUT /api/mcp/servers/n8n', jsonResponse(400, { error: { code: 'secret_required', message: 'x' } }));
    await user.click(within(form).getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByRole('form', TOTP_FORM)).toBeInTheDocument();
    expect(body('PUT /api/mcp/servers/n8n')).toMatchObject({
      name: 'n8n',
      config: { url: SERVER.url, headers: { Authorization: '' } },
    });
  });

  it('deletes after an inline confirmation', async () => {
    const user = userEvent.setup();
    await renderServerTab(user);
    await user.click(await screen.findByRole('button', { name: 'Xoá n8n nội bộ' }));
    expect(calls('DELETE /api/mcp/servers/n8n')).toHaveLength(0);
    const ask = screen.getByRole('group', { name: 'Xác nhận xoá n8n nội bộ' });
    expect(within(ask).getByText(/xoá luôn token đã lưu/)).toBeInTheDocument();
    await user.click(within(ask).getByRole('button', { name: 'Xoá' }));
    await waitFor(() => expect(calls('DELETE /api/mcp/servers/n8n')).toHaveLength(1));
  });

  it('disconnects after an inline confirmation, then connects again', async () => {
    const user = userEvent.setup();
    api.queue('GET /api/mcp/servers', jsonResponse(200, [SERVER]));
    api.queue('GET /api/mcp/servers', jsonResponse(200, [{ ...SERVER, enabled: false }]));
    await renderServerTab(user);
    const card = await screen.findByRole('article', { name: 'n8n nội bộ' });
    await user.click(within(card).getByRole('button', { name: 'Ngắt kết nối' }));
    expect(calls('POST /api/mcp/servers/n8n/disconnect')).toHaveLength(0);
    const ask = within(card).getByRole('group', { name: 'Xác nhận ngắt kết nối n8n nội bộ' });
    expect(within(ask).getByText(/token và cấu hình vẫn giữ/)).toBeInTheDocument();
    await user.click(within(ask).getByRole('button', { name: 'Ngắt kết nối' }));
    await waitFor(() => expect(calls('POST /api/mcp/servers/n8n/disconnect')).toHaveLength(1));
    // A "safe" http server comes back on without a code.
    await user.click(await within(card).findByRole('button', { name: 'Kết nối lại' }));
    await waitFor(() => expect(calls('POST /api/mcp/servers/n8n/connect')).toHaveLength(1));
    expect(body('POST /api/mcp/servers/n8n/connect')).toEqual({});
  });

  it('asks for a code before connecting a full server again', async () => {
    const user = userEvent.setup();
    api.queue('GET /api/mcp/servers', jsonResponse(200, [{ ...SERVER, enabled: false, default_level: 'full' }]));
    await renderServerTab(user);
    const card = await screen.findByRole('article', { name: 'n8n nội bộ' });
    await user.click(within(card).getByRole('button', { name: 'Kết nối lại' }));
    expect(calls('POST /api/mcp/servers/n8n/connect')).toHaveLength(0);
    const totp = within(card).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mật khẩu hoặc mã PIN/), '135790');
    await user.click(within(totp).getByRole('button', { name: 'Kết nối lại' }));
    await waitFor(() => expect(calls('POST /api/mcp/servers/n8n/connect')).toHaveLength(1));
    expect(body('POST /api/mcp/servers/n8n/connect')).toEqual({ code: '135790' });
  });

  it('signs in again with a new token, keeping blank fields', async () => {
    const user = userEvent.setup();
    await renderServerTab(user);
    const card = await screen.findByRole('article', { name: 'n8n nội bộ' });
    await user.click(within(card).getByRole('button', { name: 'Đăng nhập lại' }));
    const form = within(card).getByRole('form', { name: 'Đăng nhập lại n8n nội bộ' });
    const input = await within(form).findByLabelText('Authorization');
    expect(input).toHaveAttribute('type', 'password');
    await user.click(within(form).getByRole('button', { name: 'Lưu' }));
    expect(within(form).getByRole('alert')).toHaveTextContent(/ít nhất một giá trị mới/);
    await user.type(input, 'Bearer new-token');
    await user.click(within(form).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(calls('PUT /api/mcp/servers/n8n')).toHaveLength(1));
    expect(body('PUT /api/mcp/servers/n8n')).toMatchObject({
      id: 'n8n',
      enabled: true,
      default_level: 'safe',
      config: { url: SERVER.url, headers: { Authorization: 'Bearer new-token' } },
    });
  });

  it('signs an OAuth server in again through a new sign-in', async () => {
    const user = userEvent.setup();
    const open = vi.fn();
    vi.stubGlobal('open', open);
    api.queue(
      'GET /api/mcp/servers',
      jsonResponse(200, [{ ...SERVER, header_keys: [], oauth: true, oauth_connected: true }]),
    );
    api.queue(
      'POST /api/mcp/servers/n8n/oauth/start',
      jsonResponse(200, { authorization_url: 'https://auth.example/authorize' }),
    );
    await renderServerTab(user);
    const card = await screen.findByRole('article', { name: 'n8n nội bộ' });
    expect(within(card).queryByRole('button', { name: 'Đăng nhập' })).toBeNull();
    await user.click(within(card).getByRole('button', { name: 'Đăng nhập lại' }));
    await waitFor(() => expect(open).toHaveBeenCalledWith('https://auth.example/authorize', '_blank', 'noopener,noreferrer'));
  });

  it('asks for a code before giving a stdio server a new secret', async () => {
    const user = userEvent.setup();
    const stdio = { ...SERVER, transport: 'stdio' as const, url: null, command: 'npx', args: ['x'], header_keys: [], env_keys: ['API_KEY'] };
    api.queue('GET /api/mcp/servers', jsonResponse(200, [stdio]));
    api.queue('GET /api/mcp/servers/n8n/config', jsonResponse(200, { command: 'npx', args: ['x'], env: { API_KEY: '' } }));
    await renderServerTab(user);
    const card = await screen.findByRole('article', { name: 'n8n nội bộ' });
    await user.click(within(card).getByRole('button', { name: 'Đăng nhập lại' }));
    const form = within(card).getByRole('form', { name: 'Đăng nhập lại n8n nội bộ' });
    await user.type(await within(form).findByLabelText('API_KEY'), 'k-new');
    await user.click(within(form).getByRole('button', { name: 'Lưu' }));
    expect(calls('PUT /api/mcp/servers/n8n')).toHaveLength(0);
    const totp = within(card).getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mật khẩu hoặc mã PIN/), '112233');
    await user.click(within(totp).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(calls('PUT /api/mcp/servers/n8n')).toHaveLength(1));
    expect(body('PUT /api/mcp/servers/n8n')).toMatchObject({ code: '112233', config: { env: { API_KEY: 'k-new' } } });
  });

  it('shows one tab per connection and only the card of the chosen tab (v0.1.19)', async () => {
    const user = userEvent.setup();
    renderPage();
    const bar = await screen.findByRole('tablist', { name: 'Các kết nối đang dùng' });
    const tabs = within(bar).getAllByRole('tab');
    expect(tabs.map((tab) => tab.textContent)).toEqual(['GitHub', 'n8n nội bộ']);
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true');
    expect(screen.queryByRole('article', { name: 'n8n nội bộ' })).toBeNull();
    // Each tab starts with its logo.
    expect(tabs[0]?.querySelector('svg.conn-logo')).not.toBeNull();
    await user.click(tabs[1] as HTMLElement);
    expect(tabs[1]).toHaveAttribute('aria-selected', 'true');
    expect(await screen.findByRole('article', { name: 'n8n nội bộ' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'GitHub' })).toBeNull();
    await user.keyboard('{ArrowLeft}');
    expect(tabs[0]).toHaveAttribute('aria-selected', 'true');
  });

  it('puts a logo before every library name and the category on the right (v0.1.19)', async () => {
    renderPage('library');
    const card = (await screen.findByText('Microsoft Learn')).closest('.conn-card') as HTMLElement;
    const top = card.querySelector('.conn-top') as HTMLElement;
    expect(top.firstElementChild).toHaveClass('conn-logo');
    expect(top.lastElementChild).toHaveClass('conn-tag');
    expect(top.lastElementChild).toHaveTextContent('Tài liệu');
  });
});

describe('ConnectionsPage on a phone (v0.1.29)', () => {
  beforeEach(() => asPhone());

  function show(view: 'mine' | 'library' = 'mine') {
    render(
      <MemoryRouter>
        <PhoneScreen title="Kết nối MCP">
          <ConnectionsPage view={view} />
        </PhoneScreen>
      </MemoryRouter>,
    );
    return userEvent.setup();
  }

  it('a connection is a row; its actions open in a sheet, removing it last', async () => {
    const user = show();
    await user.click(await screen.findByRole('button', { name: /^n8n nội bộ/ }));
    const sheet = within(screen.getByRole('dialog', { name: 'n8n nội bộ' }));
    expect(sheet.getAllByRole('button').at(-1)).toHaveTextContent('Xoá');
    await user.click(sheet.getByRole('button', { name: 'Ngắt kết nối' }));
    // It asks in the same sheet before anything happens.
    expect(calls('POST /api/mcp/servers/n8n/disconnect')).toHaveLength(0);
    await user.click(sheet.getByRole('button', { name: 'Ngắt kết nối' }));
    await waitFor(() => expect(calls('POST /api/mcp/servers/n8n/disconnect')).toHaveLength(1));
  });

  it('asks before a new secret is lost while the PIN is asked for', async () => {
    const stdio = { ...SERVER, transport: 'stdio' as const, url: null, command: 'npx', args: ['x'], header_keys: [], env_keys: ['API_KEY'] };
    api.queue('GET /api/mcp/servers', jsonResponse(200, [stdio]));
    api.queue('GET /api/mcp/servers/n8n/config', jsonResponse(200, { command: 'npx', args: ['x'], env: { API_KEY: '' } }));
    const user = show();
    await user.click(await screen.findByRole('button', { name: /^n8n nội bộ/ }));
    await user.click(within(screen.getByRole('dialog', { name: 'n8n nội bộ' })).getByRole('button', { name: 'Đăng nhập lại' }));
    await user.type(await screen.findByLabelText('API_KEY'), 'k-moi');
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(screen.getByLabelText(/Mật khẩu hoặc mã PIN/)).toBeInTheDocument();
    const ask = answerConfirm(true);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(ask).toHaveBeenCalledOnce();
    expect(calls('PUT /api/mcp/servers/n8n')).toHaveLength(0);
  });

  it('finds an entry of the library from the search icon and adds it from its sheet', async () => {
    const user = show('library');
    await screen.findByRole('button', { name: /Thêm Microsoft Learn$/ });
    await user.click(screen.getByRole('button', { name: 'Tìm máy chủ MCP' }));
    await user.type(screen.getByRole('searchbox', { name: 'Tìm máy chủ MCP' }), 'learn');
    await user.click(screen.getByRole('button', { name: /Thêm Microsoft Learn$/ }));
    const sheet = within(screen.getByRole('dialog', { name: 'Microsoft Learn' }));
    await user.click(sheet.getByRole('button', { name: 'Thêm' }));
    await waitFor(() => expect(calls('POST /api/mcp/servers/from-catalog')).toHaveLength(1));
    await user.clear(screen.getByRole('searchbox', { name: 'Tìm máy chủ MCP' }));
    await user.type(screen.getByRole('searchbox', { name: 'Tìm máy chủ MCP' }), 'không có');
    expect(screen.getByText('Không có kết nối nào khớp.')).toBeInTheDocument();
  });

  it('turned on its side and back: the same connection, its form and the text in it', async () => {
    const turn = asTurningPhone();
    const user = show();
    await user.click(await screen.findByRole('button', { name: /^n8n nội bộ/ }));
    await user.click(within(screen.getByRole('dialog', { name: 'n8n nội bộ' })).getByRole('button', { name: 'Đăng nhập lại' }));
    await user.type(await screen.findByLabelText('Authorization'), 'k-moi');
    turn(false);
    // The wide layout shows the tab of that connection, not the first one.
    expect(await screen.findByRole('tab', { name: /n8n nội bộ/ })).toHaveAttribute('aria-selected', 'true');
    expect(await screen.findByLabelText('Authorization')).toHaveValue('k-moi');
    turn(true);
    const sheet = within(await screen.findByRole('dialog', { name: 'n8n nội bộ' }));
    expect(await sheet.findByLabelText('Authorization')).toHaveValue('k-moi');
    // Another tab chosen on its side: that sheet does not come back.
    turn(false);
    await user.click(await screen.findByRole('tab', { name: /GitHub/ }));
    turn(true);
    const row = await screen.findByRole('button', { name: /^n8n nội bộ/ });
    expect(screen.queryByRole('dialog')).toBeNull();
    // Opened again, it still holds the text; closed, it starts anew.
    await user.click(row);
    expect(await screen.findByLabelText('Authorization')).toHaveValue('k-moi');
    answerConfirm(true);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await user.click(screen.getByRole('button', { name: /^n8n nội bộ/ }));
    expect(within(screen.getByRole('dialog', { name: 'n8n nội bộ' })).getByRole('button', { name: 'Đăng nhập lại' })).toBeInTheDocument();
    expect(screen.queryByLabelText('Authorization')).toBeNull();
  });
});
