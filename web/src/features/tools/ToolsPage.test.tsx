// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone } from '../../test-phone';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { ToolInfo } from '../mcp/api';
import { toolWords } from './labels';
import { needsTotp, ToolsPage } from './ToolsPage';

const TOOLS: ToolInfo[] = [
  { name: 'web_fetch', description: 'Read a page', source: 'builtin', default_level: 'readonly', level: 'readonly', enabled: true },
  { name: 'gh__create_issue', description: 'Open an issue', source: 'mcp:gh', default_level: 'full', level: 'full', enabled: false },
  { name: 'hello__greet', description: 'Say hi', source: 'plugin:hello', default_level: 'safe', level: 'safe', enabled: true },
];

const PLUGIN = {
  id: 'hello',
  status: 'off',
  enabled: false,
  name: 'Hello',
  version: '0.1.0',
  description: 'Say hi',
  author: 'Trung',
  license: 'MIT',
  sha256: 'abcdef0123456789',
  error: null,
  tools: [{ name: 'greet', description: 'hi', level: 'readonly' }],
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/mcp/tools': () => jsonResponse(200, TOOLS),
    'PATCH /api/mcp/tools/web_fetch': () => jsonResponse(200, TOOLS),
    'PATCH /api/mcp/tools/gh__create_issue': () => jsonResponse(200, TOOLS),
    'GET /api/plugins': () => jsonResponse(200, [PLUGIN]),
    'POST /api/plugins/rescan': () => jsonResponse(200, [PLUGIN]),
    'POST /api/plugins/hello/enable': () => jsonResponse(200, { ...PLUGIN, status: 'on', enabled: true }),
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

function renderPage(path = '/tools') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ToolsPage />
    </MemoryRouter>,
  );
}

describe('needsTotp', () => {
  const safe = TOOLS[2] as ToolInfo;
  const fullOff = TOOLS[1] as ToolInfo;
  it('asks only when the tool ends up on at full and was not', () => {
    expect(needsTotp(safe, { level: 'full' })).toBe(true);
    expect(needsTotp(safe, { level: 'readonly' })).toBe(false);
    expect(needsTotp(safe, { enabled: false })).toBe(false);
    expect(needsTotp(fullOff, { enabled: true })).toBe(true);
    expect(needsTotp(fullOff, { level: 'safe' })).toBe(false);
    expect(needsTotp({ ...fullOff, enabled: true, level: 'safe' }, { level: null })).toBe(true);
    expect(needsTotp({ ...fullOff, enabled: true }, { level: 'full' })).toBe(false);
  });
});

