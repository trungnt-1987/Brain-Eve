// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { type ChannelSession, getSession, loginChannel, logoutChannel } from './api';

const POLL_MS = 3000;
const MAX_POLLS = 100; // about 5 minutes; a QR expires long before that
const ACTIVE = new Set(['unknown', 'qr', 'scanned']);

/** Zalo personal login: QR code from the sidecar, polled while a login runs (EVE-051). */
export function ZaloSession({ channelId, enabled }: { channelId: string; enabled: boolean }) {
  const { t } = useTranslation();
  const [session, setSession] = useState<ChannelSession | null>(null);
  const [polling, setPolling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);

  const refresh = useCallback(async () => {
    const next = await getSession(channelId, true);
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
    let polls = 0;
    const timer = window.setInterval(() => {
      polls += 1;
      if (polls > MAX_POLLS) {
        setPolling(false);
        return;
      }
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
      {!enabled && <p className="hint">{t('channels.zalo.enableFirst')}</p>}
      <div className="conn-actions">
        {enabled && (state === 'logged_out' || state === 'unknown') && (
          <button type="button" className="btn-primary" onClick={() => void run(() => loginChannel(channelId), true)}>
            {t('channels.zalo.login')}
          </button>
        )}
        {state !== 'logged_out' && !asking && (
          <button type="button" className="btn-soft" onClick={() => setAsking(true)}>
            {t('channels.zalo.logout')}
          </button>
        )}
      </div>
      {asking && (
        <div className="conn-confirm" role="group" aria-label={t('channels.zalo.logout')}>
          <p>{t('channels.zalo.logoutAsk')}</p>
          <div className="conn-actions">
            <button type="button" className="btn-soft" onClick={() => setAsking(false)}>
              {t('channels.cancel')}
            </button>
            <button
              type="button"
              className="btn-danger"
              onClick={() => {
                setAsking(false);
                void run(() => logoutChannel(channelId), false);
              }}
            >
              {t('channels.zalo.logout')}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
