// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import { setTwoFactorOn } from '../../auth/twoFactor';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { CloudStatus, SignIn } from './api';
import { CloudBackup, RestoreBanner } from './CloudBackup';

const CLOUD: CloudStatus = {
  targets: [
    { provider: 'google', label: 'Google Drive', role: 'primary', available: true, connected: false, account: '', folder: '', link: '', connected_at: null, needs_login: false, encrypted: true },
    { provider: 'microsoft', label: 'OneDrive', role: 'standby', available: false, connected: false, account: '', folder: '', link: '', connected_at: null, needs_login: false, encrypted: true },
  ],
  encrypt: true,
  schedule: { enabled: false, time: '02:30' },
  next_run: null,
  key: { created: false, downloaded_at: null, confirmed: false, stale_brains: 0 },
  flows: [],
  restore_pending: null,
  restore_done: null,
};

const CODE = 'ABCDE-FGHJK-MNPQR-STUVW-XYZ23-45678';
const READY: CloudStatus = {
  ...CLOUD,
  key: { created: true, downloaded_at: 1, confirmed: true, stale_brains: 0 },
};
const FLOW: SignIn = {
  id: 'f1',
  provider: 'google',
  purpose: 'connect',
  user_code: 'WXYZ-1234',
  verification_url: 'https://www.google.com/device',
  qr: 'data:image/svg+xml;base64,PHN2Zy8+',
  expires_at: 0,
  status: 'pending',
  message: '',
  account: '',
  locations: [],
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({});
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
  setTwoFactorOn(true);
});

