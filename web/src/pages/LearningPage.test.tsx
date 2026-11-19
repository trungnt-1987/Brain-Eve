// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { LearningPage } from './LearningPage';

function json(status: number, body: unknown) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const memory = {
  id: 1,
  path: 'memory/learned/2026-11-18-winbox.md',
  title: 'Winbox',
  category: 'preference',
  confidence: 0.9,
  conversation_id: 'c1',
  message_ids: [3],
  commit: 'abc1234',
  status: 'active',
  exists: true,
  body: 'Anh cấu hình MikroTik bằng Winbox.',
  content_hash: 'a'.repeat(64),
  created_at: '2026-11-18T00:00:00Z',
  updated_at: '2026-11-18T00:00:00Z',
};

const proposal = {
  id: 'f'.repeat(32),
  title: 'Thêm bước kiểm tra',
  rationale: 'Hay quên',
  action: 'write',
  target_path: 'skills/sao-luu.md',
  status: 'passed',
  report: {
    ok: true,
    checks: [{ name: 'no_regression', ok: true, detail: '' }],
    cases: 1,
    baseline_passed: 1,
    candidate_passed: 1,
    warnings: [],
    harness2: { vendored: false, note: 'not vendored' },
  },
  created_by: 'trung',
  created_at: '2026-11-18T00:00:00Z',
  tested_at: '2026-11-18T00:00:00Z',
  decided_by: null,
  applied_commit: null,
  diff: '+4. Kiểm tra',
};

const status = {
  enabled: true,
  level: 1,
  vault_is_git: true,
  engine: null,
  idle_minutes: 10,
  min_confidence: 0.7,
  memories: 1,
  runs: 2,
  evidence: {},
  harness2: { vendored: false, license_present: false, note: 'not vendored yet' },
};

const fetchMock = vi.fn<typeof fetch>();
const calls: { url: string; method: string; body: unknown }[] = [];

beforeEach(async () => {
  calls.length = 0;
  fetchMock.mockReset();
  fetchMock.mockImplementation((input, init) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (method === 'GET' && url === '/api/learning/memories') return Promise.resolve(json(200, [memory]));
    if (method === 'GET' && url === '/api/learning/proposals') return Promise.resolve(json(200, [proposal]));
    if (method === 'GET' && url === '/api/learning/status') return Promise.resolve(json(200, status));
    if (url === '/api/learning/memories/1' && method === 'PUT')
      return Promise.resolve(json(409, { error: { code: 'conflict', message: 'x' } }));
    if (url.endsWith('/approve')) return Promise.resolve(json(200, { ...proposal, status: 'applied' }));
    if (url === '/api/learning/proposals' && method === 'POST')
      return Promise.resolve(json(400, { error: { code: 'invalid_proposal', message: 'x' } }));
    return Promise.resolve(json(200, { commit: 'def5678' }));
  });
  vi.stubGlobal('fetch', fetchMock);
  vi.stubGlobal('confirm', () => true);
  await i18n.changeLanguage('vi');
});

afterEach(() => vi.unstubAllGlobals());

describe('LearningPage', () => {
  it('lists memories, undoes one and reports edit conflicts', async () => {
    const user = userEvent.setup();
    render(<LearningPage />);
    expect(await screen.findByText('Anh cấu hình MikroTik bằng Winbox.')).toBeInTheDocument();
    expect(screen.getByText('mới học')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Đã hoàn tác'));
    expect(calls.some((c) => c.url === '/api/learning/memories/1/undo' && c.method === 'POST')).toBe(true);

    await user.click(screen.getByRole('button', { name: 'Sửa' }));
    const box = screen.getByLabelText('Nội dung ký ức');
    await user.clear(box);
    await user.type(box, 'Mới');
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Trạng thái đã thay đổi'));
    const put = calls.find((c) => c.method === 'PUT');
    expect(put?.body).toEqual({ body: 'Mới', base_hash: 'a'.repeat(64) });
  });

  it('shows the sandbox report and approves a proposal', async () => {
    const user = userEvent.setup();
    render(<LearningPage />);
    await user.click(await screen.findByRole('button', { name: 'Đề xuất cải tiến' }));
    expect(screen.getByText('+4. Kiểm tra')).toBeInTheDocument();
    expect(screen.getByText(/Không làm hỏng ca đánh giá/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Duyệt và áp dụng' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Đã áp dụng'));

    await user.type(screen.getByLabelText('Tên đề xuất'), 'Sai');
    await user.click(screen.getByRole('button', { name: 'Tạo đề xuất' }));
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Đề xuất không hợp lệ'));
  });

  it('shows status', async () => {
    const user = userEvent.setup();
    render(<LearningPage />);
    await user.click(await screen.findByRole('button', { name: 'Trạng thái' }));
    expect(screen.getByText('not vendored yet')).toBeInTheDocument();
    expect(screen.getByText('cùng engine của cuộc trò chuyện')).toBeInTheDocument();
  });
});
