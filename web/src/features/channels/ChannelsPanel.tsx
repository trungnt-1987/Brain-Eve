// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import {
  type ChannelInfo,
  listChannels,
  type PairingCode,
  registerWebhook,
  rotatePath,
  setChannelEnabled,
  startPairing,
  unpairChannel,
} from './api';
import { ZaloSession } from './ZaloSession';
import './channels.css';
import './i18n';

/** Messaging channels: switch, pairing, webhook (EVE-046..052). */
export function ChannelsPanel() {
  const { t } = useTranslation();
  const [channels, setChannels] = useState<ChannelInfo[]>([]);
  const [pairing, setPairing] = useState<PairingCode | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setChannels(await listChannels());
  }, []);

  useEffect(() => {
    let active = true;
    listChannels()
      .then((rows) => {
        if (active) setChannels(rows);
      })
      .catch(() => {
        if (active) setError(t('channels.loadFailed'));
      });
    return () => {
      active = false;
    };
  }, [t]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('channels.loadFailed'));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="tools-panel">
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <section aria-labelledby="channels-title">
        <h2 id="channels-title">{t('channels.title')}</h2>
        <p className="muted">{t('channels.help')}</p>
        {pairing && (
          <p role="status">
            {t('channels.pairHint')} <code>/pair {pairing.code}</code>
          </p>
        )}
        {channels.map((ch) => (
          <article key={ch.id} className="channel" aria-label={ch.label}>
            <h3>{ch.label}</h3>
            {!ch.available ? (
              <p className="muted">
                {t('channels.notAvailable')}
                {ch.unavailable_reason ? `: ${ch.unavailable_reason}` : ''}
              </p>
            ) : (
              <>
                <label>
                  <input
                    type="checkbox"
                    checked={ch.enabled}
                    disabled={busy}
                    onChange={(e) => void run(() => setChannelEnabled(ch.id, e.target.checked))}
                  />{' '}
                  {ch.enabled ? t('channels.on') : t('channels.off')}
                </label>
                {ch.id === 'zalo_personal' && <ZaloSession channelId={ch.id} enabled={ch.enabled} />}
                {ch.missing_secrets.length > 0 && (
                  <p className="muted">
                    {t('channels.missing')} <code>{ch.missing_secrets.join(', ')}</code>
                  </p>
                )}
                <p>
                  {t('channels.owner')}:{' '}
                  {ch.owner_bound
                    ? `${t('channels.paired')}${ch.owner_label ? ` (${ch.owner_label})` : ''}`
                    : t('channels.notPaired')}
                </p>
                <p className="muted">
                  {t('channels.webhookUrl')}: {ch.webhook_url ?? t('channels.noPublicUrl')}
                </p>
                <p className="muted">
                  {t('channels.stats', {
                    received: ch.received_count,
                    rejected: ch.rejected_count,
                  })}
                </p>
                <div className="row">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        setPairing(await startPairing(ch.id));
                      })
                    }
                  >
                    {t('channels.pair')}
                  </button>
                  {ch.owner_bound && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        if (window.confirm(t('channels.unpairConfirm', { label: ch.label })))
                          void run(() => unpairChannel(ch.id));
                      }}
                    >
                      {t('channels.unpair')}
                    </button>
                  )}
                  {ch.auto_webhook && (
                    <button
                      type="button"
                      disabled={busy || !ch.webhook_url}
                      onClick={() => void run(() => registerWebhook(ch.id))}
                    >
                      {t('channels.webhook')}
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      if (window.confirm(t('channels.rotateConfirm', { label: ch.label })))
                        void run(() => rotatePath(ch.id));
                    }}
                  >
                    {t('channels.rotate')}
                  </button>
                </div>
              </>
            )}
          </article>
        ))}
      </section>
    </div>
  );
}
