// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Google Workspace (v0.1.3): a card in "Thư viện MCP" to connect, and the signed-in accounts in
// "Đang kết nối". The owner makes an OAuth client on Google's page, pastes its id and secret here
// once, ticks the services and signs in on Google's own page. Eve keeps the tokens on the server.
import { BookOpen, Check, Copy, ExternalLink, LogIn, Plus, Unplug } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { TotpPrompt } from '../../components/TotpPrompt';
import { ConnLogo } from '../mcp/ConnLogo';
import { ConnTab } from '../mcp/ConnTabs';
import {
  cancelGoogle,
  disconnectGoogle,
  finishGoogle,
  getGoogle,
  getGoogleSignin,
  type GoogleAccount,
  type GoogleSignin,
  type GoogleStatus,
  startGoogle,
} from './api';
import { openConnectWindow } from '../../ui/connectWindow';
import { useUnsaved } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';

/** Google's page that makes the OAuth client and switches the APIs on in one go. */
const SETUP_URL =
  'https://console.cloud.google.com/auth/overview/personal?apis=ws,wsmcp,tasksmcp&clientType=web&isAgent=true';
const DOCS_URL = 'https://developers.google.com/workspace/guides/configure-mcp-servers';
/** The only address the browser is sent to, whatever the server said. */
const AUTHORIZE_PREFIX = 'https://accounts.google.com/';

const SIGNIN_ERRORS = [
  'cancelled',
  'no_email',
  'no_refresh_token',
  'no_scope',
  'invalid_client',
  'redirect_uri_mismatch',
  'invalid_grant',
];

function message(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('google.failed');
  if (err.code === 'wrong_secret') return t('totp.wrongSecret');
  if (err.code === 'account_locked') return t('totp.locked');
  if (/public HTTPS/.test(err.message)) return t('google.needPublic');
  if (/Client ID/.test(err.message)) return t('google.badClientId');
  if (/Client secret/.test(err.message)) return t('google.badClientSecret');
  return err.message;
}

/** "done" or "expired" when Google has just sent the browser back. */
function readReturn(): string | null {
  return new URLSearchParams(window.location.search).get('google');
}

function clearReturn() {
  const params = new URLSearchParams(window.location.search);
  if (!params.has('google')) return;
  params.delete('google');
  const rest = params.toString();
  window.history.replaceState(null, '', window.location.pathname + (rest ? `?${rest}` : ''));
}

