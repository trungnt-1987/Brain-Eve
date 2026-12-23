// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Truy cập từ xa (v0.1.0, as ma_nguon-mau's "Remote access"): reach Eve from anywhere
// through a Cloudflare Tunnel, turned on here instead of editing files on the server. Quick mode
// needs no account; own-domain mode takes the tunnel token Cloudflare shows. Turning it on asks
// for the password or PIN; the token is never shown again.
import { Check, Copy, Globe } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { TotpPrompt } from '../../components/TotpPrompt';
import { PageNote } from '../../shell/phone/PhoneBar';
import { useKept, useKeptNote } from '../../ui/useKept';
import { disableRemote, enableRemote, getRemote, type RemoteAccess } from './api';
import './i18n';
import './remote.css';

const POLL_MS = 3000;

export function RemoteAccessPage() {
  const { t } = useTranslation();
  const [data, setData] = useState<RemoteAccess | null>(null);
  const [mode, setMode] = useKept<'quick' | 'token'>('remote.mode', 'quick');
  const [token, setToken] = useKept('remote.token', '');
  const [host, setHost] = useKept('remote.host', '');
  const [asking, setAsking] = useKept('remote.asking', false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('remote.mode.error', null);
  const [notice, setNotice] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  // Read now and again every few seconds while the tunnel is starting (the address comes later).
  const waiting = data?.enabled === true && data.state !== 'connected';
  useEffect(() => {
    let alive = true;
    const load = () =>
      getRemote().then(
        (found) => {
          if (!alive) return;
          setData(found);
          setMode((m) => (found.enabled ? found.mode : m));
        },
        () => undefined,
      );
    void load();
    const timer = waiting ? window.setInterval(() => void load(), POLL_MS) : undefined;
    return () => {
      alive = false;
      if (timer !== undefined) window.clearInterval(timer);
    };
  }, [setMode, waiting]);

  function message(err: unknown): string {
    if (!(err instanceof ApiError)) return t('channels.failed', { defaultValue: 'Error' });
    if (err.code === 'wrong_secret') return t('totp.wrongSecret');
    if (err.code === 'account_locked') return t('totp.locked');
    if (/no tunnel token found/.test(err.message)) return t('remote.err.noToken');
    if (/paste the Cloudflare tunnel token/.test(err.message)) return t('remote.err.needToken');
    if (/hostname/.test(err.message)) return t('remote.err.host');
    return err.message;
  }

  async function turnOn(code: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const found = await enableRemote({
        mode,
        token: mode === 'token' ? token.trim() || undefined : undefined,
        hostname: mode === 'token' ? host.trim() || undefined : undefined,
        code,
      });
      setData(found);
      setToken('');
      setAsking(false);
      setNotice(t('remote.on'));
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function turnOff() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      setData(await disableRemote());
      setNotice(t('remote.off'));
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

  if (data === null) return <p className="muted">…</p>;
  if (!data.available) return <p className="muted">{t('remote.unavailable')}</p>;

  const changed = data.enabled && (mode !== data.mode || token.trim() !== '' || host.trim() !== '');
  const needsToken = mode === 'token' && !data.has_token && token.trim() === '';

  return (
    <div className="ra">
      {data.fixed_url && <p className="conn-warn">{t('remote.fixed', { url: data.fixed_url })}</p>}

      <section className="panel ra-status" aria-label={t('remote.address')}>
        <p className="ra-state">
          <Globe aria-hidden="true" />
          <span className={`ra-dot ra-${data.state}`} aria-hidden="true" />
          <strong>{t(`remote.state.${data.state}`)}</strong>
        </p>
        {data.url && (
          <p className="conn-where">
            <span className="muted">{t('remote.address')}:</span>{' '}
            <a href={data.url} target="_blank" rel="noreferrer noopener">
              {data.url}
            </a>
            <button
              type="button"
              className="btn-icon"
              onClick={() => void copy(data.url ?? '')}
              aria-label={copied ? t('remote.copied') : t('remote.copy')}
              title={copied ? t('remote.copied') : t('remote.copy')}
            >
              {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
            </button>
          </p>
        )}
        {data.enabled && data.state === 'connected' && !data.url && <p className="muted">{t('remote.noAddress')}</p>}
        {data.state === 'error' && data.error && (
          <p className="error" role="alert">
            {data.error}
          </p>
        )}
      </section>

      <fieldset className="panel ra-modes">
        <legend>{t('remote.mode')}</legend>
        <label className="ra-mode">
          <input type="radio" name="ra-mode" checked={mode === 'quick'} onChange={() => setMode('quick')} />
          <span>
            <strong>{t('remote.quick')}</strong>
            <small className="muted">{t('remote.quickHelp')}</small>
          </span>
        </label>
        <label className="ra-mode">
          <input type="radio" name="ra-mode" checked={mode === 'token'} onChange={() => setMode('token')} />
          <span>
            <strong>{t('remote.token')}</strong>
            <small className="muted">{t('remote.tokenHelp')}</small>
          </span>
        </label>
        {mode === 'token' && (
          <div className="ra-fields">
            <label className="ra-field">
              <span>{t('remote.tokenField')}</span>
              <textarea
                rows={2}
                spellCheck={false}
                autoComplete="off"
                maxLength={8192}
                placeholder={data.has_token ? t('remote.tokenSaved') : 'eyJ...'}
                value={token}
                onChange={(e) => setToken(e.target.value)}
              />
            </label>
            <label className="ra-field">
              <span>{t('remote.hostField')}</span>
              <input
                type="text"
                spellCheck={false}
                autoComplete="off"
                maxLength={253}
                placeholder={data.hostname || 'eve.example.com'}
                value={host}
                onChange={(e) => setHost(e.target.value)}
              />
              <small className="muted">{t('remote.hostHint')}</small>
            </label>
          </div>
        )}
      </fieldset>

      <PageNote text={t('remote.safety')}>
        <p className="muted">{t('remote.safety')}</p>
      </PageNote>

      {asking && (
        <TotpPrompt
          mode="secret"
          title={t('remote.confirm')}
          help={t('remote.confirmHelp')}
          confirmLabel={data.enabled ? t('remote.apply') : t('remote.turnOn')}
          busy={busy}
          error={error}
          onConfirm={(code) => void turnOn(code)}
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
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="ra-actions">
        {data.enabled && (
          <button type="button" className="secondary" disabled={busy} onClick={() => void turnOff()}>
            {t('remote.turnOff')}
          </button>
        )}
        {(!data.enabled || changed) && (
          <button
            type="button"
            disabled={busy || asking || needsToken}
            onClick={() => {
              setError(null);
              setAsking(true);
            }}
          >
            {data.enabled ? t('remote.apply') : t('remote.turnOn')}
          </button>
        )}
      </div>
    </div>
  );
}
