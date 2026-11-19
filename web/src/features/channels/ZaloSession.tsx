// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { type ChannelSession, getSession, loginChannel, logoutChannel } from './api';

const POLL_MS = 3000;
const ACTIVE = new Set(['unknown', 'qr', 'scanned']);

/** Zalo personal login: QR code from the sidecar, polled while a login runs (EVE-051). */
export function ZaloSession({ channelId }: { channelId: string }) {
  const { t } = useTranslation();
  const [session, setSession] = useState<ChannelSession | null>(null);
  const [polling, setPolling] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const next = await getSession(channelId);
    setSession(next);
    if (!ACTIVE.has(next.state)) setPolling(false);
  }, [channelId]);

  useEffect(() => {
    let active = true;
    getSession(channelId)
      .then((next) => {
        if (active) setSession(next);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [channelId]);

  useEffect(() => {
    if (!polling) return undefined;
    const timer = window.setInterval(() => {
      refresh().catch(() => setPolling(false));
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [polling, refresh]);

  async function run(action: () => Promise<ChannelSession>, poll: boolean) {
    setError(null);
    try {
      setSession(await action());
      setPolling(poll);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    }
  }

  const state = session?.state ?? 'unknown';
  return (
    <div className="zalo-session">
      <p className="warning">{t('channels.zalo.warn')}</p>
      <p role="status">
        {t('channels.zalo.state', { state: t(`channels.zalo.states.${state}`) })}
        {session?.display_name ? ` (${session.display_name})` : ''}
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {state === 'qr' && session?.qr && (
        <figure>
          <img src={session.qr} alt={t('channels.zalo.qrAlt')} width={220} height={220} />
          <figcaption>{t('channels.zalo.scan')}</figcaption>
        </figure>
      )}
      <div className="row">
        {state !== 'logged_in' && (
          <button type="button" onClick={() => void run(() => loginChannel(channelId), true)}>
            {t('channels.zalo.login')}
          </button>
        )}
        {state === 'logged_in' && (
          <button
            type="button"
            onClick={() => {
              if (window.confirm(t('channels.zalo.logoutConfirm')))
                void run(() => logoutChannel(channelId), false);
            }}
          >
            {t('channels.zalo.logout')}
          </button>
        )}
      </div>
    </div>
  );
}
