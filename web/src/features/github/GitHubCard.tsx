// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The one GitHub connection (v0.1.0): paste a token once; Backup and "Repository GitHub" in a
// chat both use it. The token is write-only: it is sent and forgotten, never shown again.
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { TotpPrompt } from '../../components/TotpPrompt';
import { DeviceCode } from '../../components/DeviceCode';
import { useUnsaved } from '../../ui/Sheet';
import { useKept, useKeptAnswer, useKeptNote } from '../../ui/useKept';
import { ConnLogo } from '../mcp/ConnLogo';
import { ConnTab } from '../mcp/ConnTabs';
import {
  cancelGitHubSignin,
  connectGitHub,
  disconnectGitHub,
  getGitHub,
  type GitHubStatus,
  pollGitHubSignin,
  startGitHubSignin,
} from './api';

/** The only page the code is typed on, whatever the server said. */
const GITHUB_DEVICE_PAGE = 'https://github.com/login/device';

const SIGNIN_REASONS = ['denied', 'expired', 'disabled', 'client', 'unreachable', 'github_down', 'not_started'];

/** The code on screen while the owner types it on github.com. */
interface Signin {
  userCode: string;
  uri: string;
  interval: number;
  /** When the code stops working (ms) and how many polls failed in a row. */
  deadline: number;
  fails: number;
}

/** Give up after this many failed polls in a row (network down, session ended...). */
const MAX_FAILS = 5;

/** The pasted token is not on the screen while its question is answered: the sheet asks before it goes. */
function TokenWaits() {
  useUnsaved(true);
  return null;
}

