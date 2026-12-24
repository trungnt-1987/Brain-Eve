// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import { setTwoFactorOn } from '../../auth/twoFactor';
import { TotpPrompt } from '../../components/TotpPrompt';
import i18n from '../../i18n';
import { answerConfirm, jsonResponse, routedFetch, SESSION } from '../../test-utils';
import { Sheet } from '../../ui/Sheet';
import { TwoFactorSection } from './TwoFactorSection';

const CODES = ['ABCD-EFGH-JKMN', 'PQRS-TUVW-XYZ2'];
let fetchMock: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  fetchMock = routedFetch({
    'POST /api/auth/2fa/start': () =>
      jsonResponse(200, { secret: 'JBSWY3DPEHPK3PXP', uri: 'otpauth://totp/Eve:trung', qr: 'data:image/svg+xml;base64,PHN2Zy8+' }),
    'POST /api/auth/2fa/enable': () => jsonResponse(200, { ...SESSION, two_factor: true, recovery_left: 2, recovery_codes: CODES }),
    'POST /api/auth/2fa/disable': () => jsonResponse(200, { ...SESSION, two_factor: false, recovery_left: 0 }),
    'POST /api/auth/2fa/recovery': () =>
      jsonResponse(200, { ...SESSION, two_factor: false, recovery_left: 2, recovery_codes: CODES }),
  });
  vi.stubGlobal('fetch', fetchMock.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setTwoFactorOn(true);
});

function bodyOf(path: string): unknown {
  const call = fetchMock.fn.mock.calls.find(([url]) => String(url).endsWith(path));
  return JSON.parse(String(call?.[1]?.body));
}

describe('TwoFactorSection', () => {
  it('turns two-factor on with the password, the QR code and one code, then shows the codes once', async () => {
    const onSessionChange = vi.fn();
    render(<TwoFactorSection session={{ ...SESSION, two_factor: false }} onSessionChange={onSessionChange} />);
    const user = userEvent.setup();
    expect(screen.getByText('Chưa bật.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Bật xác thực 2 lớp' }));
    await user.type(screen.getByLabelText('Mật khẩu (xác nhận là chính bạn)'), 'correct horse battery');
    await user.click(screen.getByRole('button', { name: 'Tiếp tục' }));
    expect(await screen.findByRole('img', { name: 'Mã QR để thêm Eve vào ứng dụng xác thực' })).toBeInTheDocument();
    expect(bodyOf('/api/auth/2fa/start')).toEqual({ password: 'correct horse battery' });
    await user.type(screen.getByLabelText('Mã 6 số đang hiện trong ứng dụng'), '123456');
    await user.click(screen.getByRole('button', { name: 'Xác nhận và bật' }));
    expect(await screen.findByText('ABCD-EFGH-JKMN')).toBeInTheDocument();
    expect(onSessionChange).toHaveBeenCalledWith(expect.objectContaining({ two_factor: true }));
    await user.click(screen.getByRole('button', { name: 'Tôi đã lưu xong' }));
    expect(screen.queryByText('ABCD-EFGH-JKMN')).not.toBeInTheDocument();
  });

  it('in a sheet, asks before the codes that are shown once are closed', async () => {
    const close = vi.fn();
    render(
      <Sheet title="Xác thực 2 lớp" onClose={close}>
        <TwoFactorSection session={{ ...SESSION, two_factor: false }} onSessionChange={vi.fn()} />
      </Sheet>,
    );
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Bật xác thực 2 lớp' }));
    await user.type(screen.getByLabelText('Mật khẩu (xác nhận là chính bạn)'), 'correct horse battery');
    await user.click(screen.getByRole('button', { name: 'Tiếp tục' }));
    await user.type(await screen.findByLabelText('Mã 6 số đang hiện trong ứng dụng'), '123456');
    await user.click(screen.getByRole('button', { name: 'Xác nhận và bật' }));
    await screen.findByText('ABCD-EFGH-JKMN');
    const ask = answerConfirm(false);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(ask).toHaveBeenCalledOnce());
    expect(close).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Tôi đã lưu xong' }));
    await user.keyboard('{Escape}');
    await waitFor(() => expect(close).toHaveBeenCalledOnce());
    expect(ask).toHaveBeenCalledOnce();
  });

  it('turns two-factor off with the password and a recovery code', async () => {
    const onSessionChange = vi.fn();
    render(<TwoFactorSection session={{ ...SESSION, two_factor: true, recovery_left: 2 }} onSessionChange={onSessionChange} />);
    const user = userEvent.setup();
    expect(screen.getByText(/Còn 2 mã khôi phục\. Sắp hết/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Tắt xác thực 2 lớp' }));
    await user.type(screen.getByLabelText('Mật khẩu (xác nhận là chính bạn)'), 'correct horse battery');
    await user.type(screen.getByLabelText('Mã 6 số đang hiện, hoặc một mã khôi phục'), 'abcd-efgh-jkmn');
    await user.click(screen.getByRole('button', { name: 'Tắt xác thực 2 lớp' }));
    expect(await screen.findByText('Đã tắt xác thực 2 lớp.')).toBeInTheDocument();
    expect(bodyOf('/api/auth/2fa/disable')).toEqual({ password: 'correct horse battery', totp: 'abcd-efgh-jkmn' });
  });
});

describe('recovery codes with two-factor off', () => {
  it('says there are none yet and makes a set with the password alone (they reset a forgotten password)', async () => {
    const onSessionChange = vi.fn();
    render(<TwoFactorSection session={{ ...SESSION, two_factor: false, recovery_left: 0 }} onSessionChange={onSessionChange} />);
    const user = userEvent.setup();
    expect(screen.getByText(/Chưa có mã khôi phục/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Bật xác thực 2 lớp' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Tạo bộ mã khôi phục mới' }));
    await user.type(screen.getByLabelText('Mật khẩu (xác nhận là chính bạn)'), 'correct horse battery');
    await user.click(screen.getByRole('button', { name: 'Tiếp tục' }));
    expect(await screen.findByText('ABCD-EFGH-JKMN')).toBeInTheDocument();
    expect(bodyOf('/api/auth/2fa/recovery')).toEqual({ password: 'correct horse battery' });
  });

  it('shows the codes left after two-factor was turned off', () => {
    render(<TwoFactorSection session={{ ...SESSION, two_factor: false, recovery_left: 9 }} onSessionChange={vi.fn()} />);
    expect(screen.getByText(/Còn 9 mã khôi phục\./)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Tắt xác thực 2 lớp' })).toBeNull();
  });
});

describe('TotpPrompt without two-factor', () => {
  it('asks for the password or PIN in place of the 6-digit code', async () => {
    act(() => setTwoFactorOn(false));
    const onConfirm = vi.fn();
    render(<TotpPrompt title="Xoá" confirmLabel="Xác nhận" onConfirm={onConfirm} onCancel={vi.fn()} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Mật khẩu hoặc mã PIN'), 'correct horse battery');
    await user.click(screen.getByRole('button', { name: 'Xác nhận' }));
    expect(onConfirm).toHaveBeenCalledWith('correct horse battery');
  });
});
