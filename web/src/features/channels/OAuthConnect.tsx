// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kết nối nhanh" of Zalo OA and Messenger (v0.0.4, as in ma_nguon-mau): the owner types the
// app's id and secret, confirms with the password or PIN, allows Eve on the platform's own page
// and comes back here. Eve then has the tokens (Zalo) or the list of Pages (Messenger); one more
// click stores them, and for Messenger Eve also registers the webhook itself. No token is ever
// shown or sent to the browser.
import { Check, Copy } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { TotpPrompt } from '../../components/TotpPrompt';
import { ApiError } from '../../api';
import { type ChannelInfo, cancelOAuth, finishOAuth, getOAuth, type OAuthStatus, startOAuth } from './api';

/** What the server said when the platform sent the browser back here (done or expired). */
function readReturn(id: string): string | null {
  const params = new URLSearchParams(window.location.search);
  return params.get('oauth') === id ? params.get('result') : null;
}

function clearReturn(id: string) {
  const params = new URLSearchParams(window.location.search);
  if (params.get('oauth') !== id) return;
  // The code never reaches this page (the server keeps it); drop the marker from the address.
  params.delete('oauth');
  params.delete('result');
  const rest = params.toString();
  window.history.replaceState(null, '', window.location.pathname + (rest ? `?${rest}` : ''));
}

