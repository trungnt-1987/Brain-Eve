// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Đồng bộ với GitHub (2 chiều)" on the Backup screen (v0.0.3 Đợt 2, 2E), as ma_nguon-mau's
// two-way brain sync (docs 18): a private repository, a fine-grained token with Contents
// read/write, a branch, automatic rounds every N hours, "Đồng bộ ngay", "Kiểm tra kết nối".
// Every Brain goes in one repository; a Brain opened from a server folder stays out.
// Pointing the sync at another repository, branch or token, and disconnecting, ask for the
// owner's TOTP code (keep/remove 2E, G1): the notes would otherwise go wherever a stolen
// session says.
import { GitBranch, RefreshCw } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { TotpPrompt } from '../../components/TotpPrompt';
import { useBrainsOptional } from '../../brains/BrainsContext';
import { formatDateTime } from '../../ui/datetime';
import {
  disconnectGitHubSync,
  type GitHubSyncInput,
  type GitHubSyncStatus,
  getGitHubSync,
  runGitHubSync,
  saveGitHubSync,
  SYNC_INTERVALS,
  testGitHubSync,
} from './api';

const trimUrl = (value: string) => value.trim().replace(/\/+$/, '');

/** True when saving moves the sync to another repository, branch or token (needs a TOTP code). */
export function needsSyncTotp(saved: GitHubSyncStatus, input: GitHubSyncInput): boolean {
  if (input.token?.trim()) return true;
  if (input.repo_url !== undefined && trimUrl(input.repo_url) !== saved.repo_url) return true;
  return input.branch !== undefined && (input.branch.trim() || 'main') !== saved.branch;
}

