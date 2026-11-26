// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import { parsePairs } from './api';
import { ServersPanel } from './ServersPanel';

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
    'GET /api/mcp/servers': () => jsonResponse(200, [SERVER]),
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

describe('ServersPanel', () => {
  it('lists servers without secret values', async () => {
    render(<ServersPanel />);
    expect(await screen.findByText('GitHub')).toBeInTheDocument();
    expect(screen.getByText(/headers: Authorization/)).toBeInTheDocument();
    expect(screen.getByText(/cần đăng nhập OAuth/)).toBeInTheDocument();
  });

  it('adds a stdio server and starts OAuth', async () => {
    const user = userEvent.setup();
    const open = vi.spyOn(window, 'open').mockReturnValue(null);
    render(<ServersPanel />);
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
