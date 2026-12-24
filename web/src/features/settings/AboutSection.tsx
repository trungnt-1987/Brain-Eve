// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Giới thiệu (v0.1.16, owner 18/12): back as the first section of Settings, above
// Models AI. The Eve Brain logo, the version and its release date, then the copyright (name,
// developer, email, website; owner 24/12) and license lines. No server details, no third-party list, no commit.
import { ExternalLink } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { EveLockup } from '../../shell/Logo';
import { Said } from '../../ui/Sheet';
import { formatDate } from '../../ui/datetime';
import { PhoneItem } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import { type AppVersion, getAppVersion } from './settingsApi';
import './i18n';

export const WEBSITE = 'https://eveone.vn';
/** Whose software this is (owner, 24/12); the setup for Windows says the same. */
const SOFTWARE = 'EveBrain';
const DEVELOPER = 'Ngô Thành Trung';
const EMAIL = 'info@eveone.vn';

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

  const phone = usePhone();
  const unknown = t('settings.about.unknown');
  const released = info?.released_at ? formatDate(info.released_at) : unknown;
  if (phone) {
    const value = (text: string) => <span className="ph-val">{text}</span>;
    return (
      <>
        <ul className="ph-list">
          <PhoneItem title={t('settings.about.version')} right={value(failed ? unknown : (info?.version ?? '…'))} />
          <PhoneItem title={t('settings.about.releasedOn')} right={value(released)} />
          <li className="ph-li plain">
            <a className="ph-main" href={WEBSITE} target="_blank" rel="noopener noreferrer">
              <b>Website</b>
            </a>
            {value(WEBSITE.replace('https://', ''))}
            <ExternalLink className="ph-go" aria-hidden="true" />
          </li>
        </ul>
        {failed && (
          <Said>
            <p className="error" role="alert">
              {t('settings.about.error')}
            </p>
          </Said>
        )}
        <h3 className="ph-h">{t('settings.about.rights')}</h3>
        <ul className="ph-list">
          <PhoneItem title={t('settings.about.name')} right={value(SOFTWARE)} />
          <PhoneItem title={t('settings.about.developer')} right={value(DEVELOPER)} />
          <li className="ph-li plain">
            <a className="ph-main" href={`mailto:${EMAIL}`}>
              <b>Email</b>
            </a>
            {value(EMAIL)}
          </li>
          <PhoneItem title={t('settings.about.license')} right={value('MIT')} />
          <PhoneItem title={t('settings.about.source')} sub={t('settings.about.sourceText')} wrap />
        </ul>
      </>
    );
  }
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
      </div>
      <div className="about-card">
        <h3 className="set-group">{t('settings.about.rights')}</h3>
        <dl className="about-facts">
          <div className="about-fact">
            <dt>{t('settings.about.name')}</dt>
            <dd>{SOFTWARE}</dd>
          </div>
          <div className="about-fact">
            <dt>{t('settings.about.developer')}</dt>
            <dd>{DEVELOPER}</dd>
          </div>
          <div className="about-fact">
            <dt>Email</dt>
            <dd>
              <a href={`mailto:${EMAIL}`}>{EMAIL}</a>
            </dd>
          </div>
          <div className="about-fact">
            <dt>Website</dt>
            <dd>
              <a href={WEBSITE} target="_blank" rel="noopener noreferrer">
                {WEBSITE}
              </a>
            </dd>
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
