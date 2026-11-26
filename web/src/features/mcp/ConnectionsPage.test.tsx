// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { CatalogEntry, ServerInfo } from './api';
import { ConnectionsPage, needsServerTotp } from './ConnectionsPage';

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
    'GET /api/mcp/catalog': () => jsonResponse(200, [LEARN, GITHUB]),
    'GET /api/mcp/servers/n8n/config': () =>
      jsonResponse(200, { url: SERVER.url, headers: { Authorization: '' }, oauth: false }),
    'POST /api/mcp/servers/from-catalog': () => jsonResponse(201, SERVER),
    'POST /api/mcp/servers': () => jsonResponse(201, SERVER),
    'PUT /api/mcp/servers/n8n': () => jsonResponse(200, SERVER),
    'DELETE /api/mcp/servers/n8n': () => jsonResponse(204, null),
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

function renderPage() {
  return render(
    <MemoryRouter>
      <ConnectionsPage />
    </MemoryRouter>,
  );
}

const TOTP_FORM = { name: 'Xác nhận bằng mã TOTP' };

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
  it('shows connections with secret keys but no values, and the catalog', async () => {
    renderPage();
    const card = (await screen.findByText('n8n nội bộ')).closest('li') as HTMLElement;
    expect(within(card).getByText('sẵn sàng')).toBeInTheDocument();
    expect(within(card).getByText('Token đã đặt')).toHaveAttribute('title', 'Authorization');
    expect(within(card).getByText('192.168.116.20:5678')).toHaveAttribute('title', SERVER.url);
    expect(within(card).getByRole('link', { name: '1 công cụ' })).toHaveAttribute('href', '/tools?q=mcp%3An8n');
    expect(screen.getByText('Microsoft Learn')).toBeInTheDocument();
    expect(screen.getByText(/Windows Server, Active Directory/)).toBeInTheDocument();
    expect(screen.getByText('cần mã TOTP')).toBeInTheDocument();
  });

  it('adds a read-only catalog server without a code', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText('Microsoft Learn');
    await user.click(screen.getAllByRole('button', { name: 'Thêm' })[0] as HTMLElement);
    const form = screen.getByRole('form', { name: 'Thêm Microsoft Learn' });
    await user.click(within(form).getByRole('button', { name: 'Thêm' }));
    await waitFor(() => expect(calls('POST /api/mcp/servers/from-catalog')).toHaveLength(1));
    expect(body('POST /api/mcp/servers/from-catalog')).toEqual({ catalog_id: 'mslearn', id: 'mslearn', values: {} });
    expect(screen.queryByRole('form', TOTP_FORM)).toBeNull();
  });

  it('adds GitHub with a token and a TOTP code', async () => {
    const user = userEvent.setup();
    renderPage();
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
    await user.type(within(totp).getByLabelText(/Mã TOTP/), '123456');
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
    expect(within(form).getByText(/chạy lệnh ngay trên máy chủ Eve One/)).toBeInTheDocument();
    await user.type(within(form).getByLabelText('Lệnh'), '/usr/bin/mcp-local');
    await user.click(within(form).getByRole('button', { name: 'Lưu' }));
    const totp = screen.getByRole('form', TOTP_FORM);
    await user.type(within(totp).getByLabelText(/Mã TOTP/), '654321');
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
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Sửa n8n nội bộ' }));
    const form = screen.getByRole('form', { name: 'Sửa kết nối n8n nội bộ' });
    expect(within(form).getByLabelText(/Mã kết nối/)).toBeDisabled();
    await waitFor(() => expect(within(form).getByLabelText(/^Header/)).toHaveValue('Authorization: '));
    const name = within(form).getByLabelText('Tên hiển thị');
    await user.clear(name);
    await user.type(name, 'n8n');
    api.queue('PUT /api/mcp/servers/n8n', jsonResponse(400, { error: { code: 'totp_required', message: 'x' } }));
    await user.click(within(form).getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByRole('form', TOTP_FORM)).toBeInTheDocument();
    expect(body('PUT /api/mcp/servers/n8n')).toMatchObject({
      name: 'n8n',
      config: { url: SERVER.url, headers: { Authorization: '' } },
    });
  });

  it('deletes after an inline confirmation', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Xoá n8n nội bộ' }));
    expect(calls('DELETE /api/mcp/servers/n8n')).toHaveLength(0);
    const ask = screen.getByRole('group', { name: 'Xác nhận xoá n8n nội bộ' });
    expect(within(ask).getByText(/xoá luôn token đã lưu/)).toBeInTheDocument();
    await user.click(within(ask).getByRole('button', { name: 'Xoá' }));
    await waitFor(() => expect(calls('DELETE /api/mcp/servers/n8n')).toHaveLength(1));
  });
});
