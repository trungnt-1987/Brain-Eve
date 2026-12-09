// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import i18n from '../../i18n';
import { jsonResponse } from '../../test-utils';
import { SignInGate } from './SignInGate';

const fetchMock = vi.fn<typeof fetch>();
const CODE = 'ABCDE-FGHJK-MNPQR-STUVW';
const SECRET = 'JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP';
const BEGUN = { secret: SECRET, uri: 'otpauth://totp/Eve:trung?secret=x', qr: 'data:image/svg+xml;base64,PHN2Zy8+' };

type Handler = (body: Record<string, unknown>) => Response;

/** Answer the setup API by URL; `status` is what GET /api/auth/setup says. */
function serve(status: object, handlers: Record<string, Handler> = {}) {
  fetchMock.mockImplementation((input, init) => {
    const key = `${init?.method ?? 'GET'} ${String(input)}`;
    if (key === 'GET /api/auth/setup') return Promise.resolve(jsonResponse(200, status));
    const handler = handlers[key];
    const body = init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {};
    return Promise.resolve(handler ? handler(body) : jsonResponse(404, {}));
  });
}

const PENDING = { has_owner: false, code_pending: true, expires_at: '2026-12-06T03:00:00Z' };

beforeEach(async () => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function stepOne(user: ReturnType<typeof userEvent.setup>, code = CODE) {
  await user.type(await screen.findByLabelText(/^Mã thiết lập/), code.toLowerCase());
  await user.type(screen.getByLabelText(/^Tên đăng nhập/), 'Trung');
  await user.click(screen.getByRole('button', { name: 'Tiếp tục' }));
}

async function stepTwo(user: ReturnType<typeof userEvent.setup>, password2 = 'correct horse battery', withTotp = true) {
  await user.type(await screen.findByLabelText(/^Mật khẩu/), 'correct horse battery');
  await user.type(screen.getByLabelText('Nhập lại mật khẩu'), password2);
  if (withTotp) {
    // Two-factor sign-in is optional since 5B: ticked here, so the QR code and the code show.
    await user.click(screen.getByLabelText('Bật xác thực 2 lớp ngay'));
    await user.type(screen.getByLabelText('Mã 6 số trong ứng dụng xác thực'), '12a3456');
  }
  await user.click(screen.getByRole('button', { name: 'Tạo tài khoản' }));
}

const CODES = { recovery_codes: ['ABCD-EFGH-JKMN', 'PQRS-TUVW-XYZ2'] };

describe('SignInGate', () => {
  it('shows the normal sign-in page once an owner exists', async () => {
    serve({ has_owner: true, code_pending: false, expires_at: null });
    render(<SignInGate onSignedIn={vi.fn()} />);
    expect(await screen.findByRole('button', { name: 'Đăng nhập' })).toBeInTheDocument();
    expect(screen.queryByText('Thiết lập lần đầu')).not.toBeInTheDocument();
  });

  it('falls back to the sign-in page when the setup status cannot be read', async () => {
    fetchMock.mockResolvedValue(new Response('oops', { status: 502 }));
    render(<SignInGate onSignedIn={vi.fn()} />);
    expect(await screen.findByRole('button', { name: 'Đăng nhập' })).toBeInTheDocument();
  });

  it('shows how to make a setup code when there is no owner and no code, and reloads', async () => {
    serve({ has_owner: false, code_pending: false, expires_at: null });
    render(<SignInGate onSignedIn={vi.fn()} />);
    expect(await screen.findByRole('heading', { name: 'Chưa có mã thiết lập' })).toBeInTheDocument();
    expect(screen.getByText('docker compose run --rm eve-server eve owner setup-code')).toBeInTheDocument();
    serve(PENDING);
    await userEvent.setup().click(screen.getByRole('button', { name: 'Tải lại trang' }));
    expect(await screen.findByRole('heading', { name: 'Thiết lập lần đầu' })).toBeInTheDocument();
  });
});

describe('SetupPage', () => {
  it('creates the owner in three steps and then goes to sign-in', async () => {
    const begin = vi.fn<Handler>(() => jsonResponse(200, BEGUN));
    const finish = vi.fn<Handler>(() => {
      serve({ has_owner: true, code_pending: false, expires_at: null });
      return jsonResponse(200, CODES);
    });
    serve(PENDING, { 'POST /api/auth/setup/begin': begin, 'POST /api/auth/setup/finish': finish });
    render(<SignInGate onSignedIn={vi.fn()} />);
    const user = userEvent.setup();

    expect(await screen.findByText('1/3')).toBeInTheDocument();
    await stepOne(user);
    expect(begin).toHaveBeenCalledWith({ code: CODE, username: 'trung' });

    expect(await screen.findByText('2/3')).toBeInTheDocument();
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    await user.click(screen.getByLabelText('Bật xác thực 2 lớp ngay'));
    expect(screen.getByRole('img', { name: 'Mã QR để thêm Eve vào ứng dụng xác thực' })).toHaveAttribute('src', BEGUN.qr);
    expect(screen.getByText('JBSW Y3DP EHPK 3PXP JBSW Y3DP EHPK 3PXP')).toBeInTheDocument();
    await user.click(screen.getByLabelText('Bật xác thực 2 lớp ngay'));
    await stepTwo(user);
    expect(finish).toHaveBeenCalledWith({
      code: CODE,
      username: 'trung',
      password: 'correct horse battery',
      secret: SECRET,
      totp: '123456',
    });

    expect(await screen.findByRole('heading', { name: 'Đã tạo tài khoản' })).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('tên trung');
    expect(screen.getByText('ABCD-EFGH-JKMN')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Tôi đã lưu xong' }));
    expect(await screen.findByRole('button', { name: 'Đăng nhập' })).toBeInTheDocument();
  });

  it('creates a password-only owner when two-factor is left off', async () => {
    const finish = vi.fn<Handler>(() => {
      serve({ has_owner: true, code_pending: false, expires_at: null });
      return jsonResponse(200, { recovery_codes: [] });
    });
    serve(PENDING, { 'POST /api/auth/setup/begin': () => jsonResponse(200, BEGUN), 'POST /api/auth/setup/finish': finish });
    render(<SignInGate onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await stepOne(user);
    await stepTwo(user, 'correct horse battery', false);
    expect(finish).toHaveBeenCalledWith({ code: CODE, username: 'trung', password: 'correct horse battery' });
    expect(await screen.findByRole('status')).toHaveTextContent('Nên bật xác thực 2 lớp');
    await user.click(screen.getByRole('button', { name: 'Đến trang đăng nhập' }));
    expect(await screen.findByRole('button', { name: 'Đăng nhập' })).toBeInTheDocument();
  });

  it('keeps "Tiếp tục" off until the code is whole and says when the code is wrong', async () => {
    serve(PENDING, {
      'POST /api/auth/setup/begin': () =>
        jsonResponse(400, { error: { code: 'wrong_setup_code', message: 'x' } }),
    });
    render(<SignInGate onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText(/^Mã thiết lập/), 'ABCDE');
    await user.type(screen.getByLabelText(/^Tên đăng nhập/), 'trung');
    expect(screen.getByRole('button', { name: 'Tiếp tục' })).toBeDisabled();
    await user.clear(screen.getByLabelText(/^Mã thiết lập/));
    await stepOne(user);
    expect(await screen.findByRole('alert')).toHaveTextContent('Mã thiết lập không đúng');
    expect(screen.getByText('1/3')).toBeInTheDocument();
  });

  it('checks the two passwords match before sending anything', async () => {
    const finish = vi.fn<Handler>(() => jsonResponse(200, CODES));
    serve(PENDING, {
      'POST /api/auth/setup/begin': () => jsonResponse(200, BEGUN),
      'POST /api/auth/setup/finish': finish,
    });
    render(<SignInGate onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await stepOne(user);
    await stepTwo(user, 'something else entirely');
    expect(await screen.findByRole('alert')).toHaveTextContent('không khớp');
    expect(finish).not.toHaveBeenCalled();
  });

  it('explains a weak password and a wrong 6-digit code, and clears the code', async () => {
    let answer = jsonResponse(400, { error: { code: 'weak_password', message: 'x', details: { reason: 'common' } } });
    serve(PENDING, {
      'POST /api/auth/setup/begin': () => jsonResponse(200, BEGUN),
      'POST /api/auth/setup/finish': () => answer,
    });
    render(<SignInGate onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await stepOne(user);
    await stepTwo(user);
    expect(await screen.findByRole('alert')).toHaveTextContent('quá phổ biến');
    expect(screen.getByLabelText('Mã 6 số trong ứng dụng xác thực')).toHaveValue('');

    answer = jsonResponse(400, { error: { code: 'wrong_code', message: 'x' } });
    await user.type(screen.getByLabelText('Mã 6 số trong ứng dụng xác thực'), '654321');
    await user.click(screen.getByRole('button', { name: 'Tạo tài khoản' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Mã 6 số chưa đúng'));
    expect(screen.getByText('2/3')).toBeInTheDocument();
  });

  it('goes back to step 1 when the setup code ended meanwhile', async () => {
    serve(PENDING, {
      'POST /api/auth/setup/begin': () => jsonResponse(200, BEGUN),
      'POST /api/auth/setup/finish': () => jsonResponse(400, { error: { code: 'wrong_setup_code', message: 'x' } }),
    });
    render(<SignInGate onSignedIn={vi.fn()} />);
    const user = userEvent.setup();
    await stepOne(user);
    await stepTwo(user);
    expect(await screen.findByText('1/3')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('hết hiệu lực');
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });

  it('shows the wait in minutes when tried too often', async () => {
    serve(PENDING, {
      'POST /api/auth/setup/begin': () =>
        jsonResponse(429, { error: { code: 'rate_limited', message: 'x' } }, { 'Retry-After': '300' }),
    });
    render(<SignInGate onSignedIn={vi.fn()} />);
    await stepOne(userEvent.setup());
    expect(await screen.findByRole('alert')).toHaveTextContent('5 phút');
  });
  it('offers only the clouds the server has an app for', async () => {
    serve({ ...PENDING, clouds: ['google'] });
    const user = userEvent.setup();
    render(<SignInGate onSignedIn={vi.fn()} />);
    await user.click(await screen.findByRole('button', { name: 'Khôi phục từ bản sao lưu' }));
    expect(screen.getByRole('radio', { name: 'Google Drive' })).toBeChecked();
    expect(screen.queryByRole('radio', { name: 'OneDrive' })).not.toBeInTheDocument();
    expect(screen.getByRole('radio', { name: /^Thư mục sao lưu của máy chủ này/ })).toBeInTheDocument();
  });
  it('restores an earlier Eve from a backup before any account exists', async () => {
    const begin = vi.fn<Handler>(() =>
      jsonResponse(200, {
        session: 'S1',
        source: 'local',
        archives: [{ name: 'eve-backup-20261201T010000Z.tar.gz', size: 10, created: '2026-12-01T01:00:00Z' }],
      }),
    );
    const start = vi.fn<Handler>(() => jsonResponse(202, { restarting: true }));
    serve(PENDING, {
      'POST /api/auth/setup/restore/begin': begin,
      'POST /api/auth/setup/restore/S1/start': start,
    });
    const user = userEvent.setup();
    render(<SignInGate onSignedIn={vi.fn()} />);
    await user.click(await screen.findByRole('button', { name: 'Khôi phục từ bản sao lưu' }));
    await user.type(screen.getByLabelText(/^Mã thiết lập/), CODE);
    const recovery = new File(['{"format":"eve-recovery/1"}'], 'eve-tep-khoa-khoi-phuc-20261206.json', { type: 'application/json' });
    await user.upload(screen.getByLabelText(/^Tệp khoá khôi phục/), recovery);
    await user.click(screen.getByLabelText(/^Thư mục sao lưu của máy chủ này/));
    await user.click(screen.getByRole('button', { name: 'Tiếp tục' }));
    await waitFor(() => expect(begin).toHaveBeenCalled());
    const sent = begin.mock.calls[0]?.[0] as Record<string, unknown>;
    expect(sent.code).toBe(CODE);
    expect(sent.source).toBe('local');
    expect(atob(String(sent.recovery))).toBe('{"format":"eve-recovery/1"}');
    const go = await screen.findByRole('button', { name: 'Khôi phục' });
    expect(go).toBeDisabled();
    await user.click(screen.getByRole('radio', { name: /2026/ }));
    await user.click(go);
    expect(await screen.findByText(/đang khởi động lại với dữ liệu đã khôi phục/)).toBeInTheDocument();
    expect(start.mock.calls[0]?.[0]).toEqual({ code: CODE, name: 'eve-backup-20261201T010000Z.tar.gz', location: '' });
  });
});