export function GitHubCard() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<GitHubStatus | null>(null);
  const [failed, setFailed] = useState(false);
  const [mode, setMode] = useKept<'connect' | 'disconnect' | 'signin' | null>('github.mode', null);
  const [token, setToken] = useKept('github.token', '');
  const [asking, setAsking] = useKept('github.asking', false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('github.mode.error', null);
  const [signin, setSignin] = useKeptAnswer<Signin | null>('github.signin', null);
  const [signinReason, setSigninReason] = useState<string | null>(null);
  const [justConnected, setJustConnected] = useState(false);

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

  // While a code is shown, ask GitHub (through Eve) at the pace GitHub gave, until it answers.
  useEffect(() => {
    if (!signin) return;
    let live = true;
    const timer = window.setTimeout(() => {
      pollGitHubSignin()
        .then((out) => {
          if (!live) return;
          if (out.status === 'connected') {
            setStatus((prev) => ({
              connected: out.connected,
              state: out.state,
              login: out.login,
              kind: out.kind,
              backup_uses_it: out.backup_uses_it,
              signin: out.signin ?? prev?.signin,
            }));
            setSignin(null);
            setJustConnected(true);
            void load();
          } else if (out.status === 'error') {
            setSignin(null);
            setSigninReason(out.reason);
          } else if (Date.now() > signin.deadline) {
            setSignin(null);
            setSigninReason('expired');
          } else setSignin({ ...signin, fails: 0 });
        })
        .catch(() => {
          if (!live) return;
          if (signin.fails + 1 >= MAX_FAILS || Date.now() > signin.deadline) {
            setSignin(null);
            setSigninReason('unreachable');
          } else setSignin({ ...signin, fails: signin.fails + 1 });
        });
    }, Math.max(1, signin.interval) * 1000);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [load, setSignin, signin]);

  function stopSignin() {
    setSignin(null);
    void cancelGitHubSignin().catch(() => undefined);
  }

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
      if (mode === 'signin') {
        const out = await startGitHubSignin(code);
        if (out.status === 'error') {
          setSigninReason(out.reason);
        } else {
          setSigninReason(null);
          setJustConnected(false);
          setSignin({
            userCode: out.user_code,
            uri: GITHUB_DEVICE_PAGE,
            interval: out.interval,
            deadline: Date.now() + out.expires_in * 1000,
            fails: 0,
          });
        }
        reset();
        return;
      }
      setStatus(mode === 'connect' ? await connectGitHub(token.trim(), code) : await disconnectGitHub(code));
      setJustConnected(false);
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
    <ConnTab
      id="github"
      order={10}
      label={t('github.title')}
      logo="github"
      state={!status.connected ? 'off' : status.state === 'ok' ? 'ok' : 'error'}
      sub={
        signin
          ? t('github.badge.waiting')
          : status.connected && status.state === 'ok'
          ? t('github.state.ok', { login: status.login })
          : t(`github.badge.${status.connected ? status.state : 'none'}`)
      }
      pill={status.connected || signin ? undefined : t('meta.connect')}
      onSheet={(on) => {
        if (!on) reset();
      }}
    >
    <section className="conn-github" aria-label={t('github.title')}>
      {/* v0.1.10: the state is a badge on the title row (doc 07 section 8). */}
      <div className="conn-github-head">
        <h2>
          <ConnLogo id="github" /> {t('github.title')}
        </h2>
        <span
          role="status"
          className={`sbadge ${!status.connected ? '' : status.state === 'ok' ? 'ok' : status.state === 'rejected' ? 'danger' : 'warn'}`}
        >
          {t(`github.badge.${status.connected ? status.state : 'none'}`)}
        </span>
      </div>
      <p className="muted">{t('github.help')}</p>
      {status.connected && (
        <p>
          {status.state === 'ok' && t('github.state.ok', { login: status.login })}
          {status.state === 'rejected' && t('github.state.rejected')}
          {status.state === 'unknown' && t('github.state.unknown')}
        </p>
      )}
      {status.connected && status.backup_uses_it && <p className="muted">{t('github.backupUses')}</p>}

      {signin && (
        <div className="conn-github-code" role="status">
          <p>{t('github.signin.step1', { host: new URL(signin.uri).host })}</p>
          <p>
            <a href={signin.uri} target="_blank" rel="noopener noreferrer">
              {signin.uri}
            </a>
          </p>
          <p>{t('github.signin.step2')}</p>
          <DeviceCode code={signin.userCode} />
          <p className="muted">{t('github.signin.waiting')}</p>
          <button type="button" className="secondary" onClick={stopSignin}>
            {t('github.cancel')}
          </button>
        </div>
      )}
      {signinReason && !signin && (
        <p className="error" role="alert">
          {t(`github.signin.error.${SIGNIN_REASONS.includes(signinReason) ? signinReason : 'other'}`)}
        </p>
      )}
      {justConnected && status.signin?.install_url && (
        <p className="muted">
          {t('github.signin.install')}{' '}
          <a href={status.signin.install_url} target="_blank" rel="noopener noreferrer">
            {t('github.signin.installLink')}
          </a>
        </p>
      )}

      {mode === null && !signin && (
        <p className="conn-github-actions">
          {status.signin?.enabled && (
            <>
              <button
                type="button"
                className={status.connected ? 'secondary' : undefined}
                onClick={() => {
                  setSigninReason(null);
                  setMode('signin');
                  setAsking(true);
                }}
              >
                {status.connected ? t('github.signin.again') : t('github.signin.button')}
              </button>{' '}
            </>
          )}
          <button type="button" className="secondary" onClick={() => setMode('connect')}>
            {status.connected ? t('github.replace') : t('github.connect')}
          </button>{' '}
          {status.connected && (
            <button type="button" className="secondary" onClick={() => { setMode('disconnect'); setAsking(true); }}>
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
          <button type="submit" disabled={!token.trim()}>
            {t('github.next')}
          </button>{' '}
          <button type="button" className="secondary" onClick={reset}>
            {t('github.cancel')}
          </button>
        </form>
      )}

      {mode === 'connect' && asking && !busy && <TokenWaits />}
      {mode !== null && asking && (
        <TotpPrompt
          mode="secret"
          title={t(
            mode === 'connect' ? 'github.confirmConnect' : mode === 'signin' ? 'github.signin.confirm' : 'github.confirmDisconnect',
          )}
          help={t(
            mode === 'connect' ? 'github.confirmConnectHelp' : mode === 'signin' ? 'github.signin.confirmHelp' : 'github.confirmDisconnectHelp',
          )}
          confirmLabel={t(mode === 'connect' ? 'github.connect' : mode === 'signin' ? 'github.signin.go' : 'github.disconnect')}
          busy={busy}
          error={error}
          onConfirm={(code) => void confirm(code)}
          onCancel={reset}
        />
      )}
    </section>
    </ConnTab>
  );
}
