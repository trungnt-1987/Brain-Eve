// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import { parsePairs } from './api';
import { ToolsPanel } from './ToolsPanel';

const TOOLS = [
  {
    name: 'web_fetch',
    description: 'Read a page',
    source: 'builtin',
    default_level: 'readonly',
    level: 'readonly',
    enabled: true,
  },
];

const PLUGIN = {
  id: 'hello',
  status: 'off',
  enabled: false,
  name: 'Hello',
  version: '0.1.0',
  description: 'Say hi',
  author: null,
  license: 'MIT',
  sha256: 'abc',
  error: null,
  tools: [{ name: 'greet', description: 'hi', level: 'readonly' }],
};

const SERVER = {
  id: 'gh',
  name: 'GitHub',
  transport: 'http',
  enabled: true,
  default_level: 'full',
  trust_annotations: false,
  command: null,
  args: [],
  env_keys: [],
  url: 'https://mcp.example.com/mcp',
  header_keys: ['Authorization'],
  oauth: true,
  oauth_connected: false,
  tools: ['search'],
  connected: false,
  last_error: null,
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/mcp/tools': () => jsonResponse(200, TOOLS),
    'GET /api/plugins': () => jsonResponse(200, [PLUGIN]),
    'GET /api/mcp/servers': () => jsonResponse(200, [SERVER]),
    'PATCH /api/mcp/tools/web_fetch': () => jsonResponse(200, TOOLS),
    'POST /api/plugins/hello/enable': () => jsonResponse(200, { ...PLUGIN, status: 'on' }),
    'POST /api/mcp/servers': () => jsonResponse(201, SERVER),
    'POST /api/mcp/servers/gh/oauth/start': () =>
      jsonResponse(200, { authorization_url: 'https://auth.example.com/authorize?state=s' }),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  setCsrfToken(null);
});

function body(key: string, index = 0): unknown {
  return JSON.parse(String(calls(key)[index]?.[1]?.body));
}

function calls(key: string) {
  return api.fn.mock.calls.filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url)}` === key);
}

describe('ToolsPanel', () => {
  it('lists tools, plugins and servers without secret values', async () => {
    render(<ToolsPanel />);
    expect(await screen.findByText('web_fetch')).toBeInTheDocument();
    expect(screen.getByText('Hello')).toBeInTheDocument();
    expect(screen.getByText('đang tắt')).toBeInTheDocument();
    expect(screen.getByText(/headers: Authorization/)).toBeInTheDocument();
    expect(screen.getByText(/cần đăng nhập OAuth/)).toBeInTheDocument();
  });

  it('changes a level and switches a tool off', async () => {
    const user = userEvent.setup();
    render(<ToolsPanel />);
    await user.selectOptions(await screen.findByLabelText('Mức quyền của web_fetch'), 'full');
    await waitFor(() => expect(calls('PATCH /api/mcp/tools/web_fetch')).toHaveLength(1));
    expect(body('PATCH /api/mcp/tools/web_fetch')).toEqual({
      level: 'full',
    });
    await user.click(screen.getByLabelText('Bật web_fetch'));
    await waitFor(() => expect(calls('PATCH /api/mcp/tools/web_fetch')).toHaveLength(2));
  });

  it('warns before enabling a plugin', async () => {
    const user = userEvent.setup();
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<ToolsPanel />);
    const enable = await screen.findByRole('button', { name: 'Bật' });
    await user.click(enable);
    expect(calls('POST /api/plugins/hello/enable')).toHaveLength(0);
    await user.click(enable);
    await waitFor(() => expect(calls('POST /api/plugins/hello/enable')).toHaveLength(1));
    expect(confirm.mock.calls[0]?.[0]).toContain('chạy mã Python');
  });

  it('adds a stdio server and starts OAuth', async () => {
    const user = userEvent.setup();
    const open = vi.spyOn(window, 'open').mockReturnValue(null);
    render(<ToolsPanel />);
    const form = await screen.findByRole('form', { name: 'Thêm máy chủ MCP' });
    await user.type(within(form).getByLabelText(/^Mã/), 'fs');
    await user.type(within(form).getByLabelText('Lệnh'), 'npx');
    await user.type(within(form).getByLabelText(/Tham số/), '-y{Enter}@mcp/fs');
    await user.type(within(form).getByLabelText(/Biến môi trường/), 'TOKEN=abc');
    await user.click(within(form).getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(calls('POST /api/mcp/servers')).toHaveLength(1));
    expect(body('POST /api/mcp/servers')).toMatchObject({
      id: 'fs',
      name: 'fs',
      transport: 'stdio',
      default_level: 'full',
      config: { command: 'npx', args: ['-y', '@mcp/fs'], env: { TOKEN: 'abc' } },
    });
    await user.click(screen.getByRole('button', { name: 'Đăng nhập OAuth' }));
    await waitFor(() => expect(open).toHaveBeenCalled());
    expect(open.mock.calls[0]?.[0]).toBe('https://auth.example.com/authorize?state=s');
  });

  it('parses key/value lines', () => {
    expect(parsePairs('A=1\n\nbad\nB = x=y')).toEqual({ A: '1', B: 'x=y' });
    expect(parsePairs('Authorization: Bearer t', ':')).toEqual({ Authorization: 'Bearer t' });
  });
});
