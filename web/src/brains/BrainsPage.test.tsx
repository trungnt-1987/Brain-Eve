// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { setCsrfToken } from '../api';
import i18n from '../i18n';
import { asTurningPhone, PhoneScreen } from '../test-phone';
import { answerConfirm, BRAIN, jsonResponse, routedFetch } from '../test-utils';
import type { BrainInfo } from './api';
import { BrainsValueProvider } from './BrainsContext';
import { BrainsPage } from './BrainsPage';

const WORK: BrainInfo = { ...BRAIN, id: 'work0002', label: 'Công ty', position: 1, is_default: false };

/** The 2b-2 sections load these on their own; BrainsPage.2b2.test.tsx covers them. */
const QUIET = {
  'GET /api/brains/trash': () => jsonResponse(200, { brains: [], days: 30 }),
  'GET /api/brains/folders': () =>
    jsonResponse(200, { enabled: false, roots: [], root: 0, path: '', folders: [], notes: 0 }),
};

let api: ReturnType<typeof routedFetch>;
const reload = vi.fn(() => Promise.resolve());

function calls(key: string): unknown[] {
  return api.fn.mock.calls
    .filter((c) => `${c[1]?.method ?? 'GET'} ${String(c[0])}` === key)
    .map((c) => (c[1]?.body ? JSON.parse(String(c[1].body)) : undefined));
}

function renderPage(brains: BrainInfo[] = [BRAIN, WORK], maxBrains = 10) {
  return render(
    <BrainsValueProvider value={{ current: BRAIN, brains, maxBrains, reload }}>
      <MemoryRouter>
        <BrainsPage />
      </MemoryRouter>
    </BrainsValueProvider>,
  );
}

function row(name: string): HTMLElement {
  const label = screen.getAllByText(name, { selector: 'b' })[0];
  const li = label?.closest('li');
  if (!li) throw new Error(`no row ${name}`);
  return li;
}