export function OAuthConnect({
  channel: ch,
  hasApp,
  onChanged,
}: {
  channel: ChannelInfo;
  /** The app id and secret are stored already: the fields may stay empty. */
  hasApp: boolean;
  onChanged: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const zalo = ch.id === 'zalo_oa';
  const [status, setStatus] = useState<OAuthStatus | null>(null);
  const [appId, setAppId] = useState('');
  const [appSecret, setAppSecret] = useState('');
  const [oaKey, setOaKey] = useState('');
  const [page, setPage] = useState('');
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(() =>
    readReturn(ch.id) === 'expired' ? t('channels.oauth.expired') : null,
  );
  const [notice, setNotice] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const load = useCallback(
    () =>
      getOAuth(ch.id).then(
        (found) => {
          setStatus(found);
          setPage((p) => p || (found.pages[0]?.id ?? ''));
        },
        () => setStatus(null),
      ),
    [ch.id],
  );

  useEffect(() => {
    clearReturn(ch.id);
    let alive = true;
    getOAuth(ch.id).then(
      (found) => {
        if (!alive) return;
        setStatus(found);
        setPage((p) => p || (found.pages[0]?.id ?? ''));
      },
      () => {
        if (alive) setStatus(null);
      },
    );
    return () => {
      alive = false;
    };
  }, [ch.id]);

  function message(err: unknown): string {
    if (!(err instanceof ApiError)) return t('channels.failed');
    if (err.code === 'wrong_secret') return t('totp.wrongSecret');
    if (err.code === 'account_locked') return t('totp.locked');
    if (/public HTTPS/.test(err.message)) return t('channels.oauth.needPublic');
    return err.message;
  }

  async function start(code: string) {
    setBusy(true);
    setError(null);
    try {
      const { authorization_url } = await startOAuth(ch.id, {
        app_id: appId.trim() || undefined,
        app_secret: appSecret.trim() || undefined,
        oa_secret_key: zalo ? oaKey.trim() || undefined : undefined,
        code,
      });
      window.location.assign(authorization_url);
    } catch (err) {
      setError(message(err));
      setBusy(false);
    }
  }

  async function finish() {
    setBusy(true);
    setError(null);
    try {
      const view = await finishOAuth(ch.id, zalo ? undefined : page);
      const name = zalo ? status?.name ?? '' : status?.pages.find((p) => p.id === page)?.name ?? '';
      setNotice(
        zalo
          ? t(view.missing_secrets.length > 0 ? 'channels.oauth.zaloDoneKey' : 'channels.oauth.zaloDone', { name })
          : t('channels.oauth.messengerDone', { name }),
      );
      setStatus(null);
      await onChanged();
      await load();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  const redirect = status?.redirect_url ?? null;
  const ready = status?.status === 'ready';
  const failed = status?.status === 'failed';
  const canStart = Boolean(redirect) && (hasApp || (appId.trim() !== '' && appSecret.trim() !== ''));

  return (
    <section className="ch-oauth" aria-label={t('channels.oauth.title')}>
      <h3>{t('channels.oauth.title')}</h3>
      <p className="muted conn-sub">{t(zalo ? 'channels.oauth.zaloHelp' : 'channels.oauth.messengerHelp')}</p>
      {!redirect && status !== null && <p className="conn-warn">{t('channels.oauth.needPublic')}</p>}
      {redirect && (
        <div className="ch-field">
          <span className="ch-field-label">{t(zalo ? 'channels.oauth.redirectZalo' : 'channels.oauth.redirectFacebook')}</span>
          <p className="conn-where">
            <code>{redirect}</code>
            <button
              type="button"
              className="btn-icon"
              onClick={() => void copy(redirect)}
              aria-label={copied ? t('channels.copied') : t('channels.copy')}
              title={copied ? t('channels.copied') : t('channels.copy')}
            >
              {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
            </button>
          </p>
        </div>
      )}

      {ready && zalo && (
        <div className="ch-pair" role="status">
          <p>{t('channels.oauth.zaloReady', { name: status?.name || 'OA' })}</p>
          <button type="button" className="btn-primary" disabled={busy} onClick={() => void finish()}>
            {t('channels.oauth.save')}
          </button>
        </div>
      )}
      {ready && !zalo && (
        <fieldset className="ch-pair">
          <legend>{t('channels.oauth.pickPage')}</legend>
          {status?.pages.map((p) => (
            <label key={p.id} className="ch-check">
              <input type="radio" name={`page-${ch.id}`} checked={page === p.id} onChange={() => setPage(p.id)} />
              <span>{p.name || p.id}</span>
            </label>
          ))}
          <button type="button" className="btn-primary" disabled={busy || !page} onClick={() => void finish()}>
            {t('channels.oauth.connectPage')}
          </button>
        </fieldset>
      )}
      {failed && (
        <p className="error" role="alert">
          {status?.error === 'cancelled' ? t('channels.oauth.cancelled') : status?.error}
        </p>
      )}

      {!ready && redirect && (
        <div className="ch-fields">
          <div className="ch-field">
            <label htmlFor={`oa-${ch.id}-id`}>App ID</label>
            <input
              id={`oa-${ch.id}-id`}
              inputMode="numeric"
              autoComplete="off"
              spellCheck={false}
              maxLength={32}
              placeholder={hasApp ? t('channels.keepSaved') : ''}
              value={appId}
              onChange={(e) => setAppId(e.target.value)}
            />
          </div>
          <div className="ch-field">
            <label htmlFor={`oa-${ch.id}-secret`}>{zalo ? 'App secret key' : 'App secret'}</label>
            <input
              id={`oa-${ch.id}-secret`}
              type="password"
              autoComplete="off"
              spellCheck={false}
              maxLength={128}
              placeholder={hasApp ? t('channels.keepSaved') : ''}
              value={appSecret}
              onChange={(e) => setAppSecret(e.target.value)}
            />
          </div>
          {zalo && (
            <div className="ch-field">
              <label htmlFor={`oa-${ch.id}-key`}>OA secret key</label>
              <input
                id={`oa-${ch.id}-key`}
                type="password"
                autoComplete="off"
                spellCheck={false}
                maxLength={128}
                value={oaKey}
                onChange={(e) => setOaKey(e.target.value)}
              />
              <small className="ch-hint">{t('channels.oauth.oaKeyHint')}</small>
            </div>
          )}
        </div>
      )}

      {asking && (
        <TotpPrompt
          mode="secret"
          title={t('channels.oauth.confirm', { channel: ch.label })}
          help={t('channels.totpHelp')}
          confirmLabel={t(zalo ? 'channels.oauth.zaloButton' : 'channels.oauth.facebookButton')}
          busy={busy}
          error={error}
          onConfirm={(code) => void start(code)}
          onCancel={() => {
            setAsking(false);
            setError(null);
          }}
        />
      )}
      {notice && (
        <p className="ch-notice" role="status">
          {notice}
        </p>
      )}
      {error && !asking && (
        <p className="error conn-error" role="alert">
          {error}
        </p>
      )}
      <div className="ch-actions">
        {(ready || status?.status === 'waiting' || failed) && (
          <button
            type="button"
            className="btn-soft"
            disabled={busy}
            onClick={() => void cancelOAuth(ch.id).then(load)}
          >
            {t('channels.cancel')}
          </button>
        )}
        {!ready && (
          <button
            type="button"
            className="btn-primary"
            disabled={busy || asking || !canStart}
            onClick={() => {
              setError(null);
              setAsking(true);
            }}
          >
            {t(zalo ? 'channels.oauth.zaloButton' : 'channels.oauth.facebookButton')}
          </button>
        )}
      </div>
    </section>
  );
}
