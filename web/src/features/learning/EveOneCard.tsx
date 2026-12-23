// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Cập nhật dự án EveOne" (v0.1.2): the daily copy of eveone.vn into wiki/eveone/, off until
// the owner turns it on. No review, so the card says what that means.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { type EveOneSync, getEveOne, setEveOne } from '../../learningApi';
import { formatDateTime } from '../../ui/datetime';
import { PhoneFold } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import { runJob } from '../tasks/api';

export function EveOneCard() {
  const { t } = useTranslation();
  const phone = usePhone();
  const [info, setInfo] = useState<EveOneSync | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getEveOne()
      .then((i) => active && setInfo(i))
      .catch(() => active && setInfo(null));
    return () => {
      active = false;
    };
  }, []);

  async function act(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      setInfo(await getEveOne());
    } catch (err) {
      setError(t('learn.activity.failed', { message: err instanceof Error ? err.message : String(err) }));
    } finally {
      setBusy(false);
    }
  }

  if (!info) return null;
  const jobId = info.job_id;
  const card = (
    <section className="lrn-card" aria-labelledby="lrn-eveone-title">
      <div className="lrn-card-head">
        <h3 id="lrn-eveone-title">{t('learn.l2.eveone')}</h3>
        {jobId && info.on && (
          <div className="lrn-loop-actions">
            <button type="button" className="btn" disabled={busy} onClick={() => void act(() => runJob(jobId))}>
              {busy ? t('learn.l2.curatorRunning') : t('learn.l2.curatorRun')}
            </button>
          </div>
        )}
      </div>
      <label className="lrn-kind">
        <input type="checkbox" checked={info.on} disabled={busy} onChange={(e) => void act(() => setEveOne(e.target.checked))} />
        <span>{t('learn.l2.eveoneOn')}</span>
      </label>
      <p className="lrn-meta">{t('learn.l2.eveoneHint')}</p>
      {info.last_run_at && (
        <p className="lrn-meta">
          {t('learn.l2.curatorLast', { when: formatDateTime(info.last_run_at) })}
          {info.last_status && ` · ${t(`learn.l2.eveoneStatus.${info.last_status}`, { defaultValue: info.last_status })}`}
        </p>
      )}
      {info.last_error && <p className="lrn-meta lrn-log-error">{info.last_error}</p>}
      {error && (
        <p className="lrn-note lrn-note-bad" role="status">
          {error}
        </p>
      )}
    </section>
  );
  return phone ? (
    <PhoneFold title={t('learn.l2.eveone')} value={t(info.on ? 'learn.phone.yes' : 'learn.phone.no')}>
      {card}
    </PhoneFold>
  ) : (
    card
  );
}
