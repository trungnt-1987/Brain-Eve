// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Giới thiệu (v0.1.16, owner 18/12): back as the first section of Settings, above
// Models AI. The Eve Brain logo, the version and its release date, the website, and the
// copyright and license lines. No server details, no third-party list, no commit.
import { Globe } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { EveLockup } from '../../shell/Logo';
import { formatDate } from '../../ui/datetime';
import { type AppVersion, getAppVersion } from './settingsApi';
import './i18n';

export const WEBSITE = 'https://eveone.vn';

export function AboutSection() {
  const { t } = useTranslation();
  const [info, setInfo] = useState<AppVersion | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    getAppVersion()
      .then((v) => live && setInfo(v))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, []);

  const unknown = t('settings.about.unknown');
  const released = info?.released_at ? formatDate(info.released_at) : unknown;
  return (
    <section className="panel set-about" aria-labelledby="set-about">
      <h2 className="page-title" id="set-about">
        {t('settings.sections.about')}
      </h2>
      <div className="about-card about-brand">
        <EveLockup />
        <p className="about-version">
          {failed ? (
            <span className="error" role="alert">
              {t('settings.about.error')}
            </span>
          ) : (
            <>
              {t('settings.about.version')} <b>{info ? info.version : '…'}</b>
              {info && ` · ${t('settings.about.released', { date: released })}`}
            </>
          )}
        </p>
        <p className="about-site">
          <Globe size={15} aria-hidden="true" />
          {t('settings.about.website')}{' '}
          <a href={WEBSITE} target="_blank" rel="noopener noreferrer">
            {WEBSITE}
          </a>
        </p>
      </div>
      <div className="about-card">
        <h3 className="set-group">{t('settings.about.rights')}</h3>
        <dl className="about-facts">
          <div className="about-fact">
            <dt>{t('settings.about.info')}</dt>
            <dd>{t('settings.about.infoText')}</dd>
          </div>
          <div className="about-fact">
            <dt>{t('settings.about.license')}</dt>
            <dd>MIT</dd>
          </div>
          <div className="about-fact">
            <dt>{t('settings.about.source')}</dt>
            <dd>{t('settings.about.sourceText')}</dd>
          </div>
        </dl>
      </div>
    </section>
  );
}
