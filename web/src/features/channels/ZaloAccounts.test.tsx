// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import type { ZaloAccount } from './api';
import './i18n';
import { ZaloAccounts } from './ZaloAccounts';

const QR = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUg==';
const BASE = '/api/channels/zalo_personal/accounts';

function account(id: string, extra: Partial<ZaloAccount> = {}): ZaloAccount {
  return {
    id,
    nickname: '',
    zalo_name: '',
    chat: false,
    state: 'logged_out',
    login_running: false,
    qr: null,
    reason: null,
    ...extra,
  };
}

const SHOP = account('a1b2c3d4e5f6', { nickname: 'Shop', zalo_name: 'Trung', chat: true, state: 'logged_in' });
const KHO = account('0123456789ab', { nickname: 'Kho', state: 'logged_in' });
const NEW = account('ffffffffffff', { nickname: 'Bán hàng', login_running: true });

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    [`GET ${BASE}`]: () => jsonResponse(200, [SHOP, KHO]),
    [`POST ${BASE}`]: () => jsonResponse(201, NEW),
    [`POST ${BASE}/${NEW.id}/cancel`]: () => jsonResponse(200, null),
    [`PUT ${BASE}/${KHO.id}/name`]: () => jsonResponse(200, { ...KHO, nickname: 'Kho 2' }),
    [`POST ${BASE}/${KHO.id}/chat`]: () => jsonResponse(200, { ...KHO, chat: true }),
    [`DELETE ${BASE}/${KHO.id}`]: () => new Response(null, { status: 204 }),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

