// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Threads (v0.1.3): replies under the owner's posts come to the Hộp thư, and a Chatbot may answer
// them in public. Threads signs in on its own page with its own app id and secret, and its
// webhook is pasted by hand, so it has a card of its own next to the Pages.
import { Check, ExternalLink, LogIn, Plus, RotateCw, Stethoscope, Unplug } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { TotpPrompt } from '../../components/TotpPrompt';
import { ConnLogo } from '../mcp/ConnLogo';
import { ConnTab } from '../mcp/ConnTabs';
import {
  cancelThreads,
  checkThreads,
  type CommentMode,
  disconnectThreads,
  finishThreads,
  getThreads,
  getThreadsSignin,
  type MetaCheck,
  setThreadsComments,
  startThreads,
  type ThreadsAccount,
  type ThreadsSignin,
  type ThreadsStatus,
} from './api';
import { CopyLine } from './CopyLine';
import { message } from './errors';
import { openConnectWindow } from '../../ui/connectWindow';
import { useUnsaved } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';

const APPS_URL = 'https://developers.facebook.com/apps/';
/** The only address the browser is sent to, whatever the server said. */
const AUTHORIZE_PREFIX = 'https://threads.net/';

const SIGNIN_ERRORS = ['cancelled', 'no_long_token'];
const CHECKS = ['token', 'renewal', 'received', 'bot'];

/** "done" or "expired" when Threads has just sent the browser back. */
function readReturn(): string | null {
  return new URLSearchParams(window.location.search).get('threads');
}

function clearReturn() {
  const params = new URLSearchParams(window.location.search);
  if (!params.has('threads')) return;
  params.delete('threads');
  const rest = params.toString();
  window.history.replaceState(null, '', window.location.pathname + (rest ? `?${rest}` : ''));
}

export function ThreadsCard({ view }: { view: 'mine' | 'library' }) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<ThreadsStatus | null>(null);
  const [signin, setSignin] = useState<ThreadsSignin | null>(null);
  const [form, setForm] = useKept('threads.form', false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('threads.form.error', () =>
    readReturn() === 'expired' ? t('threads.expiredSignin') : null,
  );

  const load = useCallback(
    () =>
      Promise.all([getThreads(), getThreadsSignin()]).then(
        ([found, mine]) => {
          setStatus(found);
          setSignin(mine);
        },
        () => setStatus(null),
      ),
    [],
  );

  useEffect(() => {
    clearReturn();
    let alive = true;
    Promise.all([getThreads(), getThreadsSignin()]).then(
      ([found, mine]) => {
        if (!alive) return;
        setStatus(found);
        setSignin(mine);
      },
      () => undefined,
    );
    return () => {
      alive = false;
    };
  }, []);

  /** Runs one change; the answer is the new state of the card. */
  async function act(run: () => Promise<ThreadsStatus>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      setStatus(await run());
      return true;
    } catch (err) {
      setError(message(err, t));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function finish() {
    if (await act(finishThreads)) {
      setSignin(null);
      setForm(false);
    }
  }

  async function dropSignin() {
    setBusy(true);
    await cancelThreads().catch(() => undefined);
    await load();
    setBusy(false);
  }

  if (!status) return null;
  const ready = signin?.status === 'ready';
  const failed = signin?.status === 'failed';
  const accounts = status.accounts;
  if (view === 'mine' && accounts.length === 0 && !ready && !failed && !error) return null;

  return (
    <ConnTab
      id="threads"
      order={30}
      label={t('threads.title')}
      logo="threads"
      state={failed || error ? 'error' : accounts.length > 0 ? 'ok' : 'off'}
      sub={accounts.length > 0 ? t('threads.count', { n: accounts.length }) : t('threads.desc')}
      pill={view === 'library' && accounts.length === 0 ? t('meta.connect') : undefined}
      waiting={ready || failed || error !== null}
      editing={form}
      onSheet={(on) => {
        if (!on) {
          setForm(false);
          setError(null);
        }
        if (on && view === 'library' && accounts.length === 0) setForm(true);
      }}
    >
    <section
      className={`conn-card gg-card${form ? ' is-open' : ''}`}
      aria-label={t('threads.title')}
    >
      <div className="conn-top">
        <ConnLogo id="threads" className="conn-icon" />
        <strong>{t('threads.title')}</strong>
        {accounts.length > 0 && (
          <span className="conn-status conn-ok">
            {t('threads.count', { n: accounts.length })}
          </span>
        )}
        {view === 'library' && <span className="conn-chip conn-tag">{t('meta.category')}</span>}
      </div>
      {view === 'library' && <p className="conn-desc">{t('threads.desc')}</p>}

      {ready && (
        <div className="conn-confirm gg-ready">
          <p role="status">{t('threads.ready', { name: signin.username })}</p>
          <div className="conn-actions">
            <button
              type="button"
              disabled={busy}
              onClick={() => void finish()}
            >
              <Check aria-hidden="true" /> {t('meta.save')}
            </button>
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => void dropSignin()}
            >
              {t('totp.cancel')}
            </button>
          </div>
        </div>
      )}
      {failed && (
        <p className="error conn-error" role="alert">
          {SIGNIN_ERRORS.includes(signin.error)
            ? t(`threads.signinError.${signin.error}`)
            : t('threads.signinError.other', { reason: signin.error })}
        </p>
      )}
      {error && (
        <p className="error conn-error" role="alert">
          {error}
        </p>
      )}

      {view === 'mine' &&
        accounts.map((account) => (
          <AccountRow key={account.id} account={account} busy={busy} act={act} />
        ))}
      {view === 'mine' && accounts.length > 0 && <Webhook status={status} />}

      {form ? (
        <ThreadsForm status={status} onCancel={() => setForm(false)} />
      ) : (
        <div className="conn-actions">
          <button
            type="button"
            className={view === 'library' ? undefined : 'secondary'}
            onClick={() => setForm(true)}
          >
            <Plus aria-hidden="true" />{' '}
            {t(accounts.length > 0 ? 'threads.addAccount' : 'meta.connect')}
          </button>
          {accounts.length > 0 && (
            <button
              type="button"
              className="btn-icon"
              title={t('threads.relogin')}
              aria-label={t('threads.relogin')}
              onClick={() => setForm(true)}
            >
              <RotateCw aria-hidden="true" />
            </button>
          )}
        </div>
      )}
    </section>
    </ConnTab>
  );
}