beforeEach(async () => {
  api = routedFetch(QUIET);
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  reload.mockClear();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('BrainsPage', () => {
  it('on a phone, an answer that comes late leaves the sheet opened since and its text', async () => {
    asTurningPhone();
    let answer: () => void = () => undefined;
    api.queue('POST /api/brains', new Promise((resolve) => (answer = () => resolve(jsonResponse(201, WORK)))));
    const user = userEvent.setup();
    render(
      <PhoneScreen title="Bộ não">
        <MemoryRouter>
          <BrainsPage />
        </MemoryRouter>
      </PhoneScreen>,
    );
    const open = async () => {
      await user.click(screen.getByRole('button', { name: 'Thêm bộ não' }));
      await user.click(screen.getByRole('button', { name: /^Tạo bộ não/ }));
    };
    await open();
    await user.type(screen.getByLabelText('Tên bộ não'), 'Công ty');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    await user.keyboard('{Escape}');
    await open();
    await user.type(screen.getByLabelText('Tên bộ não'), 'Gia đình');
    answer();
    expect(await screen.findByRole('status')).toHaveTextContent('Công ty');
    expect(screen.getByLabelText('Tên bộ não')).toHaveValue('Gia đình');
  });

  it('on a phone, a refused name says nothing in the sheet opened after it', async () => {
    asTurningPhone();
    api.queue('POST /api/brains', jsonResponse(507, { error: { code: 'disk_full', message: 'x' } }));
    answerConfirm(true);
    const user = userEvent.setup();
    render(
      <PhoneScreen title="Bộ não">
        <MemoryRouter>
          <BrainsPage />
        </MemoryRouter>
      </PhoneScreen>,
    );
    const open = async () => {
      await user.click(screen.getByRole('button', { name: 'Thêm bộ não' }));
      await user.click(screen.getByRole('button', { name: /^Tạo bộ não/ }));
    };
    await open();
    await user.type(screen.getByLabelText('Tên bộ não'), 'Công ty');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Ổ đĩa sắp đầy');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await open();
    expect(screen.getByLabelText('Tên bộ não')).toHaveValue('');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('a Brain made while the phone was on its side: its sheet does not open again', async () => {
    const turn = asTurningPhone();
    api.queue('POST /api/brains', jsonResponse(201, WORK));
    const user = userEvent.setup();
    render(
      <PhoneScreen title="Bộ não">
        <MemoryRouter>
          <BrainsPage />
        </MemoryRouter>
      </PhoneScreen>,
    );
    await user.click(screen.getByRole('button', { name: 'Thêm bộ não' }));
    await user.click(screen.getByRole('button', { name: /^Tạo bộ não/ }));
    await user.type(within(screen.getByRole('dialog')).getByLabelText('Tên bộ não'), 'Công ty');
    turn(false);
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    await waitFor(() => expect(calls('POST /api/brains')).toHaveLength(1));
    await screen.findByRole('status');
    turn(true);
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('lists the Brains with what each one is', () => {
    renderPage([BRAIN, { ...WORK, paused: true }]);
    const main = within(row('Brain chính'));
    expect(main.getByText('Đang mở')).toBeInTheDocument();
    expect(main.getByText('Mặc định')).toBeInTheDocument();
    expect(main.queryByRole('button', { name: 'Đặt mặc định' })).toBeNull();
    expect(main.queryByRole('button', { name: 'Mở' })).toBeNull();
    expect(main.getByRole('button', { name: 'Đưa Brain chính lên' })).toBeDisabled();
    const work = within(row('Công ty'));
    expect(work.getByText('Tạm dừng')).toBeInTheDocument();
    expect(work.getByRole('button', { name: 'Chạy lại' })).toBeInTheDocument();
    expect(work.getByRole('button', { name: 'Đưa Công ty xuống' })).toBeDisabled();
    expect(screen.getByText(/Đang có 2\/10/)).toBeInTheDocument();
  });

  it('creates a Brain and reloads the list', async () => {
    api.queue('POST /api/brains', jsonResponse(201, { ...WORK, id: 'new00003', label: 'Gia đình' }));
    const user = userEvent.setup();
    renderPage();
    const create = screen.getByRole('button', { name: 'Tạo' });
    expect(create).toBeDisabled();
    await user.type(screen.getByLabelText('Tên bộ não'), '  Gia đình ');
    await user.click(create);
    expect(await screen.findByRole('status')).toHaveTextContent('Đã tạo bộ não "Gia đình".');
    expect(calls('POST /api/brains')).toEqual([{ label: '  Gia đình ' }]);
    expect(reload).toHaveBeenCalledOnce();
    expect(screen.getByLabelText('Tên bộ não')).toHaveValue('');
  });

  it('shows the limit and keeps create off', () => {
    renderPage([BRAIN, WORK], 2);
    expect(screen.getByLabelText('Tên bộ não')).toBeDisabled();
    expect(screen.getByText(/Đã đủ 2 bộ não/)).toBeInTheDocument();
  });

  it('renames inline and cancels', async () => {
    api.queue('PATCH /api/brains/work0002', jsonResponse(200, { ...WORK, label: 'Công ty ABC' }));
    const user = userEvent.setup();
    renderPage();
    await user.click(within(row('Công ty')).getByRole('button', { name: 'Đổi tên' }));
    const input = within(row('Brain chính').parentElement as HTMLElement).getAllByLabelText('Tên bộ não')[0];
    expect(input).toHaveFocus();
    expect(input).toHaveValue('Công ty');
    await user.click(screen.getByRole('button', { name: 'Huỷ' }));
    expect(screen.queryByRole('button', { name: 'Lưu' })).toBeNull();
    await user.click(within(row('Công ty')).getByRole('button', { name: 'Đổi tên' }));
    const again = screen.getAllByLabelText('Tên bộ não')[0] as HTMLElement;
    await user.clear(again);
    await user.type(again, 'Công ty ABC');
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Đã lưu.');
    expect(calls('PATCH /api/brains/work0002')).toEqual([{ label: 'Công ty ABC' }]);
    expect(screen.queryByRole('button', { name: 'Lưu' })).toBeNull();
  });

  it('moves, sets default and pauses', async () => {
    api.queue('PUT /api/brains/order', jsonResponse(200, { brains: [WORK, BRAIN], max_brains: 10 }));
    api.queue('POST /api/brains/work0002/default', jsonResponse(200, { ...WORK, is_default: true }));
    api.queue('PATCH /api/brains/work0002', jsonResponse(200, { ...WORK, paused: true }));
    const user = userEvent.setup();
    renderPage();
    await user.click(screen.getByRole('button', { name: 'Đưa Công ty lên' }));
    await waitFor(() => expect(calls('PUT /api/brains/order')).toEqual([{ ids: ['work0002', 'main0001'] }]));
    await user.click(within(row('Công ty')).getByRole('button', { name: 'Đặt mặc định' }));
    expect(await screen.findByText('"Công ty" là bộ não mặc định.')).toBeInTheDocument();
    await user.click(within(row('Công ty')).getByRole('button', { name: 'Tạm dừng' }));
    expect(await screen.findByText('Đã tạm dừng "Công ty".')).toBeInTheDocument();
    expect(calls('PATCH /api/brains/work0002')).toEqual([{ paused: true }]);
    expect(reload).toHaveBeenCalledTimes(3);
  });

  it('shows the server error as an alert', async () => {
    api.queue('POST /api/brains', jsonResponse(507, { error: { code: 'disk_full', message: 'x' } }));
    const user = userEvent.setup();
    renderPage();
    await user.type(screen.getByLabelText('Tên bộ não'), 'Gia đình');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Ổ đĩa sắp đầy, chưa tạo được bộ não mới.');
    expect(reload).not.toHaveBeenCalled();
    expect(screen.getByLabelText('Tên bộ não')).toHaveValue('Gia đình');
  });

  it('opens another Brain with a full page load', async () => {
    const assign = vi.fn();
    vi.stubGlobal('location', { ...window.location, assign });
    const user = userEvent.setup();
    renderPage();
    await user.click(within(row('Công ty')).getByRole('button', { name: 'Mở' }));
    expect(assign).toHaveBeenCalledWith('/b/work0002/overview');
  });
});