function calls(key: string) {
  return api.fn.mock.calls.filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}` === key);
}

describe('ZaloAccounts', () => {
  it('lists accounts with nickname, Zalo name, state and the chat account', async () => {
    render(<ZaloAccounts />);
    const items = await screen.findAllByRole('listitem');
    expect(items).toHaveLength(2);
    expect(within(items[0] as HTMLElement).getByText('Shop')).toBeInTheDocument();
    expect(within(items[0] as HTMLElement).getByText(/Zalo: Trung/)).toBeInTheDocument();
    expect(within(items[0] as HTMLElement).getByText('Chat với Eve')).toBeInTheDocument();
    expect(within(items[0] as HTMLElement).queryByRole('button', { name: 'Dùng để chat với Eve' })).toBeNull();
    expect(within(items[1] as HTMLElement).getByText('đã đăng nhập')).toBeInTheDocument();
  });

  it('renames, switches the chat account and removes after asking', async () => {
    const user = userEvent.setup();
    render(<ZaloAccounts />);
    const kho = (await screen.findAllByRole('listitem'))[1] as HTMLElement;
    await user.click(within(kho).getByRole('button', { name: 'Đổi tên Kho' }));
    const input = within(kho).getByRole('textbox', { name: 'Đổi tên Kho' });
    await user.clear(input);
    await user.type(input, 'Kho 2{Enter}');
    await waitFor(() => expect(calls(`PUT ${BASE}/${KHO.id}/name`)).toHaveLength(1));
    expect(JSON.parse(String(calls(`PUT ${BASE}/${KHO.id}/name`)[0]?.[1]?.body))).toEqual({ nickname: 'Kho 2' });
    await user.click(within(kho).getByRole('button', { name: 'Dùng để chat với Eve' }));
    await waitFor(() => expect(calls(`POST ${BASE}/${KHO.id}/chat`)).toHaveLength(1));
    await user.click(within(kho).getByRole('button', { name: 'Xoá Kho' }));
    expect(calls(`DELETE ${BASE}/${KHO.id}`)).toHaveLength(0);
    const ask = within(kho).getByRole('group', { name: 'Xoá' });
    await user.click(within(ask).getByRole('button', { name: 'Xoá' }));
    await waitFor(() => expect(calls(`DELETE ${BASE}/${KHO.id}`)).toHaveLength(1));
  });

  it('adds an account in a dialog: warning, nickname, QR, scanned, done', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<ZaloAccounts />);
    await screen.findAllByRole('listitem');
    await user.click(screen.getByRole('button', { name: 'Thêm tài khoản' }));
    const dialog = screen.getByRole('dialog', { name: 'Kết nối Zalo cá nhân' });
    expect(within(dialog).getByText(/Tuyệt đối không sử dụng với mục đích Spam/)).toBeInTheDocument();
    const nickname = within(dialog).getByLabelText('Tên gợi nhớ (tuỳ chọn)');
    expect(nickname).toHaveFocus();
    await user.type(nickname, 'Bán hàng');
    api.queue(`GET ${BASE}/${NEW.id}`, jsonResponse(200, { ...NEW, state: 'qr', qr: QR }));
    api.queue(`GET ${BASE}/${NEW.id}`, jsonResponse(200, { ...NEW, state: 'scanned' }));
    api.queue(`GET ${BASE}/${NEW.id}`, jsonResponse(200, { ...NEW, state: 'logged_in', login_running: false }));
    await user.click(within(dialog).getByRole('button', { name: 'Tôi hiểu rủi ro, hiện mã QR' }));
    expect(JSON.parse(String(calls(`POST ${BASE}`)[0]?.[1]?.body))).toEqual({ nickname: 'Bán hàng', accept_risk: true });
    expect(await within(dialog).findByText('Đang tạo mã QR…')).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(1500));
    expect(await within(dialog).findByRole('img', { name: 'Mã QR đăng nhập Zalo' })).toHaveAttribute('src', QR);
    expect(within(dialog).getByText(/biểu tượng QR góc trên/)).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(1500));
    expect(await within(dialog).findByText(/Đã quét/)).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(1500));
    expect(await within(dialog).findByText('Đã kết nối Bán hàng.')).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(1900));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(calls(`POST ${BASE}/${NEW.id}/cancel`)).toHaveLength(0);
  });

  it('closing the dialog cancels a login that was not finished', async () => {
    const user = userEvent.setup();
    render(<ZaloAccounts />);
    await screen.findAllByRole('listitem');
    await user.click(screen.getByRole('button', { name: 'Thêm tài khoản' }));
    const dialog = screen.getByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Tôi hiểu rủi ro, hiện mã QR' }));
    await within(dialog).findByText('Đang tạo mã QR…');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(calls(`POST ${BASE}/${NEW.id}/cancel`)).toHaveLength(1));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('says why an account could not be added', async () => {
    const user = userEvent.setup();
    api.queue(
      `POST ${BASE}`,
      jsonResponse(409, { error: { code: 'zalo_account', message: 'x', details: { reason: 'busy' } } }),
    );
    render(<ZaloAccounts />);
    await screen.findAllByRole('listitem');
    await user.click(screen.getByRole('button', { name: 'Thêm tài khoản' }));
    await user.click(screen.getByRole('button', { name: 'Tôi hiểu rủi ro, hiện mã QR' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Đang có một lần đăng nhập khác.');
  });

  it('says which Brain has Zalo on instead of offering a QR code here', async () => {
    api.queue(
      `GET ${BASE}`,
      jsonResponse(409, {
        error: { code: 'zalo_account', message: 'x', details: { reason: 'other_brain', brain: 'Công việc' } },
      }),
    );
    render(<ZaloAccounts />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Zalo cá nhân đang bật ở bộ não "Công việc".');
    expect(screen.getByRole('button', { name: 'Thêm tài khoản' })).toBeDisabled();
  });
});

describe('ZaloAccounts on a phone (v0.1.29)', () => {
  beforeEach(() => asPhone());

  it('has one row per account and its actions behind "⋯"', async () => {
    const user = userEvent.setup();
    render(<ZaloAccounts />);
    await user.click(await screen.findByRole('button', { name: 'Thao tác khác: Kho' }));
    const rows = within(screen.getByRole('dialog', { name: 'Kho' })).getAllByRole('button');
    expect(rows.slice(1).map((r) => r.textContent)).toEqual(['Dùng để chat với Eve', 'Đổi tên', 'Xoá']);
    await user.click(screen.getByRole('button', { name: 'Đổi tên' }));
    const field = screen.getByLabelText('Tên gợi nhớ (tuỳ chọn)');
    await user.clear(field);
    await user.type(field, 'Kho 2');
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(calls(`PUT ${BASE}/${KHO.id}/name`)).toHaveLength(1));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('a refused name says nothing in the form opened after it', async () => {
    answerConfirm(true);
    api.queue(`PUT ${BASE}/${KHO.id}/name`, jsonResponse(500, {}));
    const user = userEvent.setup();
    render(<ZaloAccounts />);
    const open = async () => {
      await user.click(await screen.findByRole('button', { name: 'Thao tác khác: Kho' }));
      await user.click(screen.getByRole('button', { name: 'Đổi tên' }));
    };
    await open();
    await user.type(screen.getByLabelText('Tên gợi nhớ (tuỳ chọn)'), ' 2');
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await open();
    expect(screen.queryByRole('alert')).toBeNull();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('asks before the name of a new account is dropped', async () => {
    const ask = answerConfirm(true);
    const user = userEvent.setup();
    render(<ZaloAccounts />);
    await user.click(await screen.findByRole('button', { name: 'Thêm tài khoản' }));
    await user.type(screen.getByLabelText('Tên gợi nhớ (tuỳ chọn)'), 'Kho 3');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(ask).toHaveBeenCalledTimes(1);
  });

  it('asks before it removes an account', async () => {
    const user = userEvent.setup();
    render(<ZaloAccounts />);
    await user.click(await screen.findByRole('button', { name: 'Thao tác khác: Kho' }));
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    expect(calls(`DELETE ${BASE}/${KHO.id}`)).toHaveLength(0);
    await user.click(within(screen.getByRole('dialog', { name: 'Xoá Kho' })).getByRole('button', { name: 'Xoá' }));
    await waitFor(() => expect(calls(`DELETE ${BASE}/${KHO.id}`)).toHaveLength(1));
  });

  it('shows the login in a sheet and cancels it when the sheet closes', async () => {
    const user = userEvent.setup();
    render(<ZaloAccounts />);
    await screen.findByText('Kho');
    await user.click(screen.getByRole('button', { name: 'Thêm tài khoản' }));
    const sheet = within(screen.getByRole('dialog', { name: 'Kết nối Zalo cá nhân' }));
    await user.click(sheet.getByRole('button', { name: 'Tôi hiểu rủi ro, hiện mã QR' }));
    expect(await sheet.findByText('Đang tạo mã QR…')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(calls(`POST ${BASE}/${NEW.id}/cancel`)).toHaveLength(1));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });
});
