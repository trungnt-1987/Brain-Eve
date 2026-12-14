// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Facebook Pages (v0.1.3): a card in "Thư viện MCP" to connect, and the connected Pages in "Đang
// kết nối". The owner makes a Meta app, pastes its id and secret here once, signs in on Facebook's
// own page and ticks the Pages. The same connection serves the chat, the Chatbots and the
// owner's Messenger channel; the tokens stay on the server.
import {
  BookOpen,
  Check,
  Copy,
  ExternalLink,
  LogIn,
  MessageCircle,
  Plus,
  Stethoscope,
  Unplug,
  Wrench,
} from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { TotpPrompt } from '../../components/TotpPrompt';
import {
  assignMetaPage,
  cancelMeta,
  checkMeta,
  type CommentMode,
  disconnectMeta,
  finishMeta,
  getMeta,
  getMetaSignin,
  type MetaCheck,
  type MetaOptions,
  type MetaPage,
  type MetaSignin,
  type MetaStatus,
  repairMeta,
  setMetaOptions,
  startMeta,
} from './api';

const APPS_URL = 'https://developers.facebook.com/apps/';
const DOCS_URL = 'https://developers.facebook.com/docs/messenger-platform/get-started';
/** The only address the browser is sent to, whatever the server said. */
const AUTHORIZE_PREFIX = 'https://www.facebook.com/';

const SIGNIN_ERRORS = ['cancelled', 'no_page', 'no_long_token'];
const CHECKS = [
  'token',
  'expiry',
  'messages',
  'comments',
  'posts',
  'insights',
  'instagram',
  'webhook',
  'instagram_webhook',
  'subscription',
];

