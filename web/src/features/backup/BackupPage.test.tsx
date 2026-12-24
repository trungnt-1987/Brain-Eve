// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { BackupStatus, CloudStatus } from './api';
import { BackupPage, size } from './BackupPage';

const IDLE: BackupStatus = {
  schedule: '02:30',
  timezone: 'Asia/Ho_Chi_Minh',
  next_run: '2026-11-27T02:30:00+07:00',
  keep: 14,
  remote_keep_days: 90,
  last_backup: { at: '2026-11-26T02:31:00Z', ok: true, file: 'eve-backup-20261126T023100Z.tar.gz', size: 4_100_000, actor: 'cli' },
  stale: false,
  last_restore_test: null,
  archives: [
    { name: 'eve-backup-20261126T023100Z.tar.gz', size: 4_100_000, created: '2026-11-26T02:31:00Z', restore_test: true },
    { name: 'eve-backup-20261125T023100Z.tar.gz', size: 4_000_000, created: '2026-11-25T02:31:00Z', restore_test: null },
  ],
  targets: [
    { role: 'primary', remote: 'gdrive-crypt:eve', provider: 'google_drive', last_push: { at: '2026-11-26T02:33:00Z', ok: true, message: 'copied and checked' } },
    { role: 'standby', remote: 'od-crypt:eve', provider: 'onedrive', last_push: { at: '2026-11-26T02:34:00Z', ok: false, message: 'copy failed' } },
  ],
  rclone_config: true,
  synology: 'in_development',
  running: null,
  last_jobs: {},
  wait_seconds: { backup: 0, restore_test: 0 },
};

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

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/backup': () => jsonResponse(200, IDLE),
    'GET /api/backup/cloud': () => jsonResponse(200, CLOUD),
    'POST /api/backup/archives/eve-backup-20261126T023100Z.tar.gz/download': () =>
      jsonResponse(200, { url: '/api/backup/download/tok', expires_in: 60 }),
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

