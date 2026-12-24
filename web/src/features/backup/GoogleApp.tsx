// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Google app of the cloud backup, entered on the Backup screen (v0.1.0): the owner makes a
// free OAuth client in their own Google Cloud project and pastes its Client ID and Client secret
// here. The secret is write-only (never shown again) and saving asks for the password or PIN.
// A server whose .env already has the two values keeps working; what is entered here wins.
import { KeyRound } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { TotpPrompt } from '../../components/TotpPrompt';
import { useKept, useKeptNote } from '../../ui/useKept';
import { type CloudStatus, type CloudTarget, clearGoogleApp, setGoogleApp } from './api';
import '../../components/totp.css';
import './cloudI18n';

type Asking = 'save' | 'remove' | null;

function appError(err: unknown, t: (k: string) => string): string {
  if (err instanceof ApiError) {
    if (err.code === 'wrong_secret') return t('totp.wrongSecret');
    if (err.code === 'account_locked') return t('totp.locked');
    if (err.code === 'secret_required') return t('totp.wrongSecret');
    return err.message;
  }
  return t('cloud.failed');
}

export function GoogleApp({
  target,
  onChange,
}: {
  target: CloudTarget;
  onChange: (next: CloudStatus) => void;
}) {
  const { t } = useTranslation();
  const [asking, setAsking] = useKept<Asking>('google.app.asking', null);
  const [clientId, setClientId] = useKept('google.app.id', '');
  const [clientSecret, setClientSecret] = useKept('google.app.secret', '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('google.app.asking.error', null);
  const source = target.client_source || (target.available ? 'env' : '');

  async function confirm(secret: string) {
    setBusy(true);
    setError(null);
    try {
      onChange(asking === 'save' ? await setGoogleApp(clientId, clientSecret, secret) : await clearGoogleApp(secret));
      setAsking(null);
      setClientId('');
      setClientSecret('');
    } catch (err) {
      setError(appError(err, t));
    } finally {
      setBusy(false);
    }
  }

  function cancel() {
    setAsking(null);
    setError(null);
    setClientSecret('');
  }

  const ready = clientId.trim().length > 0 && clientSecret.trim().length > 0;
  return (
    <div className="cl-app">
      {source === 'ui' && (
        <small className="muted">{t('cloud.appFromUi', { id: target.client_id ?? '' })}</small>
      )}
      {source === 'env' && <small className="muted">{t('cloud.appFromEnv')}</small>}
      {source === '' && <small className="muted">{t('cloud.noApp', { label: target.label })}</small>}
      {!target.connected && asking === null && (
        <div className="cl-row">
          <button type="button" className="secondary" onClick={() => setAsking('save')}>
            <KeyRound aria-hidden="true" /> {t(source === '' ? 'cloud.appSet' : source === 'ui' ? 'cloud.appChange' : 'cloud.appOwn')}
          </button>
          {source === 'ui' && (
            <button type="button" className="secondary" onClick={() => setAsking('remove')}>
              {t('cloud.appRemove')}
            </button>
          )}
        </div>
      )}
      {target.connected && source !== '' && asking === null && (
        <small className="muted">{t('cloud.appDisconnectFirst')}</small>
      )}
      {asking === 'save' && (
        <>
          <details className="cl-guide" open>
            <summary>{t('cloud.guideTitle')}</summary>
            <ol>
              {[1, 2, 3, 4, 5].map((n) => (
                <li key={n}>{t(`cloud.guide${n}`)}</li>
              ))}
            </ol>
            <small className="muted">{t('cloud.guideNote')}</small>
          </details>
          <TotpPrompt
            mode="secret"
            title={t('cloud.appAsk')}
            help={t('cloud.appHelp')}
            confirmLabel={t('cloud.appSave')}
            busy={busy}
            error={error}
            ready={ready}
            onConfirm={(secret) => void confirm(secret)}
            onCancel={cancel}
          >
            <label className="totp-field">
              <span>{t('cloud.appId')}</span>
              <input
                autoComplete="off"
                spellCheck={false}
                maxLength={200}
                placeholder="123456-abc.apps.googleusercontent.com"
                value={clientId}
                onChange={(e) => setClientId(e.target.value)}
              />
            </label>
            <label className="totp-field">
              <span>{t('cloud.appSecret')}</span>
              <input
                type="password"
                autoComplete="new-password"
                spellCheck={false}
                maxLength={200}
                value={clientSecret}
                onChange={(e) => setClientSecret(e.target.value)}
              />
            </label>
          </TotpPrompt>
        </>
      )}
      {asking === 'remove' && (
        <TotpPrompt
          mode="secret"
          title={t('cloud.appRemoveAsk')}
          help={t('cloud.appRemoveHelp')}
          confirmLabel={t('cloud.appRemoveBtn')}
          busy={busy}
          error={error}
          onConfirm={(secret) => void confirm(secret)}
          onCancel={cancel}
        />
      )}
    </div>
  );
}
