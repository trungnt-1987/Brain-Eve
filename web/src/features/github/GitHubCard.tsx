// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The one GitHub connection (v0.1.0): paste a token once; Backup and "Repository GitHub" in a
// chat both use it. The token is write-only: it is sent and forgotten, never shown again.
import { GitBranch } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { TotpPrompt } from '../../components/TotpPrompt';
import { connectGitHub, disconnectGitHub, getGitHub, type GitHubStatus } from './api';

export function GitHubCard() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<GitHubStatus | null>(null);
  const [failed, setFailed] = useState(false);
  const [mode, setMode] = useState<'connect' | 'disconnect' | null>(null);
  const [token, setToken] = useState('');
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setStatus(await getGitHub());
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  function reset() {
    setMode(null);
    setToken('');
    setAsking(false);
    setError(null);
  }

  async function confirm(code: string) {
    setBusy(true);
    setError(null);
    try {
      setStatus(mode === 'connect' ? await connectGitHub(token.trim(), code) : await disconnectGitHub(code));
      reset();
    } catch (err) {
      if (err instanceof ApiError && err.code === 'wrong_secret') setError(t('totp.wrongSecret'));
      else if (err instanceof ApiError && err.code === 'account_locked') setError(t('totp.locked'));
      else if (err instanceof ApiError && err.code === 'github_token') setError(t('github.rejectedNew'));
      else setError(t('github.failed'));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (token.trim()) setAsking(true);
  }

  if (failed) {
    return (
      <p className="error" role="alert">
        {t('github.loadFailed')}
      </p>
    );
  }
  if (!status) return null;

  return (
    <section className="conn-github" aria-label={t('github.title')}>
      <h2>
        <GitBranch aria-hidden="true" /> {t('github.title')}
      </h2>
      <p className="muted">{t('github.help')}</p>
      <p role="status">
        {!status.connected && t('github.state.none')}
        {status.connected && status.state === 'ok' && t('github.state.ok', { login: status.login })}
        {status.connected && status.state === 'rejected' && t('github.state.rejected')}
        {status.connected && status.state === 'unknown' && t('github.state.unknown')}
      </p>
      {status.connected && status.backup_uses_it && <p className="muted">{t('github.backupUses')}</p>}

      {mode === null && (
        <p>
          <button type="button" className="btn-soft" onClick={() => setMode('connect')}>
            {status.connected ? t('github.replace') : t('github.connect')}
          </button>{' '}
          {status.connected && (
            <button type="button" className="btn-soft" onClick={() => { setMode('disconnect'); setAsking(true); }}>
              {t('github.disconnect')}
            </button>
          )}
        </p>
      )}

      {mode === 'connect' && !asking && (
        <form onSubmit={submit} className="conn-github-form">
          <label>
            <span>{t('github.tokenLabel')}</span>
            <input
              type="password"
              autoComplete="off"
              spellCheck={false}
              value={token}
              maxLength={400}
              onChange={(e) => setToken(e.target.value)}
            />
          </label>
          <p className="muted">{t('github.tokenHelp')}</p>
          <button type="submit" className="btn-primary" disabled={!token.trim()}>
            {t('github.next')}
          </button>{' '}
          <button type="button" className="btn-soft" onClick={reset}>
            {t('github.cancel')}
          </button>
        </form>
      )}

      {mode !== null && asking && (
        <TotpPrompt
          mode="secret"
          title={t(mode === 'connect' ? 'github.confirmConnect' : 'github.confirmDisconnect')}
          help={t(mode === 'connect' ? 'github.confirmConnectHelp' : 'github.confirmDisconnectHelp')}
          confirmLabel={t(mode === 'connect' ? 'github.connect' : 'github.disconnect')}
          busy={busy}
          error={error}
          onConfirm={(code) => void confirm(code)}
          onCancel={reset}
        />
      )}
    </section>
  );
}
