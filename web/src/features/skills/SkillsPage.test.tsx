// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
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
    'GET /api/learning/skill-runs/bao-cao-tuan': () =>
      jsonResponse(200, {
        examples: { ok: true, tuning: 4, qualification: 12, estimated_calls: 67 },
        protected: false,
        runs: [
          {
            run_id: `ilr_${'a'.repeat(24)}`,
            slug: 'bao-cao-tuan',
            state: 'done',
            created_at: 1_796_000_000,
            finished_at: 1_796_000_100,
            estimated_calls: 67,
            progress: 6,
            error: '',
            chosen: 'c1',
            verdict: 'helped',
            outcomes: { win: 10, tie: 2, loss: 0 },
            p_value: 0.002,
            regressions: [],
            base_pass_rate: 0.2,
            candidate_pass_rate: 0.9,
            chosen_text: '---\nname: Báo cáo tuần\n---\nBản mới',
            applied_at: null,
            undone_at: null,
          },
        ],
      }),
    [`POST /api/learning/skill-runs/run/ilr_${'a'.repeat(24)}/apply`]: () =>
      jsonResponse(200, { applied: true, commit: 'c9' }),
    'PUT /api/learning/skill-runs/bao-cao-tuan/examples': () => jsonResponse(200, { commit: 'c3' }),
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
  it('lists skills in the shared table; system skills can be switched off or copied, not edited or deleted', async () => {
    show();
    // v0.1.10: one table on a computer or tablet (doc 07 section 10), the group in its own column.
    const table = await screen.findByRole('table', { name: 'Danh sách kỹ năng' });
    const mine = within(within(table).getByRole('row', { name: /Báo cáo tuần/ }));
    expect(mine.getByText('Chung')).toBeInTheDocument();
    expect(mine.getByText(/^đã dùng 3 lần, gần nhất/)).toBeInTheDocument();
    expect(within(within(table).getByRole('row', { name: /Kỹ năng cũ/ })).getByText('chưa thấy dùng')).toBeInTheDocument();
    const system = within(within(table).getByRole('row', { name: /query-wiki/ }));
    expect(system.getByText('Hệ thống', { selector: '.sbadge' })).toBeInTheDocument();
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
    const table = screen.getByRole('table', { name: 'Danh sách kỹ năng' });
    expect(within(table).queryByRole('row', { name: /Báo cáo tuần/ })).toBeNull();
    expect(within(table).getByRole('row', { name: /query-wiki/ })).toBeInTheDocument();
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

  it('finds a skill typed without accents (QA2-15)', async () => {
    show();
    const user = userEvent.setup();
    await screen.findByRole('row', { name: /Báo cáo tuần/ });
    await user.type(screen.getByRole('searchbox'), 'bao cao tuan');
    expect(screen.getByRole('row', { name: /Báo cáo tuần/ })).toBeInTheDocument();
    expect(screen.queryByRole('row', { name: /query-wiki/ })).toBeNull();
  });

  it('asks before deleting a skill, as in the sample (K3)', async () => {
    show();
    const user = userEvent.setup();
    const ask = answerConfirm(false, true);
    await user.click(await screen.findByRole('button', { name: 'Xoá kỹ năng Báo cáo tuần' }));
    expect(ask).toHaveBeenCalledWith(expect.objectContaining({ body: 'Xoá kỹ năng «Báo cáo tuần»?' }));
    expect(calls('DELETE /api/skills/bao-cao-tuan')).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'Xoá kỹ năng Báo cáo tuần' }));
    expect(await screen.findByText('Đã xoá kỹ năng «Báo cáo tuần»')).toBeInTheDocument();
    expect(calls('DELETE /api/skills/bao-cao-tuan')).toHaveLength(1);
    // The notice takes the deletion back (QA2-14).
    api.queue('POST /api/brain/revert', jsonResponse(200, { commit: 'def5678' }));
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    await waitFor(() => expect(calls('POST /api/brain/revert')).toHaveLength(1));
    expect(JSON.parse(String(calls('POST /api/brain/revert')[0]?.[1]?.body))).toEqual({ sha: 'abc1234' });
  });

  it('adds a skill and refuses a description over 1,024 characters', async () => {
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thêm kỹ năng' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Thêm kỹ năng' }));
    // UI-045: Save stays pressable; empty fields are named under themselves and nothing is sent.
    await user.click(dialog.getByRole('button', { name: 'Lưu' }));
    expect(await dialog.findByText('Chưa nhập tên kỹ năng.')).toBeInTheDocument();
    expect(dialog.getByText('Chưa nhập mô tả.')).toBeInTheDocument();
    await waitFor(() => expect(dialog.getByLabelText('Tên')).toHaveFocus());
    expect(dialog.getByLabelText('Tên')).toHaveAttribute('aria-invalid', 'true');
    await user.type(dialog.getByLabelText('Tên'), 'Mới');
    expect(dialog.queryByText('Chưa nhập tên kỹ năng.')).not.toBeInTheDocument();
    const desc = dialog.getByLabelText(/Mô tả/);
    await user.click(desc);
    await user.paste('x'.repeat(1025));
    expect(desc).toHaveAttribute('aria-invalid', 'true');
    await user.click(dialog.getByRole('button', { name: 'Lưu' }));
    expect(calls('POST /api/skills')).toHaveLength(0);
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

  it('says in the UI language why a file is not a skill (QA2-16)', async () => {
    const refused = (details: object) => jsonResponse(400, { error: { code: 'invalid_skill', message: 'the archive has no SKILL.md', details } });
    api.queue('POST /api/skills/import/preview', refused({ reason: 'no_skill' }));
    api.queue('POST /api/skills/import/preview', refused({ reason: 'some_day' }));
    show();
    const user = userEvent.setup();
    await screen.findByRole('row', { name: /Báo cáo tuần/ });
    const input = document.querySelector<HTMLInputElement>('input[type="file"]') as HTMLInputElement;
    await user.upload(input, new File(['x'], 'anh.zip'));
    expect(await screen.findByText('Gói này không có tệp SKILL.md nên không phải kỹ năng.')).toBeInTheDocument();
    await user.upload(input, new File(['x'], 'anh.zip'));
    expect(await screen.findByText('Không đọc được tệp: the archive has no SKILL.md')).toBeInTheDocument();
  });

  it('previews an import before adding it, and lists what was left out', async () => {
    api.queue(
      'POST /api/skills/import/preview',
      jsonResponse(200, {
        name: 'Họp',
        description: 'Tóm tắt biên bản họp.',
        group: 'Chung',
        body: '## Cách làm',
        references: { 'mau.md': '# Mẫu', 'scripts/tinh.py': 'print(1)' },
        skipped: ['run.exe'],
        problem: null,
        slug: 'hop',
        exists: true,
        system: false,
      }),
    );
    api.queue('POST /api/skills/import', jsonResponse(201, { slug: 'hop', commit: 'c3', enabled: false }));
    show();
    const user = userEvent.setup();
    await user.upload(screen.getByTestId('skill-import'), new File(['zip'], 'hop.zip'));
    const dialog = within(await screen.findByRole('dialog', { name: 'Nhập kỹ năng' }));
    expect(dialog.getByText('run.exe')).toBeInTheDocument();
    expect(dialog.getByText('mau.md, scripts/tinh.py')).toBeInTheDocument();
    // QA4-004: the preview names the scripts; the skill arrives switched off and the toast says so.
    expect(dialog.getByRole('note')).toHaveTextContent('1 tệp mã (script): scripts/tinh.py');
    await user.click(dialog.getByRole('checkbox', { name: /ghi đè bằng bản này/ }));
    await user.click(dialog.getByRole('button', { name: 'Thêm vào bộ não' }));
    expect(await screen.findByText(/Đã thêm kỹ năng «Họp» ở trạng thái tắt/)).toBeInTheDocument();
    expect(JSON.parse(String(calls('POST /api/skills/import')[0]?.[1]?.body))).toMatchObject({
      name: 'Họp',
      references: { 'mau.md': '# Mẫu', 'scripts/tinh.py': 'print(1)' },
      replace: true,
    });
  });

  it('improves a skill: examples, a sealed verdict, Apply only for a better result (5G H7)', async () => {
    const user = userEvent.setup();
    show();
    await user.click(await screen.findByRole('button', { name: 'Cải tiến kỹ năng Báo cáo tuần' }));
    expect(screen.queryByRole('button', { name: 'Cải tiến kỹ năng query-wiki' })).not.toBeInTheDocument();
    const dialog = within(await screen.findByRole('dialog', { name: /Cải tiến: Báo cáo tuần/ }));
    expect(await dialog.findByText(/4 ví dụ để sửa, 12 ví dụ niêm phong/)).toBeInTheDocument();
    expect(dialog.getByText('Tốt hơn')).toBeInTheDocument();
    expect(dialog.getByText(/thắng 10, hoà 2, thua 0/)).toBeInTheDocument();
    await user.click(dialog.getByText('Ví dụ (examples.json)'));
    const box = dialog.getByRole('textbox', { name: 'Ví dụ (examples.json)' });
    await user.click(box);
    await user.paste('{"a": 1}');
    await user.click(dialog.getByRole('button', { name: 'Lưu ví dụ' }));
    expect(await dialog.findByText('Ví dụ phải là một danh sách JSON.')).toBeInTheDocument();
    await user.clear(box);
    await user.paste('[{"prompt": "p", "expected": "x"}]');
    await user.click(dialog.getByRole('button', { name: 'Lưu ví dụ' }));
    expect(await dialog.findByText('Đã lưu ví dụ.')).toBeInTheDocument();
    await user.click(dialog.getByRole('button', { name: 'Áp dụng' }));
    expect(await dialog.findByText('Đã áp dụng bản mới.')).toBeInTheDocument();
    expect(calls(`/api/learning/skill-runs/run/ilr_${'a'.repeat(24)}/apply`)).toHaveLength(1);
  });
});