function size(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function GitHubSync() {
  const { t } = useTranslation();
  const brains = useBrainsOptional();
  const [data, setData] = useState<GitHubSyncStatus | null>(null);
  const [url, setUrl] = useState('');
  const [token, setToken] = useState('');
  const [branch, setBranch] = useState('main');
  const [interval, setInterval_] = useState(6);
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  // Waiting for the TOTP code: the save that moves the sync, or the disconnect.
  const [asking, setAsking] = useState<{ kind: 'save'; input: GitHubSyncInput } | { kind: 'disconnect' } | null>(
    null,
  );
  const [totpError, setTotpError] = useState<string | null>(null);

  const take = useCallback((next: GitHubSyncStatus) => {
    setData(next);
    setUrl(next.repo_url);
    setBranch(next.branch);
    setInterval_(next.interval_hours);
    setToken('');
  }, []);

  useEffect(() => {
    getGitHubSync()
      .then(take)
      .catch(() => setMessage({ ok: false, text: t('ghsync.loadFailed') }));
  }, [t, take]);

  const errorText = (err: unknown): string => {
    if (err instanceof ApiError) {
      if (err.code === 'github_sync_busy') return t('ghsync.busy');
      return err.message;
    }
    return t('ghsync.failed');
  };

  async function act(name: string, work: () => Promise<void>) {
    setBusy(name);
    setMessage(null);
    try {
      await work();
    } catch (err) {
      setMessage({ ok: false, text: errorText(err) });
    } finally {
      setBusy(null);
    }
  }

  const save = () => {
    const input: GitHubSyncInput = { repo_url: url, branch, interval_hours: interval };
    if (token.trim()) input.token = token.trim();
    if (data && needsSyncTotp(data, input)) {
      setTotpError(null);
      setAsking({ kind: 'save', input });
      return;
    }
    void act('save', async () => {
      try {
        take(await saveGitHubSync(input));
        setMessage({ ok: true, text: t('ghsync.saved') });
      } catch (err) {
        // The server saw a move this page did not (another tab saved meanwhile): ask for the code.
        if (!(err instanceof ApiError) || err.code !== 'totp_required') throw err;
        setAsking({ kind: 'save', input });
      }
    });
  };

  async function confirm(code: string) {
    if (!asking) return;
    setBusy(asking.kind);
    setTotpError(null);
    setMessage(null);
    try {
      if (asking.kind === 'save') {
        take(await saveGitHubSync({ ...asking.input, totp: code }));
        setMessage({ ok: true, text: t('ghsync.saved') });
      } else {
        take(await disconnectGitHubSync(code));
        setMessage({ ok: true, text: t('ghsync.disconnected') });
      }
      setAsking(null);
    } catch (err) {
      if (err instanceof ApiError && err.code === 'wrong_code') setTotpError(t('totp.wrong'));
      else setTotpError(errorText(err));
    } finally {
      setBusy(null);
    }
  }

  const flip = (key: 'enabled' | 'sync_images', value: boolean) =>
    act(key, async () => {
      take(await saveGitHubSync({ [key]: value }));
    });

  const test = () =>
    act('test', async () => {
      const result = await testGitHubSync();
      setMessage(
        result.ok
          ? { ok: true, text: result.private ? t('ghsync.testOkPrivate') : t('ghsync.testOk') }
          : { ok: false, text: result.error ?? t('ghsync.failed') },
      );
    });

  const run = () =>
    act('run', async () => {
      const next = await runGitHubSync();
      take(next);
      if (next.last) setMessage({ ok: next.last.ok, text: next.last.summary });
      if (next.last?.created.length || next.last?.trashed.length) await brains?.reload();
    });

  if (!data) {
    return (
      <section className="panel gh-sync" aria-label={t('ghsync.title')}>
        <h3>{t('ghsync.title')}</h3>
        {message ? <p className="error">{message.text}</p> : <p className="muted">{t('ghsync.loading')}</p>}
      </section>
    );
  }

  const last = data.last;
  const ready = Boolean(data.repo_url && data.token_set);
  const working = busy !== null || data.running;
  return (
    <section className="panel gh-sync" aria-label={t('ghsync.title')}>
      <h3>
        <GitBranch aria-hidden="true" className="gh-icon" /> {t('ghsync.title')}
      </h3>
      <p className="muted gh-help">{t('ghsync.help')}</p>
      {!data.has_git && <p className="conn-warn">{t('ghsync.noGit')}</p>}

      <details className="gh-steps">
        <summary>{t('ghsync.stepsTitle')}</summary>
        <ol>
          <li>{t('ghsync.step1')}</li>
          <li>{t('ghsync.step2')}</li>
          <li>{t('ghsync.step3')}</li>
        </ol>
      </details>

      <div className="gh-form">
        <label>
          <span>{t('ghsync.url')}</span>
          <input
            type="url"
            inputMode="url"
            autoComplete="off"
            spellCheck={false}
            placeholder="https://github.com/ten-tai-khoan/eve-brain-backup"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
        </label>
        <label>
          <span>{t('ghsync.token')}</span>
          <input
            type="password"
            autoComplete="new-password"
            spellCheck={false}
            placeholder={data.token_set ? t('ghsync.tokenSet') : 'github_pat_…'}
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
        </label>
        <label className="gh-short">
          <span>{t('ghsync.branch')}</span>
          <input type="text" spellCheck={false} value={branch} onChange={(e) => setBranch(e.target.value)} />
        </label>
        <label className="gh-short">
          <span>{t('ghsync.interval')}</span>
          <select value={interval} onChange={(e) => setInterval_(Number(e.target.value))}>
            {SYNC_INTERVALS.map((h) => (
              <option key={h} value={h}>
                {t('ghsync.hours', { count: h })}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="gh-switches">
        <label className="gh-switch">
          <span className="switch">
            <input
              type="checkbox"
              role="switch"
              checked={data.enabled}
              disabled={working || !ready}
              onChange={(e) => void flip('enabled', e.target.checked)}
            />
            <span aria-hidden="true" />
          </span>
          {data.enabled ? t('ghsync.autoOn', { count: data.interval_hours }) : t('ghsync.autoOff')}
        </label>
        <label className="gh-switch">
          <span className="switch">
            <input
              type="checkbox"
              role="switch"
              checked={data.sync_images}
              disabled={working}
              aria-describedby="gh-images-hint"
              onChange={(e) => void flip('sync_images', e.target.checked)}
            />
            <span aria-hidden="true" />
          </span>
          {t('ghsync.images')}
        </label>
        <small id="gh-images-hint" className="muted">
          {t('ghsync.imagesHint')}
        </small>
      </div>

      <div className="gh-actions">
        <button type="button" className="btn-soft" disabled={working || asking !== null} onClick={save}>
          {t('ghsync.save')}
        </button>
        <button type="button" className="btn-soft" disabled={working || !ready} onClick={() => void test()}>
          {t('ghsync.test')}
        </button>
        <button type="button" className="bk-primary" disabled={working || !ready} onClick={() => void run()}>
          <RefreshCw aria-hidden="true" className={busy === 'run' || data.running ? 'bk-spin' : undefined} />
          {busy === 'run' || data.running ? t('ghsync.running') : t('ghsync.run')}
        </button>
        {(data.repo_url || data.token_set) && (
          <button
            type="button"
            className="btn-soft gh-gone"
            disabled={working || asking !== null}
            onClick={() => {
              setTotpError(null);
              setAsking({ kind: 'disconnect' });
            }}
          >
            {t('ghsync.disconnect')}
          </button>
        )}
      </div>

      {asking && (
        <TotpPrompt
          title={t(asking.kind === 'save' ? 'ghsync.moveAsk' : 'ghsync.disconnectAsk')}
          help={t(asking.kind === 'save' ? 'ghsync.moveHelp' : 'ghsync.disconnectHelp')}
          confirmLabel={t(asking.kind === 'save' ? 'ghsync.save' : 'ghsync.disconnect')}
          busy={busy !== null}
          error={totpError}
          onConfirm={(code) => void confirm(code)}
          onCancel={() => {
            setAsking(null);
            setTotpError(null);
          }}
        />
      )}

      {message && (
        <p className={message.ok ? 'bk-notice' : 'error'} role={message.ok ? 'status' : 'alert'}>
          {message.text}
        </p>
      )}

      <div className="gh-last">
        <span className="bk-label">{t('ghsync.last')}</span>
        {last ? (
          <>
            <span className={last.ok ? 'conn-set' : 'error'}>
              {formatDateTime(new Date(last.at * 1000).toISOString())} · {last.summary}
            </span>
            {last.media_skipped > 0 && (
              <small className="muted">
                {t('ghsync.media', { count: last.media_skipped, size: size(last.media_bytes) })}
              </small>
            )}
            {last.conflicts.length > 0 && (
              <details className="gh-conflicts">
                <summary>{t('ghsync.conflicts', { count: last.conflicts.length })}</summary>
                <ul>
                  {last.conflicts.map((c) => (
                    <li key={c.path}>
                      <code>{c.path}</code>{' '}
                      {c.saved
                        ? t('ghsync.conflictSaved', { saved: c.saved })
                        : t('ghsync.conflictKept')}
                    </li>
                  ))}
                </ul>
                <small className="muted">{t('ghsync.conflictHelp')}</small>
              </details>
            )}
            {last.warnings.map((w) => (
              <small key={w} className="conn-warn">
                {w}
              </small>
            ))}
          </>
        ) : (
          <span className="muted">{t('ghsync.never')}</span>
        )}
        {data.next_run && (
          <small className="muted">
            {t('ghsync.next', { at: formatDateTime(new Date(data.next_run * 1000).toISOString()) })}
          </small>
        )}
      </div>

      {data.brains.length > 0 && (
        <details className="gh-brains">
          <summary>{t('ghsync.brains', { count: data.brains.filter((b) => b.synced).length })}</summary>
          <ul>
            {data.brains.map((b) => (
              <li key={b.id}>
                <strong>{b.label}</strong>{' '}
                {b.synced ? (
                  b.folder ? (
                    <span className="muted">
                      {t('ghsync.folder')} <code>{b.folder}/</code>
                    </span>
                  ) : (
                    <span className="muted">{t('ghsync.folderNext')}</span>
                  )
                ) : (
                  <span className="muted">{t('ghsync.notSynced')}</span>
                )}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
