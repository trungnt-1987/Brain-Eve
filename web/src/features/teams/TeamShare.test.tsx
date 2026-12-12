// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { TeamSharePlan } from './api';
import { ExportTeam, ImportTeam } from './TeamShare';

const PLAN: TeamSharePlan = {
  kind: 'team',
  team: { name: 'Đội mới', purpose: 'Chăm khách', leader: 'cskh', decisions: ['Trả lời trong ngày'] },
  agents: [
    { slug: 'cskh', name: 'CSKH', role: 'Chăm khách', text: 'Luôn lịch sự.', exists: false, missing: false },
    { slug: 'ke-toan', name: 'Kế toán', role: 'Sổ sách', text: '', exists: true, missing: false },
    { slug: 'kho', name: 'kho', role: '', text: '', exists: false, missing: true },
  ],
  skills: [{ slug: 'chao', exists: false, role: 'Chào khách', text: 'Xin chào.' }],
  missing: ['kho'],
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  await import('./i18n');
  api = routedFetch({});
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

const file = () => new File(['zip'], 'doi.eve-team.zip', { type: 'application/zip' });

describe('team share', () => {
  it('links the export file', () => {
    render(<ExportTeam teamId={'a'.repeat(32)} withDecisions />);
    expect(screen.getByRole('link', { name: /Xuất team/ })).toHaveAttribute('download');
  });

  it('shows what the file holds, then imports without the pinned decisions by default', async () => {
    api.queue('POST /api/teams/import/preview', jsonResponse(200, PLAN));
    api.queue('POST /api/teams/import', jsonResponse(201, { team: { id: 't1', name: 'Đội mới' }, added: [], missing: [], decisions: 0 }));
    const onImported = vi.fn();
    const user = userEvent.setup();
    render(<ImportTeam onImported={onImported} onError={() => undefined} />);
    await user.upload(screen.getByTestId('team-share-input'), file());
    const dialog = within(await screen.findByRole('dialog', { name: 'Nhập team từ tệp' }));
    expect(dialog.getByText('Luôn lịch sự.')).toBeInTheDocument();
    expect(dialog.getByText('Đã có trong Eve này, giữ bản của bạn')).toBeInTheDocument();
    expect(dialog.getByText('Không có trong tệp và chưa có ở đây: bỏ qua')).toBeInTheDocument();
    expect(dialog.getByText('Trả lời trong ngày')).toBeInTheDocument();
    expect(dialog.getByRole('checkbox', { name: 'Nhập cả quyết định đã ghim' })).not.toBeChecked();
    await user.click(dialog.getByRole('button', { name: 'Nhập' }));
    await waitFor(() => expect(onImported).toHaveBeenCalledWith({ id: 't1', name: 'Đội mới' }));
    const imported = api.fn.mock.calls.find(([url]) => String(url).includes('/api/teams/import?') || String(url).endsWith('/api/teams/import'));
    expect(String(imported?.[0])).not.toContain('decisions=true');
  });

  it('imports the pinned decisions only when ticked', async () => {
    api.queue('POST /api/teams/import/preview', jsonResponse(200, PLAN));
    api.queue('POST /api/teams/import', jsonResponse(201, { team: { id: 't1', name: 'Đội mới' }, added: [], missing: [], decisions: 1 }));
    const user = userEvent.setup();
    render(<ImportTeam onImported={() => undefined} onError={() => undefined} />);
    await user.upload(screen.getByTestId('team-share-input'), file());
    const dialog = within(await screen.findByRole('dialog'));
    await user.click(dialog.getByRole('checkbox', { name: 'Nhập cả quyết định đã ghim' }));
    await user.click(dialog.getByRole('button', { name: 'Nhập' }));
    await waitFor(() => expect(api.fn.mock.calls.some(([url]) => String(url).includes('decisions=true'))).toBe(true));
  });

  it('reports a file Eve will not take', async () => {
    api.queue('POST /api/teams/import/preview', jsonResponse(422, { error: { code: 'team_share', message: 'this file is not a shared team' } }));
    const onError = vi.fn();
    const user = userEvent.setup();
    render(<ImportTeam onImported={() => undefined} onError={onError} />);
    await user.upload(screen.getByTestId('team-share-input'), file());
    await waitFor(() => expect(onError).toHaveBeenCalledWith(expect.stringContaining('this file is not a shared team')));
    expect(screen.queryByRole('dialog')).toBeNull();
  });
});