export function GoogleCard({ view }: { view: 'mine' | 'library' }) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<GoogleStatus | null>(null);
  const [signin, setSignin] = useState<GoogleSignin | null>(null);
  /** The account whose sign-in is being renewed, "new" for one more, null when closed. */
  const [form, setForm] = useKept<GoogleAccount | 'new' | null>(`google.${view}.form`, null);
  const [leaving, setLeaving] = useKept<string | null>(`google.${view}.leaving`, null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`google.${view}.form.error`, () =>
    readReturn() === 'expired' ? t('google.expiredSignin') : null,
  );

  const load = useCallback(
    () =>
      Promise.all([getGoogle(), getGoogleSignin()]).then(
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
    Promise.all([getGoogle(), getGoogleSignin()]).then(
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

  async function finish() {
    setBusy(true);
    setError(null);
    try {
      setStatus(await finishGoogle());
      setSignin(null);
      setForm(null);
    } catch (err) {
      setError(message(err, t));
    } finally {
      setBusy(false);
    }
  }

  async function dropSignin() {
    setBusy(true);
    await cancelGoogle().catch(() => undefined);
    await load();
    setBusy(false);
  }

  async function disconnect(email: string, code: string) {
    setBusy(true);
    setError(null);
    try {
      setStatus(await disconnectGoogle(email, code));
      setLeaving(null);
    } catch (err) {
      setError(message(err, t));
    } finally {
      setBusy(false);
    }
  }

  if (!status) return null;
  const accounts = status.accounts;
  const ready = signin?.status === 'ready';
  const failed = signin?.status === 'failed';
  if (view === 'mine' && accounts.length === 0 && !ready && !failed && !error) return null;
  const product = (id: string) => status.services.find((s) => s.id === id)?.product ?? id;

  return (
    <ConnTab
      id="google"
      order={40}
      label="Google Workspace"
      logo="google"
      state={failed || error || accounts.some((a) => a.expired) ? 'error' : accounts.length > 0 ? 'ok' : 'off'}
      sub={accounts.length > 0 ? accounts.map((a) => a.email).join(', ') : t('google.desc')}
      pill={view === 'library' && accounts.length === 0 ? t('google.connect') : undefined}
      waiting={ready || failed || error !== null}
      editing={form !== null || leaving !== null}
      onSheet={(on) => {
        if (!on) {
          setForm(null);
          setLeaving(null);
          setError(null);
        } else if (view === 'library' && accounts.length === 0) setForm('new');
      }}
    >
    <section className={`conn-card gg-card${form ? ' is-open' : ''}`} aria-label="Google Workspace">
      <div className="conn-top">
        <ConnLogo id="google" className="conn-icon" />
        <strong>Google Workspace</strong>
        {accounts.length > 0 && (
          <span className={`conn-status ${accounts.some((a) => a.expired) ? 'conn-signin' : 'conn-ok'}`}>
            {t(accounts.some((a) => a.expired) ? 'connections.status.signin' : 'connections.status.ok')}
          </span>
        )}
        {view === 'library' && <span className="conn-chip conn-tag">{t('connections.categories.office')}</span>}
      </div>
      {view === 'library' && <p className="conn-desc">{t('google.desc')}</p>}

      {ready && (
        <div className="conn-confirm gg-ready" role="status">
          <p>{t('google.ready', { email: signin.email })}</p>
          <div className="conn-actions">
            <button type="button" disabled={busy} onClick={() => void finish()}>
              <Check aria-hidden="true" /> {t('google.save')}
            </button>
            <button type="button" className="secondary" disabled={busy} onClick={() => void dropSignin()}>
              {t('totp.cancel')}
            </button>
          </div>
        </div>
      )}
      {failed && (
        <p className="error conn-error" role="alert">
          {SIGNIN_ERRORS.includes(signin.error)
            ? t(`google.signinError.${signin.error}`)
            : t('google.signinError.other', { reason: signin.error })}
        </p>
      )}

      {view === 'mine' &&
        accounts.map((account) => (
          <div key={account.email} className="gg-account">
            <p>
              <strong>{account.email}</strong>
            </p>
            <p className="conn-meta">{account.services.map(product).join(', ')}</p>
            {account.expired && <p className="conn-warn">{t('google.expired')}</p>}
            {!account.expired && account.partial.length > 0 && (
              <p className="conn-meta">{t('google.partial', { names: account.partial.map(product).join(', ') })}</p>
            )}
            {leaving === account.email ? (
              <TotpPrompt
                mode="secret"
                title={t('google.disconnectTitle', { email: account.email })}
                help={t('google.disconnectHelp')}
                confirmLabel={t('connections.disconnect')}
                busy={busy}
                error={error}
                onConfirm={(code) => void disconnect(account.email, code)}
                onCancel={() => {
                  setLeaving(null);
                  setError(null);
                }}
              />
            ) : (
              <div className="conn-more">
                <button
                  type="button"
                  className="conn-more-btn"
                  disabled={busy}
                  aria-label={t('google.reloginOf', { email: account.email })}
                  onClick={() => setForm(account)}
                >
                  <LogIn aria-hidden="true" /> {t('google.relogin')}
                </button>
                <button
                  type="button"
                  className="conn-more-btn"
                  disabled={busy}
                  aria-label={t('google.disconnectOf', { email: account.email })}
                  onClick={() => {
                    setError(null);
                    setLeaving(account.email);
                  }}
                >
                  <Unplug aria-hidden="true" /> {t('connections.disconnect')}
                </button>
              </div>
            )}
          </div>
        ))}
      {view === 'mine' &&
        status.errors.map((item) => (
          <p key={item.service} className="error conn-error">
            {product(item.service)}: {item.message}
          </p>
        ))}

      {error && !leaving && (
        <p className="error conn-error" role="alert">
          {error}
        </p>
      )}

      {form ? (
        <GoogleForm
          key={form === 'new' ? 'new' : form.email}
          status={status}
          account={form === 'new' ? null : form}
          onCancel={() => setForm(null)}
        />
      ) : (
        <div className="conn-actions">
          <button type="button" className={view === 'library' ? undefined : 'secondary'} onClick={() => setForm('new')}>
            <Plus aria-hidden="true" /> {t(accounts.length > 0 ? 'google.addAccount' : 'google.connect')}
          </button>
          {view === 'library' && (
            <a className="conn-link" href={DOCS_URL} target="_blank" rel="noopener noreferrer">
              <BookOpen aria-hidden="true" /> {t('connections.docs')}
            </a>
          )}
        </div>
      )}
    </section>
    </ConnTab>
  );
}

function GoogleForm({
  status,
  account,
  onCancel,
}: {
  status: GoogleStatus;
  account: GoogleAccount | null;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const kept = `google.form.${account?.email ?? 'new'}`;
  const [clientId, setClientId] = useKept(`${kept}.id`, '');
  const [clientSecret, setClientSecret] = useKept(`${kept}.secret`, '');
  // Everything is ticked to begin with; signing in again starts from what the account has.
  const [chosen, setChosen] = useKept<string[]>(`${kept}.chosen`, 
    () => (account && account.services.length > 0 ? account.services : status.services.map((s) => s.id)),
  );
  const [asking, setAsking] = useKept(`${kept}.asking`, false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`${kept}.error`, null);
  // Not saved until the provider's window opens, also while the PIN or the code is asked for.
  const typed = clientId + clientSecret;
  const [sent, setSent] = useKeptNote(`${kept}.sent`, '');
  useUnsaved(typed !== '' && typed !== sent);
  const [copied, setCopied] = useState(false);
  const stored = status.client_id !== null;
  const redirect = status.redirect_url;

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  async function start(code: string) {
    setBusy(true);
    setError(null);
    try {
      const { authorization_url } = await startGoogle({
        client_id: clientId.trim() || undefined,
        client_secret: clientSecret.trim() || undefined,
        services: chosen,
        email: account?.email,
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

  if (!redirect) {
    return (
      <div className="conn-form">
        <p className="conn-warn">{t('google.needPublic')}</p>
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
        title={t('google.confirmTitle')}
        help={t('google.confirmHelp')}
        confirmLabel={t('google.signIn')}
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

  const canStart = chosen.length > 0 && (stored || (clientId.trim() !== '' && clientSecret.trim() !== ''));
  const steps = t('google.steps', { returnObjects: true }) as unknown;

  return (
    <form className="conn-form" onSubmit={submit} aria-label={t('google.formTitle')}>
      {!account && Array.isArray(steps) && (
        <ol className="conn-steps">
          {(steps as string[]).map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      )}
      {!account && (
        <a className="conn-link" href={SETUP_URL} target="_blank" rel="noopener noreferrer">
          <ExternalLink aria-hidden="true" /> {t('google.openSetup')}
        </a>
      )}
      <div>
        <span>{t('google.redirect')}</span>
        <p className="conn-where">
          <code>{redirect}</code>
          <button
            type="button"
            className="btn-icon"
            onClick={() => void copy(redirect)}
            aria-label={copied ? t('google.copied') : t('google.copy')}
            title={copied ? t('google.copied') : t('google.copy')}
          >
            {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          </button>
        </p>
      </div>
      <label>
        Client ID
        <input
          autoComplete="off"
          spellCheck={false}
          maxLength={200}
          placeholder={stored ? t('google.keepSaved') : 'xxxx.apps.googleusercontent.com'}
          value={clientId}
          onChange={(e) => setClientId(e.target.value)}
        />
      </label>
      <label>
        Client secret
        <input
          type="password"
          autoComplete="off"
          spellCheck={false}
          maxLength={256}
          placeholder={stored ? t('google.keepSaved') : ''}
          value={clientSecret}
          onChange={(e) => setClientSecret(e.target.value)}
        />
      </label>
      <fieldset className="gg-services">
        <legend>{t('google.services')}</legend>
        {status.services.map((service) => (
          <label key={service.id} className="gg-check">
            <input
              type="checkbox"
              checked={chosen.includes(service.id)}
              onChange={(e) =>
                setChosen((now) =>
                  e.target.checked ? [...now, service.id] : now.filter((id) => id !== service.id),
                )
              }
            />
            <span>{service.product}</span>
          </label>
        ))}
        <small className="muted">{t('google.servicesHint')}</small>
      </fieldset>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="conn-actions">
        <button type="submit" disabled={!canStart}>
          <LogIn aria-hidden="true" /> {t('google.signIn')}
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          {t('totp.cancel')}
        </button>
      </div>
    </form>
  );
}
