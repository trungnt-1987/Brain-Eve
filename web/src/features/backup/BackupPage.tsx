// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Backup screen (M11 EVE-106, round 6 E1-E3, owner decision 26/11):
// - status of the last backup, the next run and the last restore test;
// - "Back up now" and "Restore test" (one job at a time, each once per 10 minutes, no TOTP);
// - cloud targets: a primary and a standby (Google Drive, OneDrive); Synology "in development";
// - the archives on the server, each downloadable after a confirm (no code since M12).
// Schedule and retention are only shown (E2).
// v0.0.3 Đợt 2, 2E: one-click cloud backup (CloudBackup.tsx) with its own daily time, restoring
// any archive from this screen (the current data is kept to go back to), and two-way sync of
// every Brain with a private GitHub repository. Targets set by hand in rclone.conf
// (EVE_BACKUP_*_REMOTE) still show, in their own section, only when there are some.
import { Archive as ArchiveIcon, Cloud, Download, GitBranch, RotateCcw, ShieldCheck } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { TotpPrompt } from '../../components/TotpPrompt';
import { PageNote } from '../../shell/phone/PhoneBar';
import { type Column, DataTable } from '../../ui/DataTable';
import { formatDateTime } from '../../ui/datetime';
import { PhoneFold, PhoneItem, PhoneWarn } from '../../ui/phoneKit';
import { Said, Sheet } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { type Archive, type BackupStatus, getBackup, type JobKind, offerDownload, startJob } from './api';
import { CloudBackup, RestoreBanner, RestorePrompt, useCloudStatus, useRestarting } from './CloudBackup';
import { GitHubSync } from './GitHubSync';
import './backup.css';
import './i18n';

const POLL_MS = 3000;

// Date format and time zone as the owner chose in Settings (Hiển thị).
const when = (value: string): string => formatDateTime(value);