/** What is pasted under Webhooks in the Threads app. */
function Webhook({ status }: { status: ThreadsStatus }) {
  const { t } = useTranslation();
  if (!status.webhook_url) return null;
  return (
    <details className="conn-form">
      <summary>{t('threads.webhookTitle')}</summary>
      <p className="conn-meta">{t('threads.webhookHelp')}</p>
      <CopyLine label={t('threads.webhookUrl')} value={status.webhook_url} />
      <CopyLine label={t('threads.verifyToken')} value={status.verify_token} />
    </details>
  );
}

function AccountRow({
  account,
  busy,
  act,
}: {
  account: ThreadsAccount;
  busy: boolean;
  act: (run: () => Promise<ThreadsStatus>) => Promise<boolean>;
}) {
  const { t } = useTranslation();
  const name = `@${account.username}`;
  const [leaving, setLeaving] = useKept(`threads.${account.id}.leaving`, false);
  const [checks, setChecks] = useState<MetaCheck[] | null>(null);
  const [checking, setChecking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function look() {
    setChecking(true);
    setProblem(null);
    try {
      setChecks(await checkThreads(account.id));
    } catch (err) {
      setProblem(message(err, t));
    } finally {
      setChecking(false);
    }
  }

  function words(row: MetaCheck): string {
    if (row.id === 'renewal') return t('threads.check.renewal', { days: row.detail });
    return CHECKS.includes(row.id) ? t(`threads.check.${row.id}`) : row.id;
  }

  return (
    <div className="gg-account" role="group" aria-label={name}>
      <p>
        <strong>{name}</strong>
      </p>
      <p className="conn-meta">
        {account.bot ? t('meta.use.bot', { name: account.bot }) : t('threads.noBot')}
      </p>
      <div className="conn-form">
        <label>
          {t('meta.comments.label')}
          <select
            value={account.comments}
            disabled={busy || checking}
            onChange={(e) => {
              const mode = e.target.value as CommentMode;
              void act(() => setThreadsComments(account.id, mode));
            }}
          >
            {(['off', 'inbox', 'reply'] as const).map((mode) => (
              <option key={mode} value={mode}>
                {t(`meta.comments.${mode}`)}
              </option>
            ))}
          </select>
        </label>
      </div>

      {checks && (
        <ul className="mt-checks" aria-label={t('meta.checksOf', { name })}>
          {checks.map((row) => (
            <li key={row.id} className={row.ok ? 'is-ok' : row.ok === false ? 'is-bad' : 'is-extra'}>
              <strong>
                {t(row.ok ? 'meta.check.ok' : row.ok === false ? 'meta.check.bad' : 'meta.check.extra')}
              </strong>{' '}
              {words(row)}
              {row.detail && row.id !== 'renewal' && (
                <span className="muted"> ({row.detail})</span>
              )}
            </li>
          ))}
        </ul>
      )}
      {checks?.some((row) => row.id === 'received' && row.ok !== true) && (
        <p className="conn-meta">{t('threads.check.receivedHint')}</p>
      )}
      {problem && (
        <p className="error conn-error" role="alert">
          {problem}
        </p>
      )}

      {leaving ? (
        <TotpPrompt
          mode="secret"
          title={t('meta.disconnectTitle', { name })}
          help={t('threads.disconnectHelp')}
          confirmLabel={t('connections.disconnect')}
          busy={busy}
          onConfirm={(code) => void act(() => disconnectThreads(account.id, code))}
          onCancel={() => setLeaving(false)}
        />
      ) : (
        <div className="conn-more">
          <button
            type="button"
            className="conn-more-btn"
            disabled={busy || checking}
            aria-label={t('meta.checkOf', { name })}
            onClick={() => void look()}
          >
            <Stethoscope aria-hidden="true" /> {t('meta.checkNow')}
          </button>
          <button
            type="button"
            className="conn-more-btn"
            disabled={busy || checking}
            aria-label={t('meta.disconnectOf', { name })}
            onClick={() => setLeaving(true)}
          >
            <Unplug aria-hidden="true" /> {t('connections.disconnect')}
          </button>
        </div>
      )}
    </div>
  );
}

function ThreadsForm({ status, onCancel }: { status: ThreadsStatus; onCancel: () => void }) {
  const { t } = useTranslation();
  const [appId, setAppId] = useKept('threads.app.id', '');
  const [appSecret, setAppSecret] = useKept('threads.app.secret', '');
  const [asking, setAsking] = useKept('threads.app.asking', false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('threads.app.id.error', null);
  // Not saved until the provider's window opens, also while the PIN or the code is asked for.
  const typed = appId + appSecret;
  const [sent, setSent] = useKeptNote('threads.app.sent', '');
  useUnsaved(typed !== '' && typed !== sent);
  const stored = status.accounts.length > 0;

  async function start(code: string) {
    setBusy(true);
    setError(null);
    try {
      const { authorization_url } = await startThreads({
        app_id: appId.trim(),
        app_secret: appSecret.trim(),
        code,
      });
      if (!authorization_url.startsWith(AUTHORIZE_PREFIX)) throw new Error('unexpected address');
      setSent(typed);
      openConnectWindow(authorization_url, () => setBusy(false));
    } catch (err) {
      setError(message(err, t));
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setAsking(true);
  }

  if (!status.redirect_url || !status.webhook_url) {
    return (
      <div className="conn-form">
        <p className="conn-warn">{t('meta.needPublic')}</p>
        <div className="conn-actions">
          <button type="button" className="secondary" onClick={onCancel}>
            {t('totp.cancel')}
          </button>
        </div>
      </div>
    );
  }

  if (asking) {
    return (
      <TotpPrompt
        mode="secret"
        title={t('threads.formTitle')}
        help={t('threads.confirmHelp')}
        confirmLabel={t('threads.signIn')}
        busy={busy}
        error={error}
        onConfirm={(code) => void start(code)}
        onCancel={() => {
          setAsking(false);
          setError(null);
        }}
      />
    );
  }

  const canStart = stored || (appId.trim() !== '' && appSecret.trim() !== '');
  const steps = t('threads.steps', { returnObjects: true }) as unknown;

  return (
    <form className="conn-form" onSubmit={submit} aria-label={t('threads.formTitle')}>
      {Array.isArray(steps) && (
        <ol className="conn-steps">
          {(steps as string[]).map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      )}
      <a className="conn-link" href={APPS_URL} target="_blank" rel="noopener noreferrer">
        <ExternalLink aria-hidden="true" /> {t('meta.openApps')}
      </a>
      <CopyLine label={t('meta.redirect')} value={status.redirect_url} />
      {status.uninstall_url && (
        <CopyLine label={t('threads.uninstallUrl')} value={status.uninstall_url} />
      )}
      {status.delete_url && <CopyLine label={t('threads.deleteUrl')} value={status.delete_url} />}
      <CopyLine label={t('threads.webhookUrl')} value={status.webhook_url} />
      <CopyLine label={t('threads.verifyToken')} value={status.verify_token} />
      <label>
        Threads App ID
        <input
          autoComplete="off"
          spellCheck={false}
          inputMode="numeric"
          maxLength={32}
          placeholder={stored ? t('meta.keepSaved') : ''}
          value={appId}
          onChange={(e) => setAppId(e.target.value)}
        />
      </label>
      <label>
        Threads App secret
        <input
          type="password"
          autoComplete="off"
          spellCheck={false}
          maxLength={128}
          placeholder={stored ? t('meta.keepSaved') : ''}
          value={appSecret}
          onChange={(e) => setAppSecret(e.target.value)}
        />
      </label>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="conn-actions">
        <button type="submit" disabled={!canStart}>
          <LogIn aria-hidden="true" /> {t('threads.signIn')}
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          {t('totp.cancel')}
        </button>
      </div>
    </form>
  );
}
