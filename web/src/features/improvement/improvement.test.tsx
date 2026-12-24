// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, asTurningPhone } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import { AgentProcedures } from './AgentProcedures';
import { GovernancePanel } from './GovernancePanel';
import { parseRoutingCases, VerifiedDialog } from './VerifiedDialog';

const POLICY = { mode: 'suggest', version: 0, capabilities: { capture: true, manual_apply: true, trial: false, activation: false } };
const TARGET = {
  target_id: `imt_${'a'.repeat(24)}`,
  kind: 'skill',
  slug: 'bao-gia',
  source_hash: 'h',
  status: 'live',
  generation: 1,
  revision_id: 'imr_x',
  updated_at: '2026-12-07T10:00:00',
  drift: '',
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/improvement/policy': () => jsonResponse(200, POLICY),
    'GET /api/improvement/targets': () => jsonResponse(200, []),
    'POST /api/improvement/targets/capture': () => jsonResponse(200, { target_id: TARGET.target_id, generation: 1 }),
    'GET /api/improvement/governance': () => jsonResponse(200, { live: [], count: 0, grants: 0, policy: POLICY }),
    'GET /api/improvement/needs': () =>
      jsonResponse(200, [
        { family: 'skill:bao-gia', score: 21.5, sources: ['repeated_failure'], label: 'Báo giá' },
        { family: 'experiment:ime_55318b7192f75a10c5b3351d', score: 121, sources: ['owner_request'], label: 'Thử cải tiến kỹ năng tính doanh thu' },
      ]),
    'GET /api/improvement/procedures': () =>
      jsonResponse(200, {
        procedures: [
          { procedure_id: `ipr_${'b'.repeat(24)}`, agent_slug: 'ban-hang', text: 'Luôn hỏi số lượng trước.', source: 'owner', status: 'draft', created_at: '2026-12-07T10:00:00' },
        ],
        overlays: [],
        bundles: [],
      }),
    'GET /api/improvement/imports': () => jsonResponse(200, []),
    [`POST /api/improvement/procedures/ipr_${'b'.repeat(24)}/apply`]: () => jsonResponse(200, { pointer_id: 'iao_x' }),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('csrf');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Cải tiến có kiểm chứng', () => {
  it('reads routing test questions written one per line', () => {
    expect(parseRoutingCases('+ báo giá máy in\n- thời tiết\n~ viết email => soan-email\n\n')).toEqual([
      { query: 'báo giá máy in', kind: 'positive' },
      { query: 'thời tiết', kind: 'negative' },
      { query: 'viết email', kind: 'competing', expected: 'soan-email' },
    ]);
  });

  it('offers to track a skill that is not tracked yet', async () => {
    render(<VerifiedDialog slug="bao-gia" name="Báo giá" onClose={() => undefined} />);
    const button = await screen.findByRole('button', { name: 'Bắt đầu theo dõi' });
    await userEvent.click(button);
    await waitFor(() =>
      expect(api.fn.mock.calls.some(([url, init]) => String(url).endsWith('/api/improvement/targets/capture') && init?.method === 'POST')).toBe(true),
    );
    const body = JSON.parse(String(api.fn.mock.calls.find(([url]) => String(url).endsWith('/targets/capture'))?.[1]?.body)) as Record<string, string>;
    expect(body.kind).toBe('skill');
    expect(body.event_key).toMatch(/^ui-/);
  });

  it('shows the tabs once the skill is tracked', async () => {
    api.queue('GET /api/improvement/targets', jsonResponse(200, [TARGET]));
    api.queue(`GET /api/improvement/targets/${TARGET.target_id}/cases`, jsonResponse(200, []));
    render(<VerifiedDialog slug="bao-gia" name="Báo giá" onClose={() => undefined} />);
    expect(await screen.findByRole('tab', { name: 'Bộ ca' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Mô tả' })).toBeInTheDocument();
    expect(await screen.findByText('Chưa có ca nào.')).toBeInTheDocument();
  });

  it('on a phone, asks before a criterion of a case is dropped, not once the case is added', async () => {
    asPhone();
    api.queue('GET /api/improvement/targets', jsonResponse(200, [TARGET]));
    const cases = `/api/improvement/targets/${TARGET.target_id}/cases`;
    for (let n = 0; n < 3; n += 1) api.queue(`GET ${cases}`, jsonResponse(200, []));
    api.queue(`POST ${cases}`, jsonResponse(201, {}));
    const ask = answerConfirm(false);
    const close = vi.fn();
    const user = userEvent.setup();
    render(<VerifiedDialog slug="bao-gia" name="Báo giá" onClose={close} />);
    await user.click(await screen.findByText('Thêm ca', { selector: 'summary' }));
    await user.type(screen.getByRole('textbox', { name: 'Có chứa' }), 'VAT');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(1));
    expect(close).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText(/^Việc cần làm/), 'Báo giá');
    await user.type(screen.getByLabelText(/^Khoá nguồn/), 'gia');
    await user.click(screen.getByRole('button', { name: 'Thêm ca' }));
    await waitFor(() => expect(screen.getByLabelText(/^Việc cần làm/)).toHaveValue(''));
    await user.keyboard('{Escape}');
    await waitFor(() => expect(close).toHaveBeenCalled());
    expect(ask).toHaveBeenCalledTimes(1);
  });

  it('on a phone, asks before a description or an assistant is dropped, not once it was sent', async () => {
    const turn = asTurningPhone();
    api = routedFetch({
      'GET /api/improvement/policy': () => jsonResponse(200, POLICY),
      'GET /api/improvement/targets': () => jsonResponse(200, [TARGET]),
      [`GET /api/improvement/targets/${TARGET.target_id}/cases`]: () => jsonResponse(200, []),
      'GET /api/improvement/routing': () => jsonResponse(200, { candidates: [], overlays: [] }),
      'POST /api/improvement/routing/evaluate': () => jsonResponse(200, {}),
      'GET /api/improvement/skill-pointers': () => jsonResponse(200, []),
      'GET /api/improvement/grants': () => jsonResponse(200, []),
      'POST /api/improvement/grants': () => jsonResponse(500, {}),
    });
    vi.stubGlobal('fetch', api.fn);
    const ask = answerConfirm(false);
    const close = vi.fn();
    const user = userEvent.setup();
    render(<VerifiedDialog slug="bao-gia" name="Báo giá" onClose={close} />);

    await user.click(await screen.findByRole('tab', { name: 'Mô tả' }));
    await user.type(screen.getByLabelText('Mô tả mới'), 'Soạn báo giá');
    await user.type(screen.getByLabelText(/^Câu hỏi thử/), '+ giá máy in');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(1));
    await user.click(screen.getByRole('button', { name: 'Đánh giá' }));
    await screen.findByText('Đã lưu');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(close).toHaveBeenCalledTimes(1));
    expect(ask).toHaveBeenCalledTimes(1);

    // Refused, then turned on its side: the name, the share and what was said stay.
    await user.click(screen.getByRole('tab', { name: 'Đang dùng' }));
    await user.type(screen.getByRole('textbox', { name: 'Trợ lý' }), 'ke-toan');
    await user.click(screen.getByRole('button', { name: 'Cho phép' }));
    const said = (await screen.findByRole('status')).textContent;
    turn(false);
    expect(await screen.findByRole('textbox', { name: 'Trợ lý' })).toHaveValue('ke-toan');
    expect(screen.getByRole('status')).toHaveTextContent(String(said));
    turn(true);
    await user.click(await screen.findByRole('textbox', { name: 'Trợ lý' }));
    await user.keyboard('{Escape}');
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(2));
    expect(close).toHaveBeenCalledTimes(1);
  });

  it('applies a procedure only after it was read against the rules', async () => {
    render(<AgentProcedures slug="ban-hang" others={[]} />);
    const apply = await screen.findByRole('button', { name: 'Áp dụng' });
    expect(apply).toBeDisabled();
    await userEvent.click(screen.getByRole('checkbox', { name: 'Đã đọc và đối chiếu với luật của Trợ lý' }));
    expect(apply).toBeEnabled();
    await userEvent.click(apply);
    await waitFor(() =>
      expect(api.fn.mock.calls.some(([url, init]) => String(url).includes('/procedures/ipr_') && init?.method === 'POST')).toBe(true),
    );
  });

  it('shows the policy and what to improve first', async () => {
    render(<GovernancePanel />);
    // QA4-011: names, not internal codes; the number says what it is.
    expect(await screen.findByText(/Kỹ năng: Báo giá/)).toBeInTheDocument();
    expect(screen.getByText(/Thử nghiệm: Thử cải tiến kỹ năng tính doanh thu/)).toBeInTheDocument();
    expect(screen.getByText('· điểm ưu tiên 121')).toBeInTheDocument();
    expect(screen.queryByText(/ime_55318b/)).not.toBeInTheDocument();
    expect(await screen.findByText(/Kỹ năng: Báo giá/)).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Bật (gợi ý, mọi thay đổi chờ duyệt)' })).toBeChecked();
    expect(screen.getByRole('button', { name: 'Tạm dừng tất cả' })).toBeDisabled();
  });
});