function sent(key: string): Record<string, unknown>[] {
  return api.fn.mock.calls
    .filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}` === key)
    .map(([, init]) => JSON.parse(String(init?.body ?? '{}')) as Record<string, unknown>);
}

describe('CloudBackup', () => {
  it('asks for the recovery file and its code before a cloud can be connected', async () => {
    const file = btoa(JSON.stringify({ format: 'eve-recovery/1', code: CODE }));
    api.queue('POST /api/backup/cloud/key/file', jsonResponse(200, { name: 'eve-tep-khoa-khoi-phuc-20261206.json', content: file }));
    api.queue('GET /api/backup/cloud', jsonResponse(200, { ...CLOUD, key: { ...CLOUD.key, created: true, downloaded_at: 5 } }));
    api.queue('POST /api/backup/cloud/key/confirm', jsonResponse(200, READY));
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    vi.stubGlobal('URL', { ...URL, createObjectURL: () => 'blob:x', revokeObjectURL: () => undefined });
    const onChange = vi.fn();
    const user = userEvent.setup();
    const { rerender } = render(<CloudBackup data={CLOUD} onChange={onChange} onRestarting={vi.fn()} />);

    // Not connectable yet; OneDrive has no app on this server, so it is not listed at all.
    expect(screen.getByRole('button', { name: 'Kết nối' })).toBeDisabled();
    expect(screen.queryByText('OneDrive')).not.toBeInTheDocument();
    expect(screen.queryByText(/chưa có ứng dụng/)).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Tải Tệp khoá khôi phục' }));
    const form = screen.getByRole('form');
    await user.type(within(form).getByLabelText('Mật khẩu hoặc PIN'), 'pw');
    await user.type(within(form).getByLabelText(/Mã xác thực/), '123456');
    await user.click(within(form).getByRole('button', { name: 'Tải Tệp khoá khôi phục' }));
    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    expect(sent('POST /api/backup/cloud/key/file')[0]).toEqual({ secret: 'pw', totp: '123456' });
    expect(await screen.findByText(new RegExp(CODE))).toBeInTheDocument();

    const downloaded = onChange.mock.calls.at(-1)?.[0] as CloudStatus;
    rerender(<CloudBackup data={downloaded} onChange={onChange} onRestarting={vi.fn()} />);
    await user.type(screen.getByLabelText(/^Nhập lại mã khôi phục/), CODE.toLowerCase());
    await user.click(screen.getByRole('button', { name: 'Xác nhận' }));
    expect(await screen.findByText(/Đã xác nhận mã/)).toBeInTheDocument();
    expect(sent('POST /api/backup/cloud/key/confirm')[0]).toEqual({ code: CODE });
    click.mockRestore();
  });

  it('asks for the password once when two-factor sign-in is off (QA1-10)', async () => {
    act(() => setTwoFactorOn(false));
    const user = userEvent.setup();
    api.queue('POST /api/backup/cloud/key/code', jsonResponse(200, { code: CODE }));
    render(<CloudBackup data={READY} onChange={vi.fn()} onRestarting={vi.fn()} />);
    await user.click(screen.getByRole('button', { name: 'Xem mã khôi phục' }));
    const form = screen.getByRole('form');
    expect(form).not.toHaveTextContent('6 số');
    expect(form.querySelectorAll('input')).toHaveLength(1);
    await user.type(within(form).getByLabelText('Mật khẩu hoặc mã PIN'), 'pw');
    await user.click(within(form).getByRole('button', { name: 'Xem mã khôi phục' }));
    expect(await screen.findByText(CODE)).toBeInTheDocument();
    expect(sent('POST /api/backup/cloud/key/code')[0]).toEqual({ secret: 'pw', totp: 'pw' });
  });

  it('takes the Google Client ID and secret on the screen, with the password, and never shows the secret', async () => {
    const noApp: CloudStatus = {
      ...CLOUD,
      targets: [{ ...(CLOUD.targets[0] as CloudStatus['targets'][number]), available: false, client_source: '' }],
    };
    const saved: CloudStatus = {
      ...CLOUD,
      targets: [
        { ...(CLOUD.targets[0] as CloudStatus['targets'][number]), client_source: 'ui', client_id: '123.apps.googleusercontent.com' },
      ],
    };
    api.queue('PUT /api/backup/cloud/google/client', jsonResponse(200, saved));
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<CloudBackup data={noApp} onChange={onChange} onRestarting={vi.fn()} />);
    expect(screen.getByText(/Chưa có ứng dụng Google Drive/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Nhập Client ID và Client secret/ }));
    expect(screen.getByText(/TVs and Limited Input devices/)).toBeInTheDocument();
    const form = screen.getByRole('form');
    const save = within(form).getByRole('button', { name: 'Lưu' });
    expect(save).toBeDisabled();
    await user.type(within(form).getByLabelText('Client ID'), '123.apps.googleusercontent.com');
    const secret = within(form).getByLabelText('Client secret');
    expect(secret).toHaveAttribute('type', 'password');
    await user.type(secret, 'GOCSPX-abc');
    await user.type(within(form).getByLabelText('Mật khẩu hoặc mã PIN'), 'pw');
    await user.click(save);
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(saved));
    expect(sent('PUT /api/backup/cloud/google/client')[0]).toEqual({
      client_id: '123.apps.googleusercontent.com',
      client_secret: 'GOCSPX-abc',
      secret: 'pw',
    });
  });

  it('connects Google Drive with a TOTP code, a link and a short code', async () => {
    api.queue('POST /api/backup/cloud/google/connect', jsonResponse(200, FLOW));
    api.queue('GET /api/backup/cloud/flows/f1', jsonResponse(200, { ...FLOW, status: 'done', account: 'me@example.com' }));
    api.queue('GET /api/backup/cloud', jsonResponse(200, READY));
    const user = userEvent.setup();
    render(<CloudBackup data={READY} onChange={vi.fn()} onRestarting={vi.fn()} />);
    const folder = screen.getByLabelText(/^Tên thư mục trên Google Drive/);
    await user.clear(folder);
    await user.type(folder, 'Sao lưu nhà');
    await user.click(screen.getByRole('button', { name: 'Kết nối' }));
    const form = screen.getByRole('form');
    await user.type(within(form).getByLabelText(/Mã xác thực/), '654321');
    await user.click(within(form).getByRole('button', { name: 'Kết nối' }));
    expect(await screen.findByText('WXYZ-1234')).toBeInTheDocument();
    expect(sent('POST /api/backup/cloud/google/connect')[0]).toEqual({ totp: '654321', folder: 'Sao lưu nhà' });
    expect(await screen.findByText('Đã kết nối Google Drive.', {}, { timeout: 4000 })).toBeInTheDocument();
  });

  it('turns encryption off only with the risk box ticked and a TOTP code', async () => {
    api.queue('POST /api/backup/cloud/encrypt', jsonResponse(200, { ...READY, encrypt: false }));
    const onChange = vi.fn();
    const user = userEvent.setup();
    render(<CloudBackup data={READY} onChange={onChange} onRestarting={vi.fn()} />);
    await user.click(screen.getByRole('button', { name: 'Tắt mã hoá' }));
    const form = screen.getByRole('form');
    await user.type(within(form).getByLabelText(/Mã xác thực/), '111222');
    const go = within(form).getByRole('button', { name: 'Tắt mã hoá' });
    expect(go).toBeDisabled();
    await user.click(within(form).getByRole('checkbox'));
    await user.click(go);
    await waitFor(() => expect(onChange).toHaveBeenCalled());
    expect(sent('POST /api/backup/cloud/encrypt')[0]).toEqual({ on: false, totp: '111222', accept_risk: true });
  });

  it('lists the copies in a connected cloud and restores one with a TOTP code', async () => {
    const connected: CloudStatus = {
      ...READY,
      targets: [{ ...(READY.targets[0] as CloudStatus['targets'][number]), connected: true, account: 'me@example.com', folder: 'Eve Brain Backup', link: 'https://drive.google.com/drive/folders/X' }],
    };
    api.queue(
      'GET /api/backup/cloud/google/archives',
      jsonResponse(200, { archives: [{ name: 'eve-backup-20261201T010000Z.tar.gz', size: 2048, created: '2026-12-01T01:00:00Z' }] }),
    );
    api.queue('POST /api/backup/restore', jsonResponse(202, { restarting: true }));
    const onRestarting = vi.fn();
    const user = userEvent.setup();
    render(<CloudBackup data={connected} onChange={vi.fn()} onRestarting={onRestarting} />);
    expect(screen.getByRole('link', { name: /Mở thư mục/ })).toHaveAttribute('href', 'https://drive.google.com/drive/folders/X');
    await user.click(screen.getByRole('button', { name: 'Xem bản trên đám mây' }));
    await user.click(await screen.findByRole('button', { name: /Khôi phục bản/ }));
    const form = screen.getByRole('form');
    expect(within(form).getByText(/giữ lại để quay lại/)).toBeInTheDocument();
    await user.type(within(form).getByLabelText(/Mã xác thực/), '333444');
    await user.click(within(form).getByRole('button', { name: 'Khôi phục và khởi động lại' }));
    await waitFor(() => expect(onRestarting).toHaveBeenCalled());
    expect(sent('POST /api/backup/restore')[0]).toEqual({
      source: 'google',
      name: 'eve-backup-20261201T010000Z.tar.gz',
      totp: '333444',
    });
  });

  it('offers to go back after a restore', async () => {
    api.queue('POST /api/backup/restore/undo', jsonResponse(202, { restarting: true }));
    const onRestarting = vi.fn();
    const user = userEvent.setup();
    const done = {
      stamp: 's',
      archive: 'eve-backup-20261201T010000Z.tar.gz',
      keys: false,
      brains: 1,
      actor: 'chu',
      source: 'local',
      at: new Date().toISOString(),
    };
    render(<RestoreBanner data={{ ...READY, restore_done: done }} onRestarting={onRestarting} />);
    expect(screen.getByText(/Đã khôi phục bản eve-backup-20261201T010000Z.tar.gz/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Quay lại dữ liệu trước khi khôi phục' }));
    const form = screen.getByRole('form');
    await user.type(within(form).getByLabelText(/Mã xác thực/), '555666');
    await user.click(within(form).getByRole('button', { name: 'Quay lại dữ liệu trước khi khôi phục' }));
    await waitFor(() => expect(onRestarting).toHaveBeenCalled());
  });

  it('hides a cloud without an app, but keeps a connected one and shows OneDrive once it has an app', () => {
    const [google, onedrive] = READY.targets;
    if (!google || !onedrive) throw new Error('fixture');
    const only = (microsoft: Partial<typeof onedrive>): CloudStatus => ({
      ...READY,
      targets: [google, { ...onedrive, ...microsoft }],
    });
    const { rerender } = render(<CloudBackup data={only({})} onChange={vi.fn()} onRestarting={vi.fn()} />);
    expect(screen.queryByText('OneDrive')).not.toBeInTheDocument();
    expect(screen.getByText(/Đăng nhập đám mây bằng link/)).toBeInTheDocument();
    rerender(
      <CloudBackup data={only({ connected: true, account: 'a@b.c' })} onChange={vi.fn()} onRestarting={vi.fn()} />,
    );
    expect(screen.getByText('OneDrive')).toBeInTheDocument();
    rerender(<CloudBackup data={only({ available: true })} onChange={vi.fn()} onRestarting={vi.fn()} />);
    expect(screen.getByText('OneDrive')).toBeInTheDocument();
  });
});
