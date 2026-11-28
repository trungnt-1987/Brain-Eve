// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Giới thiệu (round 12 S7): version, commit and build date; the MIT license and the
// credit to the project Eve took ideas from (decision D1=A); read-only facts about the server;
// the third-party software with its licenses. Nothing here asks the Internet for updates.
import { useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { formatDateTime } from '../../ui/datetime';
import { useDisplay } from '../../ui/display';
import { type AboutInfo, getAbout } from './settingsApi';
import { INCLUDED, WEB_PACKAGES } from './thirdParty';
import './i18n';

function Fact({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div className="about-fact">
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

export function AboutSection() {
  const { t } = useTranslation();
  useDisplay();
  const id = useId();
  const [info, setInfo] = useState<AboutInfo | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    getAbout()
      .then((about) => live && setInfo(about))
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, []);

  const unknown = t('settings.about.unknown');

  return (
    <>
      <section className="panel set-section" aria-labelledby={`${id}-t`}>
        <h2 className="page-title" id={`${id}-t`}>
          {t('settings.about.title')}
        </h2>
        <p className="muted">{t('settings.about.lead')}</p>
        <dl className="about-facts">
          <Fact name={t('settings.about.version')}>{info?.version ?? (failed ? unknown : '…')}</Fact>
          <Fact name={t('settings.about.commit')}>{info ? (info.commit ? <code>{info.commit}</code> : unknown) : '…'}</Fact>
          <Fact name={t('settings.about.built')}>
            {info ? (info.built_at ? formatDateTime(info.built_at) : unknown) : '…'}
          </Fact>
          <Fact name={t('settings.about.license')}>{t('settings.about.licenseText')}</Fact>
          <Fact name={t('settings.about.credit')}>{t('settings.about.creditText')}</Fact>
        </dl>
      </section>

      <section className="panel set-section" aria-labelledby={`${id}-s`}>
        <h2 id={`${id}-s`}>{t('settings.about.server')}</h2>
        <p className="muted">{t('settings.about.serverLead')}</p>
        {!info && !failed && (
          <p className="muted" role="status">
            {t('settings.about.loading')}
          </p>
        )}
        {failed && (
          <p className="error" role="alert">
            {t('settings.about.error')}
          </p>
        )}
        {info && (
          <dl className="about-facts">
            <Fact name={t('settings.about.zone')}>{info.server_timezone}</Fact>
            <Fact name={t('settings.about.brains')}>{info.brains.length}</Fact>
            <Fact name={t('settings.about.coreDb')}>
              <code>{info.core_revision ?? unknown}</code>
            </Fact>
            {info.brains.map((brain) => (
              <Fact key={brain.id} name={t('settings.about.brainDb', { name: brain.label })}>
                <code>{brain.revision ?? unknown}</code>
              </Fact>
            ))}
            <Fact name={t('settings.about.python')}>{info.python}</Fact>
          </dl>
        )}
      </section>

      <section className="panel set-section" aria-labelledby={`${id}-p`}>
        <h2 id={`${id}-p`}>{t('settings.about.thirdParty')}</h2>
        <p className="muted">{t('settings.about.thirdLead')}</p>
        <h3 className="set-group">{t('settings.about.included')}</h3>
        <ul className="about-works">
          {INCLUDED.map((work) => (
            <li key={work.name}>
              <b>{work.name}</b>
              {work.by && <span className="muted"> · {work.by}</span>}
              <span className="about-lic">{work.license}</span>
              {work.text && (
                <a href={work.text} target="_blank" rel="noopener noreferrer">
                  {t('settings.about.fullText')}
                </a>
              )}
            </li>
          ))}
        </ul>
        <h3 className="set-group">{t('settings.about.web')}</h3>
        <PackageTable rows={WEB_PACKAGES.map((w) => ({ name: w.name, license: w.license }))} />
        <h3 className="set-group">{t('settings.about.serverLibs')}</h3>
        {info ? <PackageTable rows={info.packages} /> : <p className="muted">{failed ? t('settings.about.error') : '…'}</p>}
      </section>
    </>
  );
}

function PackageTable({ rows }: { rows: { name: string; version?: string; license: string | null }[] }) {
  const { t } = useTranslation();
  const versions = rows.some((r) => r.version);
  return (
    <div className="about-table">
      <table>
        <thead>
          <tr>
            <th scope="col">{t('settings.about.name')}</th>
            {versions && <th scope="col">{t('settings.about.ver')}</th>}
            <th scope="col">{t('settings.about.lic')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.name}>
              <td>{row.name}</td>
              {versions && <td>{row.version}</td>}
              <td>{row.license ?? t('settings.about.unknown')}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