function message(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('meta.failed');
  if (err.code === 'wrong_secret') return t('totp.wrongSecret');
  if (err.code === 'account_locked') return t('totp.locked');
  if (/public HTTPS/.test(err.message)) return t('meta.needPublic');
  if (/App ID must be/.test(err.message)) return t('meta.badAppId');
  if (/App ID or the App secret is wrong/.test(err.message)) return t('meta.wrongApp');
  if (/App secret does not look right/.test(err.message)) return t('meta.badSecret');
  if (/in use; take it off/.test(err.message)) return t('meta.inUse');
  if (/customer Chatbot answers/.test(err.message)) return t('meta.usedByBot');
  if (/owner's Eve Page/.test(err.message)) return t('meta.usedByOwner');
  if (/sign in with Facebook again/.test(err.message)) return t('meta.signInAgain');
  if (err.message.startsWith('Meta')) return t('meta.refused', { reason: err.message });
  return t('meta.failed');
}

/** "done" or "expired" when Facebook has just sent the browser back. */
function readReturn(): string | null {
  return new URLSearchParams(window.location.search).get('meta');
}

function clearReturn() {
  const params = new URLSearchParams(window.location.search);
  if (!params.has('meta')) return;
  params.delete('meta');
  const rest = params.toString();
  window.history.replaceState(null, '', window.location.pathname + (rest ? `?${rest}` : ''));
}

export function MetaCard({ view }: { view: 'mine' | 'library' }) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<MetaStatus | null>(null);
  const [signin, setSignin] = useState<MetaSignin | null>(null);
  const [form, setForm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(() =>
    readReturn() === 'expired' ? t('meta.expiredSignin') : null,
  );

  const load = useCallback(
    () =>
      Promise.all([getMeta(), getMetaSignin()]).then(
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
    Promise.all([getMeta(), getMetaSignin()]).then(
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
  async function act(run: () => Promise<MetaStatus>): Promise<boolean> {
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

  async function finish(ids: string[]) {
    if (await act(() => finishMeta(ids))) {
      setSignin(null);
      setForm(false);
    } else {
      // The Pages may be stored already, with only the webhook refused: show what is true now.
      await load();
    }
  }

  async function dropSignin() {
    setBusy(true);
    await cancelMeta().catch(() => undefined);
    await load();
    setBusy(false);
  }

  if (!status) return null;
  const ready = signin?.status === 'ready';
  const failed = signin?.status === 'failed';
  const pages = status.pages;
  if (view === 'mine' && pages.length === 0 && !ready && !failed && !error) return null;

  return (
    <section className={`conn-card gg-card${form ? ' is-open' : ''}`} aria-label={t('meta.title')}>
      <div className="conn-top">
        <MessageCircle aria-hidden="true" className="conn-icon" />
        <strong>{t('meta.title')}</strong>
        {view === 'library' && <span className="conn-chip">{t('meta.category')}</span>}
        {pages.length > 0 && (
          <span className="conn-status conn-ok">{t('meta.count', { n: pages.length })}</span>
        )}
      </div>
      {view === 'library' && <p className="conn-desc">{t('meta.desc')}</p>}

      {ready && (
        <PickPages
          signin={signin}
          busy={busy}
          onSave={(ids) => void finish(ids)}
          onCancel={() => void dropSignin()}
        />
      )}
      {failed && (
        <p className="error conn-error" role="alert">
          {SIGNIN_ERRORS.includes(signin.error)
            ? t(`meta.signinError.${signin.error}`)
            : t('meta.signinError.other', { reason: signin.error })}
        </p>
      )}
      {error && (
        <p className="error conn-error" role="alert">
          {error}
        </p>
      )}

      {view === 'mine' &&
        pages.map((page) => <PageRow key={page.id} page={page} busy={busy} act={act} />)}

      {form ? (
        <MetaForm status={status} onCancel={() => setForm(false)} />
      ) : (
        <div className="conn-actions">
          <button
            type="button"
            className={view === 'library' ? 'btn-primary' : 'btn-soft'}
            onClick={() => setForm(true)}
          >
            <Plus aria-hidden="true" /> {t(pages.length > 0 ? 'meta.more' : 'meta.connect')}
          </button>
          {view === 'library' && (
            <a className="conn-link" href={DOCS_URL} target="_blank" rel="noopener noreferrer">
              <BookOpen aria-hidden="true" /> {t('connections.docs')}
            </a>
          )}
        </div>
      )}
    </section>
  );
}

function PickPages({
  signin,
  busy,
  onSave,
  onCancel,
}: {
  signin: MetaSignin;
  busy: boolean;
  onSave: (ids: string[]) => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const [chosen, setChosen] = useState<string[]>(() => signin.pages.map((p) => p.id));
  return (
    <div className="conn-confirm gg-ready">
      <p role="status">{t('meta.ready')}</p>
      <fieldset className="gg-services">
        <legend>{t('meta.pick')}</legend>
        {signin.pages.map((page) => (
          <label key={page.id} className="gg-check">
            <input
              type="checkbox"
              checked={chosen.includes(page.id)}
              onChange={(e) =>
                setChosen((now) =>
                  e.target.checked ? [...now, page.id] : now.filter((id) => id !== page.id),
                )
              }
            />
            <span>
              {page.name}
              {page.instagram && ` · Instagram ${page.instagram}`}
            </span>
          </label>
        ))}
      </fieldset>
      <div className="conn-actions">
        <button
          type="button"
          className="btn-primary"
          disabled={busy || chosen.length === 0}
          onClick={() => onSave(chosen)}
        >
          <Check aria-hidden="true" /> {t('meta.save')}
        </button>
        <button type="button" className="btn-soft" disabled={busy} onClick={onCancel}>
          {t('totp.cancel')}
        </button>
      </div>
    </div>
  );
}

function PageRow({
  page,
  busy,
  act,
}: {
  page: MetaPage;
  busy: boolean;
  act: (run: () => Promise<MetaStatus>) => Promise<boolean>;
}) {
  const { t } = useTranslation();
  const [leaving, setLeaving] = useState(false);
  const [checks, setChecks] = useState<MetaCheck[] | null>(null);
  const [checking, setChecking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function look(run: (id: string) => Promise<MetaCheck[]>) {
    setChecking(true);
    setProblem(null);
    try {
      setChecks(await run(page.id));
    } catch (err) {
      setProblem(message(err, t));
    } finally {
      setChecking(false);
    }
  }

  const option = (options: MetaOptions) => void act(() => setMetaOptions(page.id, options));
  const disabled = busy || checking;

  return (
    <div className="gg-account" role="group" aria-label={page.name}>
      <p>
        <strong>{page.name}</strong>
        {page.has_instagram && <span className="muted"> · Instagram {page.instagram_name}</span>}
      </p>
      <p className="conn-meta">
        {page.use === 'owner' && t('meta.use.owner')}
        {page.use === 'chatbot' &&
          (page.bot ? t('meta.use.bot', { name: page.bot }) : t('meta.use.noBot'))}
        {page.use === '' && t('meta.use.none')}
      </p>
      {page.use === '' && (
        <div className="conn-actions">
          <button
            type="button"
            className="btn-soft"
            disabled={disabled}
            onClick={() => void act(() => assignMetaPage(page.id, 'chatbot'))}
          >
            {t('meta.use.forBot')}
          </button>
          <button
            type="button"
            className="btn-soft"
            disabled={disabled}
            onClick={() => void act(() => assignMetaPage(page.id, 'owner'))}
          >
            {t('meta.use.forOwner')}
          </button>
        </div>
      )}
      {page.use === 'chatbot' && (
        <div className="conn-form">
          <label>
            {t('meta.comments.label')}
            <select
              value={page.comments}
              disabled={disabled}
              onChange={(e) => option({ comments: e.target.value as CommentMode })}
            >
              {(['off', 'inbox', 'reply'] as const).map((mode) => (
                <option key={mode} value={mode}>
                  {t(`meta.comments.${mode}`)}
                </option>
              ))}
            </select>
          </label>
          {page.comments === 'reply' && (
            <label className="gg-check">
              <input
                type="checkbox"
                checked={page.private_reply}
                disabled={disabled}
                onChange={(e) => option({ private_reply: e.target.checked })}
              />
              <span>{t('meta.privateReply')}</span>
            </label>
          )}
          {page.has_instagram && (
            <label className="gg-check">
              <input
                type="checkbox"
                checked={page.instagram}
                disabled={disabled}
                onChange={(e) => option({ instagram: e.target.checked })}
              />
              <span>{t('meta.instagram')}</span>
            </label>
          )}
        </div>
      )}

      {checks && (
        <ul className="mt-checks" aria-label={t('meta.checksOf', { name: page.name })}>
          {checks.map((row) => (
            <li key={row.id} className={row.ok ? 'is-ok' : row.ok === false ? 'is-bad' : 'is-extra'}>
              <strong>
                {t(row.ok ? 'meta.check.ok' : row.ok === false ? 'meta.check.bad' : 'meta.check.extra')}
              </strong>{' '}
              {CHECKS.includes(row.id) ? t(`meta.check.${row.id}`) : row.id}
              {row.detail && <span className="muted"> ({row.detail})</span>}
            </li>
          ))}
        </ul>
      )}
      {checks?.some((row) => row.ok !== true && !row.repair) && (
        <p className="conn-meta">{t('meta.check.hint')}</p>
      )}
      {problem && (
        <p className="error conn-error" role="alert">
          {problem}
        </p>
      )}

      {leaving ? (
        <TotpPrompt
          mode="secret"
          title={t('meta.disconnectTitle', { name: page.name })}
          help={t('meta.disconnectHelp')}
          confirmLabel={t('connections.disconnect')}
          busy={busy}
          onConfirm={(code) => void act(() => disconnectMeta(page.id, code))}
          onCancel={() => setLeaving(false)}
        />
      ) : (
        <div className="conn-more">
          <button
            type="button"
            className="conn-more-btn"
            disabled={disabled}
            aria-label={t('meta.checkOf', { name: page.name })}
            onClick={() => void look(checkMeta)}
          >
            <Stethoscope aria-hidden="true" /> {t('meta.checkNow')}
          </button>
          {checks?.some((row) => row.repair) && (
            <button
              type="button"
              className="conn-more-btn"
              disabled={disabled}
              aria-label={t('meta.repairOf', { name: page.name })}
              onClick={() => void look(repairMeta)}
            >
              <Wrench aria-hidden="true" /> {t('meta.repair')}
            </button>
          )}
          {page.use === '' && (
            <button
              type="button"
              className="conn-more-btn"
              disabled={disabled}
              aria-label={t('meta.disconnectOf', { name: page.name })}
              onClick={() => setLeaving(true)}
            >
              <Unplug aria-hidden="true" /> {t('connections.disconnect')}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function CopyLine({ label, value }: { label: string; value: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  const action = t(copied ? 'meta.copied' : 'meta.copy', { what: label });
  return (
    <div>
      <span>{label}</span>
      <p className="conn-where">
        <code>{value}</code>
        <button type="button" className="btn-icon" onClick={() => void copy()} aria-label={action} title={action}>
          {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        </button>
      </p>
    </div>
  );
}

function MetaForm({ status, onCancel }: { status: MetaStatus; onCancel: () => void }) {
  const { t } = useTranslation();
  const [appId, setAppId] = useState('');
  const [appSecret, setAppSecret] = useState('');
  const [basic, setBasic] = useState(false);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const stored = status.app_id !== null;

  async function start(code: string) {
    setBusy(true);
    setError(null);
    try {
      const { authorization_url } = await startMeta({
        app_id: appId.trim() || undefined,
        app_secret: appSecret.trim() || undefined,
        basic,
        code,
      });
      if (!authorization_url.startsWith(AUTHORIZE_PREFIX)) throw new Error('unexpected address');
      window.location.assign(authorization_url);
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

  if (!status.redirect_url) {
    return (
      <div className="conn-form">
        <p className="conn-warn">{t('meta.needPublic')}</p>
        <div className="conn-actions">
          <button type="button" className="btn-soft" onClick={onCancel}>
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
        title={t('meta.confirmTitle')}
        help={t('meta.confirmHelp')}
        confirmLabel={t('meta.signIn')}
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
  const steps = t('meta.steps', { returnObjects: true }) as unknown;

  return (
    <form className="conn-form" onSubmit={submit} aria-label={t('meta.formTitle')}>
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
      {status.privacy_url && <CopyLine label={t('meta.privacy')} value={status.privacy_url} />}
      <label>
        App ID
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
        App secret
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
      <label className="gg-check">
        <input type="checkbox" checked={basic} onChange={(e) => setBasic(e.target.checked)} />
        <span>{t('meta.basic')}</span>
      </label>
      <p className="conn-meta">{t('meta.basicHint')}</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="conn-actions">
        <button type="submit" className="btn-primary" disabled={!canStart}>
          <LogIn aria-hidden="true" /> {t('meta.signIn')}
        </button>
        <button type="button" className="btn-soft" onClick={onCancel}>
          {t('totp.cancel')}
        </button>
      </div>
    </form>
  );
}