describe('ToolsPage', () => {
  it('lists tools with their source and a summary, and filters them', async () => {
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText('web_fetch')).toBeInTheDocument();
    expect(screen.getByText('3 công cụ · 2 đang bật · 0 ở mức Toàn quyền')).toBeInTheDocument();
    expect(screen.getByText('MCP · gh')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Nguồn'), 'plugin');
    expect(screen.queryByText('web_fetch')).toBeNull();
    expect(screen.getByText('hello__greet')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Nguồn'), 'all');
    await user.type(screen.getByRole('searchbox'), 'issue');
    expect(screen.getByText('gh__create_issue')).toBeInTheDocument();
    expect(screen.queryByText('hello__greet')).toBeNull();
  });

  it("shows Eve's own tools in the UI language and finds them by those words (QA2-10)", async () => {
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText('Đọc trang web')).toBeInTheDocument();
    expect(screen.getByText(/^Lấy chữ của một trang web công khai/)).toBeInTheDocument();
    expect(screen.queryByText('Read a page')).toBeNull();
    // MCP and plugin tools keep the server's words.
    expect(screen.getByText('Open an issue')).toBeInTheDocument();
    await user.type(screen.getByRole('searchbox'), 'doc trang');
    expect(screen.getByText('web_fetch')).toBeInTheDocument();
    expect(screen.queryByText('gh__create_issue')).toBeNull();
    const tool = TOOLS[0] as ToolInfo;
    expect(toolWords(tool, 'en').name).toBe('Read a web page');
    expect(toolWords({ ...tool, source: 'mcp:x' }, 'vi')).toEqual({ name: 'web_fetch', line: 'Read a page', known: false });
    expect(toolWords({ ...tool, name: 'constructor' }, 'vi').known).toBe(false);
  });

  it('lowers a level and switches a tool off without a code', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByLabelText('Bật Đọc trang web'));
    await waitFor(() => expect(calls('PATCH /api/mcp/tools/web_fetch')).toHaveLength(1));
    expect(body('PATCH /api/mcp/tools/web_fetch')).toEqual({ enabled: false });
    expect(screen.queryByRole('form', { name: 'Xác nhận' })).toBeNull();
  });

  it('asks for the password or PIN before raising a tool to full (M12)', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.selectOptions(await screen.findByLabelText('Mức quyền của Đọc trang web'), 'full');
    expect(calls('PATCH /api/mcp/tools/web_fetch')).toHaveLength(0);
    const form = screen.getByRole('form', { name: 'Xác nhận' });
    expect(within(form).getByText(/Cho phép "Đọc trang web" chạy ở mức Toàn quyền/)).toBeInTheDocument();
    const confirm = within(form).getByRole('button', { name: 'Xác nhận' });
    expect(confirm).toBeDisabled();
    api.queue(
      'PATCH /api/mcp/tools/web_fetch',
      jsonResponse(400, { error: { code: 'wrong_secret', message: 'the code is not valid' } }),
    );
    await user.type(within(form).getByLabelText(/Mật khẩu hoặc mã PIN/), 'mat-khau-cua-bạn');
    await user.click(confirm);
    expect(await within(form).findByRole('alert')).toHaveTextContent('Mật khẩu hoặc PIN không đúng');
    await user.click(within(form).getByRole('button', { name: 'Xác nhận' }));
    await waitFor(() => expect(calls('PATCH /api/mcp/tools/web_fetch')).toHaveLength(2));
    expect(body('PATCH /api/mcp/tools/web_fetch', 1)).toEqual({ level: 'full', code: 'mat-khau-cua-bạn' });
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Xác nhận' })).toBeNull());
  });

  it('opens the prompt when the server says a code is needed', async () => {
    const user = userEvent.setup();
    renderPage();
    api.queue(
      'PATCH /api/mcp/tools/gh__create_issue',
      jsonResponse(400, { error: { code: 'secret_required', message: 'needs code' } }),
    );
    // Locally this looks harmless (lowering), but the server is the authority.
    await user.selectOptions(await screen.findByLabelText('Mức quyền của gh__create_issue'), 'safe');
    expect(await screen.findByRole('form', { name: 'Xác nhận' })).toBeInTheDocument();
  });

  it('enables a plugin with the acknowledgement and no code (M12, owner 03/12)', async () => {
    const user = userEvent.setup();
    renderPage('/tools?tab=plugins');
    expect(await screen.findByText('Hello')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /Plugin/ })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText(/SHA-256 abcdef012345/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Bật' }));
    const form = screen.getByRole('form', { name: 'Xác nhận' });
    expect(within(form).getByText(/chạy mã Python/)).toBeInTheDocument();
    expect(within(form).queryByLabelText(/Mật khẩu hoặc mã PIN|Mã xác thực/)).toBeNull();
    const confirm = within(form).getByRole('button', { name: 'Bật' });
    expect(confirm).toBeDisabled();
    expect(within(form).getByText(/đánh dấu ô xác nhận/)).toBeInTheDocument();
    // The whole sentence is the label, so clicking the text ticks the box.
    await user.click(within(form).getByText(/Tôi đã đọc mã plugin này/));
    expect(within(form).getByRole('checkbox')).toBeChecked();
    expect(within(form).queryByText(/đánh dấu ô xác nhận/)).toBeNull();
    await user.click(confirm);
    await waitFor(() => expect(calls('POST /api/plugins/hello/enable')).toHaveLength(1));
    expect(body('POST /api/plugins/hello/enable')).toEqual({ acknowledge_code: true });
  });

  it('rescans the plugin folder', async () => {
    const user = userEvent.setup();
    renderPage('/tools?tab=plugins');
    await user.click(await screen.findByRole('button', { name: 'Quét lại' }));
    await waitFor(() => expect(calls('POST /api/plugins/rescan')).toHaveLength(1));
  });
});

describe('Công cụ on a phone (v0.1.29)', () => {
  beforeEach(asPhone);

  it('turns a tool off on its row and changes its level in a sheet', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('switch', { name: 'Bật Đọc trang web' }));
    expect(body('PATCH /api/mcp/tools/web_fetch')).toEqual({ enabled: false });
    await user.click(screen.getByRole('button', { name: /^Đọc trang web/ }));
    const sheet = within(screen.getByRole('dialog', { name: 'Đọc trang web' }));
    await user.click(sheet.getByRole('button', { name: /^An toàn/ }));
    await waitFor(() => expect(calls('PATCH /api/mcp/tools/web_fetch')).toHaveLength(2));
    expect(body('PATCH /api/mcp/tools/web_fetch', 1)).toEqual({ level: 'safe' });
  });
});