describe('SkillsPage on a phone (v0.1.29)', () => {
  beforeEach(() => asPhone());

  function open() {
    render(
      <MemoryRouter>
        <PhoneScreen title="Kỹ năng">
          <SkillsPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    return userEvent.setup();
  }

  it('asks before the group of a skill being written is dropped', async () => {
    const ask = answerConfirm(true);
    const user = open();
    await user.click(await screen.findByRole('button', { name: 'Thêm kỹ năng' }));
    await user.click(await screen.findByRole('button', { name: 'Tự viết' }));
    const group = await screen.findByLabelText('Nhóm');
    await user.clear(group);
    await user.type(group, 'Kho');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(ask).toHaveBeenCalledTimes(1);
  });

  it('switches a skill on its row and removes it from its sheet after asking', async () => {
    const ask = answerConfirm(true);
    const user = open();
    const row = (await screen.findByText('Báo cáo tuần')).closest('li') as HTMLElement;
    await user.click(within(row).getByRole('switch'));
    await waitFor(() => expect(calls('/skills/bao-cao-tuan/enabled')).toHaveLength(1));
    await user.click(within(row).getByRole('button', { name: /^Báo cáo tuần/ }));
    const sheet = within(screen.getByRole('dialog', { name: 'Báo cáo tuần' }));
    await user.click(sheet.getByRole('button', { name: /^Xoá/ }));
    await waitFor(() => expect(calls('DELETE /api/skills/bao-cao-tuan')).toHaveLength(1));
    expect(ask).toHaveBeenCalledTimes(1);
  });

  it('"+" offers the ways to add a skill', async () => {
    const user = open();
    await screen.findByText('Báo cáo tuần');
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: 'Thêm kỹ năng' }));
    await user.click(within(screen.getByRole('dialog', { name: 'Thêm kỹ năng' })).getByRole('button', { name: /Tự viết/ }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });
});