describe('BackupPage', () => {
  it('shows status, both cloud targets, Synology in development and the archives', async () => {
    render(<BackupPage />);
    expect(await screen.findByText('Lần sao lưu gần nhất')).toBeInTheDocument();
    expect(screen.getByText(/giữ 14 bản trên máy chủ/)).toBeInTheDocument();
    const cloud = (await screen.findByRole('heading', { name: 'Sao lưu lên đám mây' })).closest('section') as HTMLElement;
    expect(within(cloud).getByText('Đang phát triển')).toBeInTheDocument();
    const targets = screen.getByRole('heading', { name: 'Đích rclone tự cấu hình' }).closest('section') as HTMLElement;
    expect(within(targets).getByText('Chính')).toBeInTheDocument();
    expect(within(targets).getByText('Google Drive')).toBeInTheDocument();
    expect(within(targets).getByText('Dự phòng')).toBeInTheDocument();
    expect(within(targets).getByText('OneDrive')).toBeInTheDocument();
    expect(within(targets).getByText(/copy failed/)).toBeInTheDocument();
    const table = screen.getByRole('table');
    const rows = within(table).getAllByRole('row');
    expect(rows).toHaveLength(3);
    expect(within(rows[1] as HTMLElement).getByText('Đạt')).toBeInTheDocument();
    expect(within(rows[2] as HTMLElement).getByText('Chưa kiểm tra')).toBeInTheDocument();
    expect(screen.queryByText(/trong 26 giờ qua/)).toBeNull();
    // Where old backups go: pruned after every backup, down to EVE_BACKUP_KEEP (M12).
    expect(screen.getByText(/giữ tối đa 14 bản/)).toBeInTheDocument();
  });

  it('hides the rclone section without hand-set targets and warns when backups stopped', async () => {
    api.queue('GET /api/backup', jsonResponse(200, { ...IDLE, targets: [], stale: true, archives: [] }));
    render(<BackupPage />);
    expect(await screen.findByText(/Chưa có bản sao lưu mới trong 26 giờ qua/)).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Đích rclone tự cấu hình' })).toBeNull();
    expect(screen.getByText(/lần chạy trước đã bị lỡ/)).toBeInTheDocument();
    expect(screen.getByText(/Chưa có bản sao lưu nào/)).toBeInTheDocument();
  });

  it('promises no next run when backups are made by hand (no schedule, no host timer)', async () => {
    api.queue('GET /api/backup', jsonResponse(200, { ...IDLE, targets: [], stale: true, timer_seen: false }));
    render(<BackupPage />);
    expect(await screen.findByText('Chưa bật')).toBeInTheDocument();
    expect(screen.getByText(/Bật Lịch sao lưu tự động bên dưới, hoặc bấm Sao lưu ngay/)).toBeInTheDocument();
    expect(screen.queryByText(/eve-backup.timer/)).toBeNull();
    expect(screen.queryByText(/systemctl/)).toBeNull();
    // No warning for backups by hand: turning on the schedule is the owner's choice.
    expect(screen.queryByText(/Chưa có bản sao lưu mới trong 26 giờ qua/)).toBeNull();
  });

  it('starts a backup, follows it in the background and says when it is done', async () => {
    const job = { kind: 'backup' as const, actor: 'trung', started_at: '2026-11-26T10:00:00Z', finished_at: null, ok: null, summary: '' };
    const running = {
      ...IDLE,
      running: job,
      wait_seconds: { backup: 600, restore_test: 0 },
    } as BackupStatus;
    const done = {
      ...IDLE,
      last_jobs: { backup: { ...job, finished_at: '2026-11-26T10:00:20Z', ok: true, summary: 'eve-backup-x.tar.gz' } },
      wait_seconds: { backup: 580, restore_test: 0 },
    } as BackupStatus;
    api.queue('POST /api/backup/jobs/backup', jsonResponse(202, running));
    api.queue('GET /api/backup', jsonResponse(200, IDLE));
    api.queue('GET /api/backup', jsonResponse(200, done));
    const user = userEvent.setup();
    render(<BackupPage />);
    await user.click(await screen.findByRole('button', { name: 'Sao lưu ngay' }));
    expect(await screen.findByText('Đang sao lưu…')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Kiểm tra khôi phục' })).toBeDisabled();
    expect(await screen.findByText('Sao lưu xong: eve-backup-x.tar.gz', {}, { timeout: 4000 })).toBeInTheDocument();
    const polls = calls('GET /api/backup');
    expect(polls.length).toBeGreaterThanOrEqual(2);
    expect((polls.at(-1)?.[1]?.headers as Record<string, string>)['X-Eve-Background']).toBe('1');
    expect(screen.getByRole('button', { name: 'Sao lưu ngay' })).toBeDisabled();
    expect(screen.getByText('Bấm lại sau 10 phút')).toBeInTheDocument();
  }, 8000);

  it('shows the busy message when another job holds the lock', async () => {
    api.queue(
      'POST /api/backup/jobs/restore_test',
      jsonResponse(409, { error: { code: 'backup_busy', message: 'another backup job is running' } }),
    );
    const user = userEvent.setup();
    render(<BackupPage />);
    await user.click(await screen.findByRole('button', { name: 'Kiểm tra khôi phục' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/Đang có một việc sao lưu khác chạy/);
  });

  it('downloads an archive after a confirm (no code since M12), with a warning that it is not encrypted', async () => {
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    const user = userEvent.setup();
    render(<BackupPage />);
    const rows = await screen.findAllByRole('row');
    await user.click(within(rows[1] as HTMLElement).getByRole('button', { name: /Tải về bản/ }));
    expect(calls('POST /api/backup/archives/eve-backup-20261126T023100Z.tar.gz/download')).toHaveLength(0);
    const form = screen.getByRole('form', { name: 'Xác nhận' });
    expect(within(form).getByText(/chưa mã hoá/)).toBeInTheDocument();
    expect(within(form).queryByLabelText(/Mã xác thực/)).toBeNull();
    await act(async () => {
      await user.click(within(form).getByRole('button', { name: 'Tải về' }));
    });
    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    const sent = calls('POST /api/backup/archives/eve-backup-20261126T023100Z.tar.gz/download')[0]?.[1];
    expect(JSON.parse(String(sent?.body))).toEqual({});
    expect(screen.getByText(/chỉ dùng được một lần trong 60 giây/)).toBeInTheDocument();
    expect(screen.queryByRole('form', { name: 'Xác nhận' })).toBeNull();
    click.mockRestore();
  });

  it('formats sizes', () => {
    expect(size(512)).toBe('512 B');
    expect(size(4_100_000)).toBe('3.9 MB');
    expect(size(3 * 1024 ** 3)).toBe('3.00 GB');
  });
});

describe('Sao lưu on a phone (v0.1.29)', () => {
  it('says in words that the last backup failed, not only in red', async () => {
    asPhone();
    api.queue('GET /api/backup', jsonResponse(200, { ...IDLE, last_backup: { ...IDLE.last_backup, ok: false } }));
    render(
      <MemoryRouter>
        <PhoneScreen title="Sao lưu">
          <BackupPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const row = (await screen.findByText('Lần sao lưu gần nhất')).closest('li') as HTMLElement;
    expect(within(row).getByText(/^Lỗi · /)).toHaveClass('err');
    const test = screen.getByText('Kiểm tra khôi phục gần nhất').closest('li') as HTMLElement;
    expect(within(test).getByText('Chưa có')).not.toHaveClass('err');
  });
});
