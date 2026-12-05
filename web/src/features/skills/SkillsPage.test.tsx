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
import type { SkillSummary } from './api';
import { SkillsPage } from './SkillsPage';

function skill(slug: string, extra: Partial<SkillSummary> = {}): SkillSummary {
  return {
    slug,
    name: slug,
    description: `Mô tả ${slug}`,
    group: 'Chung',
    enabled: true,
    source: 'brain',
    readonly: false,
    uses: 0,
    last_used: null,
    stale: true,
    references: [],
    ...extra,
  };
}

const SKILLS = [
  skill('bao-cao-tuan', { name: 'Báo cáo tuần', uses: 3, last_used: 1_796_000_000, stale: false }),
  skill('cu', { name: 'Kỹ năng cũ', stale: true }),
  skill('query-wiki', { name: 'query-wiki', group: 'Hệ thống', source: 'system', readonly: true }),
];

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/skills': () => jsonResponse(200, SKILLS),
    'POST /api/skills/bao-cao-tuan/enabled': () => jsonResponse(200, { slug: 'bao-cao-tuan', commit: 'c1' }),
    'DELETE /api/skills/bao-cao-tuan': () => jsonResponse(200, { slug: 'bao-cao-tuan', commit: 'abc1234' }),
    'POST /api/brain/revert': () => jsonResponse(200, { commit: 'def5678' }),
    'POST /api/skills': () => jsonResponse(201, { slug: 'moi', commit: 'c2' }),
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
  return api.fn.mock.calls.filter(([url, init]) =>
    `${init?.method ?? 'GET'} ${String(url).split('?')[0]}`.endsWith(key),
  );
}

function show() {
  render(
    <MemoryRouter>
      <SkillsPage />
    </MemoryRouter>,
  );
}

describe('SkillsPage', () => {
  it('lists skills by group; system skills can be switched off or copied, not edited or deleted', async () => {
    show();
    const mine = within(await screen.findByRole('region', { name: 'Chung' }));
    expect(mine.getByText('Báo cáo tuần')).toBeInTheDocument();
    expect(mine.getByText(/^đã dùng 3 lần, gần nhất/)).toBeInTheDocument();
    expect(mine.getByText('chưa thấy dùng')).toBeInTheDocument();
    const system = within(screen.getByRole('region', { name: 'Hệ thống' }));
    expect(system.getByText('Hệ thống', { selector: '.sk-badge' })).toBeInTheDocument();
    expect(system.queryByRole('button', { name: /Sửa kỹ năng/ })).toBeNull();
    expect(system.queryByRole('button', { name: /Xoá kỹ năng/ })).toBeNull();
    expect(system.getByRole('button', { name: 'Tạo bản sao của query-wiki để sửa' })).toBeInTheDocument();
    expect(system.queryByRole('link', { name: /Xuất kỹ năng/ })).toBeNull();
    expect(screen.getByText('Đang bật 3/3')).toBeInTheDocument();
  });

  it('filters by group in the left column, as the sample', async () => {
    show();
    const user = userEvent.setup();
    const groups = within(await screen.findByRole('navigation', { name: 'Nhóm kỹ năng' }));
    expect(groups.getByRole('button', { name: /Tất cả/ })).toHaveAttribute('aria-pressed', 'true');
    await user.click(groups.getByRole('button', { name: /Hệ thống/ }));
    expect(screen.queryByRole('region', { name: 'Chung' })).toBeNull();
    expect(screen.getByRole('region', { name: 'Hệ thống' })).toBeInTheDocument();
  });

  it('switches a skill off', async () => {
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('switch', { name: 'Bật kỹ năng Báo cáo tuần' }));
    await waitFor(() => expect(calls('POST /api/skills/bao-cao-tuan/enabled')).toHaveLength(1));
    expect(JSON.parse(String(calls('POST /api/skills/bao-cao-tuan/enabled')[0]?.[1]?.body))).toEqual({
      enabled: false,
    });
  });

  it('asks before deleting a skill, as in the sample (K3)', async () => {
    show();
    const user = userEvent.setup();
    const ask = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    await user.click(await screen.findByRole('button', { name: 'Xoá kỹ năng Báo cáo tuần' }));
    expect(ask).toHaveBeenCalledWith('Xoá kỹ năng «Báo cáo tuần»?');
    expect(calls('DELETE /api/skills/bao-cao-tuan')).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'Xoá kỹ năng Báo cáo tuần' }));
    expect(await screen.findByText('Đã xoá kỹ năng «Báo cáo tuần»')).toBeInTheDocument();
    expect(calls('DELETE /api/skills/bao-cao-tuan')).toHaveLength(1);
    ask.mockRestore();
  });

  it('adds a skill and refuses a description over 1,024 characters', async () => {
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thêm kỹ năng' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Thêm kỹ năng' }));
    await user.type(dialog.getByLabelText('Tên'), 'Mới');
    const desc = dialog.getByLabelText(/Mô tả/);
    await user.click(desc);
    await user.paste('x'.repeat(1025));
    expect(dialog.getByRole('button', { name: 'Lưu' })).toBeDisabled();
    await user.clear(desc);
    await user.type(desc, 'Viết báo cáo tuần.');
    await user.click(dialog.getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(calls('POST /api/skills')).toHaveLength(1));
    expect(JSON.parse(String(calls('POST /api/skills')[0]?.[1]?.body))).toMatchObject({
      name: 'Mới',
      description: 'Viết báo cáo tuần.',
      group: 'Chung',
    });
  });

  it('previews an import before adding it, and lists what was left out', async () => {
    api.queue(
      'POST /api/skills/import/preview',
      jsonResponse(200, {
        name: 'Họp',
        description: 'Tóm tắt biên bản họp.',
        group: 'Chung',
        body: '## Cách làm',
        references: { 'mau.md': '# Mẫu' },
        skipped: ['run.sh'],
        problem: null,
        slug: 'hop',
        exists: true,
        system: false,
      }),
    );
    api.queue('POST /api/skills/import', jsonResponse(201, { slug: 'hop', commit: 'c3' }));
    show();
    const user = userEvent.setup();
    await user.upload(screen.getByTestId('skill-import'), new File(['zip'], 'hop.zip'));
    const dialog = within(await screen.findByRole('dialog', { name: 'Nhập kỹ năng' }));
    expect(dialog.getByText('run.sh')).toBeInTheDocument();
    expect(dialog.getByText('mau.md')).toBeInTheDocument();
    await user.click(dialog.getByRole('checkbox', { name: /ghi đè bằng bản này/ }));
    await user.click(dialog.getByRole('button', { name: 'Thêm vào bộ não' }));
    expect(await screen.findByText('Đã thêm kỹ năng «Họp»')).toBeInTheDocument();
    expect(JSON.parse(String(calls('POST /api/skills/import')[0]?.[1]?.body))).toMatchObject({
      name: 'Họp',
      references: { 'mau.md': '# Mẫu' },
      replace: true,
    });
  });
});
