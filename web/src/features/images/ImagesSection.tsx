// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Tạo ảnh (v0.0.3 Đợt 5, 5D): how many pictures one Brain may draw a day (K2, 0 turns
// drawing off) and the quality used when a drawing does not pick one. Drawing uses the ChatGPT
// account signed in on Models; the section says whether one is.
import { useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { getImageSettings, type ImageSettings, type ImagesView, saveImageSettings } from '../../api';
import { PageNote } from '../../shell/phone/PhoneBar';
import { useKept } from '../../ui/useKept';
import { Row, Rows, Segmented, useRowStatus } from '../settings/parts';

const MAX_DAILY = 500;

export function ImagesSection() {
  const { t } = useTranslation();
  const [view, setView] = useState<ImagesView | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    getImageSettings().then(
      (got) => live && setView(got),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, []);

  return (
    <section className="panel set-images" aria-labelledby="set-images">
      <h2 className="page-title" id="set-images">
        {t('images.section')}
      </h2>
      <PageNote text={t('images.lead')}>
        <p className="muted">{t('images.lead')}</p>
      </PageNote>
      {!view && !failed && <p className="muted">{t('common.loading')}</p>}
      {failed && (
        <p className="error" role="alert">
          {t('images.loadError')}
        </p>
      )}
      {view && <ImagesForm view={view} onView={setView} />}
    </section>
  );
}

function ImagesForm({ view, onView }: { view: ImagesView; onView: (view: ImagesView) => void }) {
  const { t } = useTranslation();
  const s = view.settings;
  const [dailyStatus, setDailyStatus] = useRowStatus();
  const [qualityStatus, setQualityStatus] = useRowStatus();
  const [daily, setDaily] = useKept('images.daily', String(s.daily_max));
  const [busy, setBusy] = useState(false);
  const ids = { daily: useId(), quality: useId(), account: useId() };

  async function save(patch: Partial<ImageSettings>, show: (status: { ok: boolean; text: string } | null) => void) {
    setBusy(true);
    try {
      const next = await saveImageSettings({ ...s, ...patch });
      onView(next);
      setDaily(String(next.settings.daily_max));
      show({ ok: true, text: t('images.saved') });
    } catch {
      show({ ok: false, text: t('images.saveError') });
    } finally {
      setBusy(false);
    }
  }

  function saveDaily() {
    // An emptied box is no number: Number('') is 0, which would switch pictures off (QA1-05).
    const value = daily.trim() ? Number(daily) : NaN;
    if (!Number.isInteger(value) || value < 0 || value > MAX_DAILY) {
      setDailyStatus({ ok: false, text: t('images.dailyBad', { max: MAX_DAILY }) });
      return;
    }
    if (value !== s.daily_max) void save({ daily_max: value }, setDailyStatus);
  }

  return (
    <Rows>
      <Row
        label={t('images.account.label')}
        hint={
          view.available ? (
            t('images.account.ready')
          ) : (
            <>
              {t('images.account.missing')} <Link to="/settings/models">{t('images.account.link')}</Link>
            </>
          )
        }
        where="server"
        status={null}
        labelId={ids.account}
      >
        <span className="set-text" aria-labelledby={ids.account}>
          {view.settings.daily_max === 0
            ? t('images.usedOff')
            : t('images.used', { used: view.used_today, max: view.settings.daily_max })}
        </span>
      </Row>
      <Row label={t('images.daily.label')} hint={t('images.daily.hint')} where="server" status={dailyStatus} labelId={ids.daily}>
        <input
          type="number"
          className="set-number"
          min={0}
          max={MAX_DAILY}
          step={1}
          inputMode="numeric"
          aria-labelledby={ids.daily}
          value={daily}
          disabled={busy}
          onChange={(e) => setDaily(e.target.value)}
          onBlur={saveDaily}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              saveDaily();
            }
          }}
        />
      </Row>
      <Row label={t('images.quality.label')} hint={t('images.quality.hint')} where="server" status={qualityStatus} labelId={ids.quality}>
        <Segmented
          name="images-quality"
          labelId={ids.quality}
          value={s.quality}
          disabled={busy}
          options={(['low', 'medium', 'high'] as const).map((q) => ({ value: q, label: t(`images.qualities.${q}`) }))}
          onChange={(q) => void save({ quality: q }, setQualityStatus)}
        />
      </Row>
    </Rows>
  );
}