export function size(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

function errorText(err: unknown, t: (k: string) => string): string {
  if (err instanceof ApiError) {
    if (err.code === 'wrong_code') return t('totp.wrong');
    if (err.code === 'wrong_secret') return t('totp.wrongSecret');
    if (err.code === 'account_locked') return t('totp.locked');
    if (err.code === 'backup_busy') return t('backup.busy');
    return err.message;
  }
  return t('backup.failed');
}

export function BackupPage() {
  const { t } = useTranslation();
  const [data, setData] = useState<BackupStatus | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [error, setError] = useKeptNote<string | null>('backup.asking.error', null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useKept<string | null>('backup.asking', null);
  const [askError, setAskError] = useKeptNote<string | null>('backup.asking.askError', null);
  const phone = usePhone();
  const seen = useRef<string | null>(null);
  const [cloud, setCloud, cloudFailed] = useCloudStatus();
  const [restarting, restartSlow, startRestarting] = useRestarting();
  const [restoring, setRestoring] = useKept<string | null>('backup.restoring', null);

  const load = useCallback(async (background = false) => {
    try {
      const next = await getBackup(background);
      setData(next);
      setLoadError(false);
    } catch {
      setLoadError(true);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  // While a job runs, ask again every few seconds (background: it is not the owner acting).
  const running = data?.running ?? null;
  useEffect(() => {
    if (!running) return undefined;
    const timer = window.setInterval(() => void load(true), POLL_MS);
    return () => window.clearInterval(timer);
  }, [running, load]);

  // Announce a job's end once, when it is newer than what this page already showed.
  useEffect(() => {
    if (!data) return;
    const jobs = Object.values(data.last_jobs).filter((j) => j?.finished_at);
    const newest = jobs.sort((a, b) => String(b?.finished_at).localeCompare(String(a?.finished_at)))[0];
    if (!newest?.finished_at) {
      if (seen.current === null) seen.current = '';
      return;
    }
    if (seen.current === null) {
      seen.current = newest.finished_at;
      return;
    }
    if (newest.finished_at === seen.current) return;
    seen.current = newest.finished_at;
    const key = newest.ok ? `backup.done.${newest.kind}` : `backup.fail.${newest.kind}`;
    if (newest.ok) {
      setNotice(t(key, { summary: newest.summary }));
      setError(null);
    } else {
      setError(t(key, { summary: newest.summary }));
      setNotice(null);
    }
  }, [data, t, setError]);

  async function run(kind: JobKind) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      if (seen.current === null) seen.current = '';
      setData(await startJob(kind));
    } catch (err) {
      setError(errorText(err, t));
      void load();
    } finally {
      setBusy(false);
    }
  }

  async function download(name: string) {
    setBusy(true);
    setAskError(null);
    try {
      const offer = await offerDownload(name);
      setAsking(null);
      setNotice(t('backup.downloadStarted'));
      const link = document.createElement('a');
      link.href = offer.url;
      // Saved as a file: an expired link never replaces the app with an error page.
      link.download = name;
      link.rel = 'noopener';
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (err) {
      setAskError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  if (restarting) {
    return (
      <section className="page backup-page">
        <p className="bk-running" role="status">
          <RotateCcw aria-hidden="true" className="bk-spin" /> {t('cloud.restarting')}
        </p>
        {restartSlow && (
          <p className="error" role="alert">
            {restartSlow}
          </p>
        )}
      </section>
    );
  }

  if (!data) {
    return (
      <section className="page backup-page">
        {loadError ? <p className="error">{t('backup.loadFailed')}</p> : <p className="muted">…</p>}
      </section>
    );
  }

  const last = data.last_backup;
  // The daily time Eve runs by itself (2E, D1) wins over eve-backup.timer when it is on.
  const inServer = Boolean(cloud?.schedule.enabled && cloud.next_run);
  // No schedule in Eve and no sign of the host timer: backups are by hand, so promise no next
  // run and do not send the owner to systemctl (v0.0.3 release check).
  const manual = !inServer && data.timer_seen === false;
  const test = data.last_restore_test;
  const waitMin = (kind: JobKind) => Math.ceil((data.wait_seconds[kind] ?? 0) / 60);
  const button = (kind: JobKind, label: string, Icon: typeof ArchiveIcon) => {
    const wait = waitMin(kind);
    return (
      <div className="bk-run">
        <button
          type="button"
          className={kind === 'backup' ? undefined : 'secondary'}
          disabled={busy || running !== null || wait > 0}
          onClick={() => void run(kind)}
        >
          <Icon aria-hidden="true" /> {label}
        </button>
        {wait > 0 && running === null && <small className="muted">{t('backup.wait', { min: wait })}</small>}
      </div>
    );
  };

  const archiveColumns: Column<Archive>[] = [
    { id: 'time', header: t('backup.col.time'), sort: (item) => item.created, cell: (item) => when(item.created) },
    { id: 'size', header: t('backup.col.size'), align: 'end', width: '120px', firstDir: 'desc', sort: (item) => item.size, cell: (item) => size(item.size) },
    {
      id: 'test',
      header: t('backup.col.test'),
      width: '150px',
      secondary: true,
      cell: (item) =>
        item.restore_test === null ? (
          <span className="muted">{t('backup.untested')}</span>
        ) : (
          <span className={`sbadge ${item.restore_test ? 'ok' : 'danger'}`}>{item.restore_test ? t('backup.ok') : t('backup.bad')}</span>
        ),
    },
    {
      id: 'actions',
      header: t('backup.col.actions'),
      align: 'end',
      width: '230px',
      cell: (item) => {
        const time = when(item.created);
        return (
          <span className="ibtn-row">
            <button
              type="button"
              className="secondary btn-sm"
              disabled={busy}
              aria-label={t('cloud.restoreOf', { time })}
              onClick={() => setRestoring(item.name)}
            >
              <RotateCcw aria-hidden="true" /> <span className="bk-dl-text">{t('cloud.restore')}</span>
            </button>
            <button
              type="button"
              className="secondary btn-sm"
              disabled={busy}
              aria-label={t('backup.downloadOf', { time })}
              onClick={() => {
                setAsking(item.name);
                setAskError(null);
              }}
            >
              <Download aria-hidden="true" /> <span className="bk-dl-text">{t('backup.download')}</span>
            </button>
          </span>
        );
      },
    },
  ];

  const targets = (
    <section className="panel bk-targets">
      <h3>{t('backup.targets')}</h3>
      <p className="muted">{t('backup.targetsHelp')}</p>
      {!data.rclone_config && <p className="note-warn">{t('backup.noConfig')}</p>}
      <ul className="bk-list">
        {data.targets.map((target) => (
          <li key={target.remote} className="bk-target">
            <Cloud aria-hidden="true" />
            <div className="bk-target-main">
              <div className="bk-target-name">
                <span className={`sbadge ${target.role === 'primary' ? 'brand' : 'plain'}`}>{t(`backup.role.${target.role}`)}</span>
                <strong>{t(`backup.provider.${target.provider}`)}</strong>
                <code>{target.remote}</code>
              </div>
              <small className={target.last_push && !target.last_push.ok ? 'error' : 'muted'}>
                {target.last_push
                  ? target.last_push.ok
                    ? t('backup.pushOk', { at: when(target.last_push.at) })
                    : t('backup.pushBad', {
                        at: when(target.last_push.at),
                        message: target.last_push.message,
                      })
                  : t('backup.pushNever')}
              </small>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
  const prompts = (
    <>
      {asking && (
        <TotpPrompt
          mode="none"
          title={t('backup.downloadAsk', {
            time: when(data.archives.find((a) => a.name === asking)?.created ?? ''),
          })}
          help={t('backup.downloadWarn')}
          confirmLabel={t('backup.download')}
          busy={busy}
          error={askError}
          onConfirm={() => void download(asking)}
          onCancel={() => setAsking(null)}
        />
      )}
      {restoring && (
        <RestorePrompt
          source="local"
          name={restoring}
          time={when(data.archives.find((a) => a.name === restoring)?.created ?? '')}
          onStarted={startRestarting}
          onCancel={() => setRestoring(null)}
        />
      )}
    </>
  );
  if (phone) {
    // Phone (v0.1.29): the two actions, three facts, then one row per matter.
    const fact = (label: string, value: string, tone?: string) => (
      <PhoneItem title={label} right={<span className={`ph-val${tone ? ` ${tone}` : ''}`}>{value}</span>} />
    );
    // The day of the last one, and in words when it failed: red alone reads like a date.
    const outcome = (event?: { at: string; ok: boolean } | null): [string, string?] =>
      !event ? [t('backup.never')] : event.ok ? [when(event.at)] : [`${t('backup.bad')} · ${when(event.at)}`, 'err'];
    const next = inServer ? when(cloud?.next_run ?? '') : manual ? t('backup.nextOff') : when(data.next_run);
    return (
      <section className="page backup-page">
        <PageNote text={`${t('backup.help', { time: data.schedule, keep: data.keep, days: data.remote_keep_days })} ${t('backup.runHelp')}`}>
          {null}
        </PageNote>
        {cloud && <RestoreBanner data={cloud} onRestarting={startRestarting} />}
        {data.stale && !manual && (
          <PhoneWarn text={t('backup.phone.stale')}>{t(inServer ? 'backup.staleInServer' : 'backup.stale')}</PhoneWarn>
        )}
        <div className="ph-row bk-actions">
          {button('backup', t('backup.run'), ArchiveIcon)}
          {button('restore_test', t('backup.runTest'), ShieldCheck)}
        </div>
        {running && (
          <p className="bk-running ph-pad" role="status">
            <RotateCcw aria-hidden="true" className="bk-spin" /> {t(`backup.running.${running.kind}`)}
          </p>
        )}
        {notice && (
          <Said>
            <p className="bk-notice ph-pad" role="status">
              {notice}
            </p>
          </Said>
        )}
        {error && (
          <Said>
            <p className="error ph-pad" role="alert">
              {error}
            </p>
          </Said>
        )}
        <ul className="ph-list">
          {fact(t('backup.last'), ...outcome(last))}
          {fact(t('backup.next'), next)}
          {fact(t('backup.test'), ...outcome(test))}
        </ul>
        {cloud ? (
          <CloudBackup data={cloud} onChange={setCloud} onRestarting={startRestarting} />
        ) : (
          cloudFailed && <p className="error ph-pad">{t('cloud.loadFailed')}</p>
        )}
        <ul className="ph-list">
          {data.targets.length > 0 && (
            <PhoneFold icon={Cloud} title={t('backup.targets')} value={data.targets.length}>
              {targets}
            </PhoneFold>
          )}
          <PhoneFold icon={GitBranch} title={t('ghsync.title')}>
            <GitHubSync />
          </PhoneFold>
        </ul>
        <PageNote text={`${t('backup.keepLine', { count: data.archives.length, keep: data.keep })} ${t('backup.restoreNote')}`}>{null}</PageNote>
        <h3 className="ph-h">{t('backup.archives')}</h3>
        {data.archives.length === 0 ? (
          <p className="ph-empty">{t('backup.archivesEmpty')}</p>
        ) : (
          <ul className="ph-list">
            {[...data.archives]
              .sort((x, y) => y.created.localeCompare(x.created))
              .map((item) => {
                const time = when(item.created);
                return (
                  <PhoneItem
                    key={item.name}
                    icon={ArchiveIcon}
                    title={time}
                    sub={`${size(item.size)} · ${t(item.restore_test === null ? 'backup.untested' : item.restore_test ? 'backup.ok' : 'backup.bad')}`}
                    menuName={time}
                    menu={[
                      { icon: RotateCcw, label: t('cloud.restore'), disabled: busy, onSelect: () => setRestoring(item.name) },
                      {
                        icon: Download,
                        label: t('backup.download'),
                        disabled: busy,
                        onSelect: () => {
                          setAsking(item.name);
                          setAskError(null);
                        },
                      },
                    ]}
                  />
                );
              })}
          </ul>
        )}
        {(asking || restoring) && (
          <Sheet
            title={t(asking ? 'backup.download' : 'cloud.restore')}
            quiet
            onClose={() => {
              setAsking(null);
              setRestoring(null);
            }}
          >
            <div className="ph-form">{prompts}</div>
          </Sheet>
        )}
      </section>
    );
  }

  return (
    <section className="page backup-page">
      {cloud && <RestoreBanner data={cloud} onRestarting={startRestarting} />}
      <p className="muted bk-help">
        {t('backup.help', { time: data.schedule, keep: data.keep, days: data.remote_keep_days })}
      </p>

      <section className="panel bk-status" aria-label={t('backup.title')}>
        <div className="bk-tiles">
          <div className={`bk-tile ${last ? (last.ok ? 'bk-ok' : 'bk-bad') : ''}`}>
            <span className="bk-label">{t('backup.last')}</span>
            {last ? (
              <>
                <strong>{when(last.at)}</strong>
                <span className="bk-sub">
                  {last.ok ? t('backup.ok') : t('backup.bad')}
                  {last.size != null && ` · ${size(last.size)}`}
                  {last.actor && last.actor !== 'cli' && ` · ${t('backup.by', { actor: last.actor })}`}
                </span>
              </>
            ) : (
              <strong>{t('backup.never')}</strong>
            )}
          </div>
          {/* While the daily run is overdue the next time is only what the timer would do: say
              so, rather than promise a run that may never come (M12, VPS without the timer). */}
          {inServer ? (
            <div className={`bk-tile${data.stale ? ' bk-warn' : ''}`}>
              <span className="bk-label">{t('backup.next')}</span>
              <strong>{when(cloud?.next_run ?? '')}</strong>
              <span className="bk-sub">{t('backup.nextInServer')}</span>
            </div>
          ) : manual ? (
            <div className="bk-tile">
              <span className="bk-label">{t('backup.next')}</span>
              <strong>{t('backup.nextOff')}</strong>
              <span className="bk-sub">{t('backup.nextOffHint')}</span>
            </div>
          ) : (
            <div className={`bk-tile${data.stale ? ' bk-warn' : ''}`}>
              <span className="bk-label">{t('backup.next')}</span>
              <strong>{when(data.next_run)}</strong>
              <span className="bk-sub">{data.stale ? t('backup.nextStale') : t('backup.nextHint')}</span>
            </div>
          )}
          <div className={`bk-tile ${test ? (test.ok ? 'bk-ok' : 'bk-bad') : ''}`}>
            <span className="bk-label">{t('backup.test')}</span>
            {test ? (
              <>
                <strong>{when(test.at)}</strong>
                <span className="bk-sub">{test.ok ? t('backup.ok') : t('backup.bad')}</span>
              </>
            ) : (
              <strong>{t('backup.never')}</strong>
            )}
          </div>
        </div>
        {/* Backups by hand are the owner's choice: no warning then, only when a schedule that is on
            did not run (owner 10/12/2026: no notices pushing optional setup). */}
        {data.stale && !manual && (
          <p className="note-warn">
            {t(inServer ? 'backup.staleInServer' : 'backup.stale')}
          </p>
        )}
        <div className="bk-actions">
          {button('backup', t('backup.run'), ArchiveIcon)}
          {button('restore_test', t('backup.runTest'), ShieldCheck)}
          {running && (
            <span className="bk-running" role="status">
              <RotateCcw aria-hidden="true" className="bk-spin" /> {t(`backup.running.${running.kind}`)}
            </span>
          )}
        </div>
        <small className="muted">{t('backup.runHelp')}</small>
        {notice && (
          <p className="bk-notice" role="status">
            {notice}
          </p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </section>

      {cloud ? (
        <CloudBackup data={cloud} onChange={setCloud} onRestarting={startRestarting} />
      ) : (
        cloudFailed && <p className="error">{t('cloud.loadFailed')}</p>
      )}

      {data.targets.length > 0 && targets}

      <GitHubSync />

      <section className="panel bk-archives">
        <h3>{t('backup.archives')}</h3>
        {/* Where the clean-up of old archives shows (M12: the owner could not find it). */}
        <p className="muted bk-keep">{t('backup.keepLine', { count: data.archives.length, keep: data.keep })}</p>
        {data.archives.length === 0 ? (
          <p className="muted">{t('backup.archivesEmpty')}</p>
        ) : (
          <DataTable<Archive>
            id="backup-archives"
            label={t('backup.archives')}
            columns={archiveColumns}
            rows={data.archives}
            rowKey={(item) => item.name}
            pageSize={25}
            defaultSort={{ id: 'time', dir: 'desc' }}
          />
        )}
        {prompts}
        <small className="muted">{t('backup.restoreNote')}</small>
      </section>
    </section>
  );
}
