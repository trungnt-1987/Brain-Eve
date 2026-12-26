// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import { SkillsPage } from '../skills/SkillsPage';
import type { SkillSummary } from '../skills/api';
import { SandboxLine } from './AuditPanel';
import type { AuditWorkspace } from './api';

const AUDIT: SkillSummary = {
  slug: 'security-audit',
  name: 'Kiểm tra bảo mật mã nguồn',
  description: 'Tìm lỗ hổng bảo mật',
  group: 'Hệ thống',
  enabled: true,
  source: 'system',
  readonly: true,
  uses: 0,
  last_used: null,
  stale: false,
  references: [],
};

const WS: AuditWorkspace = { id: 'a1b2c3d4e5f6', name: 'shop-api', files: 42, bytes: 2048, created: 1_796_000_000, expires: 1_796_600_000 };
const LIST = {
  workspaces: [WS],
  max_upload_bytes: 1024 * 1024,
  keep_days: 7,
  max_workspaces: 5,
  delegate: { provider: null, model: null },
};
const READY = { ok: true, detail: '', python: '3.12.12', node: 'v26.1.0', slots: 2, busy: 0, max_timeout: 600, network: false };

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/skills': () => jsonResponse(200, [AUDIT]),
    'GET /api/audit/workspaces': () => jsonResponse(200, LIST),
    'POST /api/audit/workspaces': () => jsonResponse(201, { ...WS, removed: ['old-api.zip'] }),
    'PUT /api/audit/settings': (init) => jsonResponse(200, JSON.parse(String(init?.body ?? '{}')) as object),
    'GET /api/models': () =>
      jsonResponse(200, {
        default: 'ollama',
        providers: [{ id: 'ollama', label: 'Ollama', configured: true, default_model: 'qwen3:8b', models: ['qwen3:8b'] }],
      }),
    'DELETE /api/audit/workspaces/a1b2c3d4e5f6': () => new Response(null, { status: 204 }),
    'GET /api/sandbox/status': () => jsonResponse(200, READY),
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
  return api.fn.mock.calls.filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}`.endsWith(key));
}

function ChatDraft() {
  const location = useLocation();
  return <p data-testid="draft">{(location.state as { draft?: string } | null)?.draft}</p>;
}

function renderPage(owner: boolean) {
  return render(
    <MemoryRouter initialEntries={['/skills']}>
      <Routes>
        <Route path="/skills" element={<SkillsPage owner={owner} />} />
        <Route path="/chat" element={<ChatDraft />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('security-audit panel', () => {
  it('is offered only to the owner', async () => {
    renderPage(false);
    await screen.findByText('Kiểm tra bảo mật mã nguồn');
    expect(screen.queryByRole('button', { name: /Mã cần kiểm tra/ })).toBeNull();
  });

  it('says why the sandbox is down in the language of the page (RQA1-03)', async () => {
    const down = { ...READY, ok: false, detail: 'Hộp cát (eve-sandbox) chưa chạy trên máy chủ này', reason: 'not_started' };
    await i18n.changeLanguage('en');
    try {
      render(<SandboxLine status={down} />);
      expect(screen.getByRole('status').textContent).toBe(
        'The sandbox is not running: code audits and skill scripts cannot run. ' +
          '(the eve-sandbox service is not switched on on this server)',
      );
    } finally {
      await i18n.changeLanguage('vi');
    }
  });

  it('lists the code, the sandbox state, and starts the audit in the chat', async () => {
    renderPage(true);
    await userEvent.click(await screen.findByRole('button', { name: /Mã cần kiểm tra cho kỹ năng/ }));
    expect(await screen.findByText('shop-api')).toBeTruthy();
    expect(await screen.findByText(/Hộp cát sẵn sàng: Python 3\.12\.12, Node v26\.1\.0/)).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Bắt đầu kiểm tra bộ mã shop-api' }));
    expect(screen.getByTestId('draft').textContent).toBe(
      '/security-audit Kiểm toán bảo mật đầy đủ bộ mã "shop-api" (thư mục làm việc a1b2c3d4e5f6).',
    );
  });

  it('uploads a .zip and deletes a workspace', async () => {
    renderPage(true);
    await userEvent.click(await screen.findByRole('button', { name: /Mã cần kiểm tra cho kỹ năng/ }));
    await screen.findByText('shop-api');
    const zip = new File(['PK'], 'shop-api.zip', { type: 'application/zip' });
    await userEvent.upload(screen.getByTestId('audit-file'), zip);
    await waitFor(() => expect(calls('POST /api/audit/workspaces')).toHaveLength(1));
    expect(String(calls('POST /api/audit/workspaces')[0]?.[0])).toContain('name=shop-api.zip');
    expect(await screen.findByText(/Đã xoá bộ mã cũ nhất để giữ tối đa 5 bộ: old-api\.zip/)).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: 'Xoá bộ mã shop-api' }));
    await waitFor(() => expect(calls('DELETE /api/audit/workspaces/a1b2c3d4e5f6')).toHaveLength(1));
  });

  it('saves the Model of the helper roles', async () => {
    renderPage(true);
    await userEvent.click(await screen.findByRole('button', { name: /Mã cần kiểm tra cho kỹ năng/ }));
    const select = await screen.findByLabelText('Model cho các vai phụ (tìm lỗi, kiểm chứng)');
    await screen.findByRole('option', { name: 'qwen3:8b' });
    await userEvent.selectOptions(select, 'qwen3:8b');
    await waitFor(() => expect(calls('PUT /api/audit/settings')).toHaveLength(1));
    expect(JSON.parse(String(calls('PUT /api/audit/settings')[0]?.[1]?.body))).toEqual({ provider: 'ollama', model: 'qwen3:8b' });
  });

  it('refuses a file that is not a .zip or too large, and blocks the start when the sandbox is down', async () => {
    api.queue('GET /api/sandbox/status', jsonResponse(200, { ...READY, ok: false, detail: 'không kết nối được' }));
    renderPage(true);
    await userEvent.click(await screen.findByRole('button', { name: /Mã cần kiểm tra cho kỹ năng/ }));
    await screen.findByText('shop-api');
    expect(await screen.findByText(/Hộp cát chưa chạy/)).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Bắt đầu kiểm tra bộ mã shop-api' }).hasAttribute('disabled')).toBe(true);
    const input = screen.getByTestId('audit-file');
    await userEvent.upload(input, new File(['x'], 'code.tar.gz'), { applyAccept: false });
    expect(await screen.findByText('Chỉ nhận tệp .zip.')).toBeTruthy();
    await userEvent.upload(input, new File([new Uint8Array(2 * 1024 * 1024)], 'big.zip'));
    expect(await screen.findByText(/lớn hơn giới hạn/)).toBeTruthy();
    expect(calls('POST /api/audit/workspaces')).toHaveLength(0);
  });
});
