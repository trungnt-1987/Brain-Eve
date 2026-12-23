// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kết nối nhanh" of Zalo OA (v0.1.0, as in ma_nguon-mau): the owner types the app's id and
// secret, confirms with the password or PIN, allows Eve on Zalo's own page and comes back here.
// Eve then has the tokens; one more click stores them. No token is ever shown or sent to the
// browser. (Messenger is no owner channel any more: Pages connect in "Kết nối Meta".)
import { Check, Copy } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { TotpPrompt } from '../../components/TotpPrompt';
import { ApiError } from '../../api';
import { type ChannelInfo, cancelOAuth, finishOAuth, getOAuth, type OAuthStatus, startOAuth } from './api';
import { openConnectWindow } from '../../ui/connectWindow';
import { useUnsaved } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';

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
  const [status, setStatus] = useState<OAuthStatus | null>(null);
  const [appId, setAppId] = useKept(`oauth.${ch.id}.appId`, '');
  const [appSecret, setAppSecret] = useKept(`oauth.${ch.id}.secret`, '');
  const [oaKey, setOaKey] = useKept(`oauth.${ch.id}.oaKey`, '');
  const [asking, setAsking] = useKept(`oauth.${ch.id}.asking`, false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`oauth.${ch.id}.appId.error`, () =>
    readReturn(ch.id) === 'expired' ? t('channels.oauth.expired') : null,
  );
  const [notice, setNotice] = useState<string | null>(null);
  // Coming back from the sign-in loads the page anew: what stands here is not on the server.
  useUnsaved([appId, appSecret, oaKey].some((text) => text.trim() !== ''));
  const [copied, setCopied] = useState(false);

  const load = useCallback(
    () =>
      getOAuth(ch.id).then(
        (found) => setStatus(found),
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
        oa_secret_key: oaKey.trim() || undefined,
        code,
      });
      openConnectWindow(authorization_url, () => setBusy(false));
    } catch (err) {
      setError(message(err));
      setBusy(false);
    }
  }

  async function finish() {
    setBusy(true);
    setError(null);
    try {
      const view = await finishOAuth(ch.id);
      const name = status?.name ?? '';
      setNotice(t(view.missing_secrets.length > 0 ? 'channels.oauth.zaloDoneKey' : 'channels.oauth.zaloDone', { name }));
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
      <p className="muted conn-sub">{t('channels.oauth.zaloHelp')}</p>
      {!redirect && status !== null && <p className="conn-warn">{t('channels.oauth.needPublic')}</p>}
      {redirect && (
        <div className="ch-field">
          <span className="ch-field-label">{t('channels.oauth.redirectZalo')}</span>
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

      {ready && (
        <div className="ch-pair" role="status">
          <p>{t('channels.oauth.zaloReady', { name: status?.name || 'OA' })}</p>
          <button type="button" disabled={busy} onClick={() => void finish()}>
            {t('channels.oauth.save')}
          </button>
        </div>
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
            <label htmlFor={`oa-${ch.id}-secret`}>App secret key</label>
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
        </div>
      )}

      {asking && (
        <TotpPrompt
          mode="secret"
          title={t('channels.oauth.confirm', { channel: ch.label })}
          help={t('channels.totpHelp')}
          confirmLabel={t('channels.oauth.zaloButton')}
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
            className="secondary"
            disabled={busy}
            onClick={() => void cancelOAuth(ch.id).then(load)}
          >
            {t('channels.cancel')}
          </button>
        )}
        {!ready && (
          <button
            type="button"
            disabled={busy || asking || !canStart}
            onClick={() => {
              setError(null);
              setAsking(true);
            }}
          >
            {t('channels.oauth.zaloButton')}
          </button>
        )}
      </div>
    </section>
  );
}
