// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Giới thiệu và giấy phép" (round 12 S7): the MIT license and the credit to the project Eve took
// ideas from (decision D1=A); read-only facts about the server; the third-party software with
// its licenses. Nothing here asks the Internet for updates. M12 (owner, 02/12): no longer its own
// Settings section but a folded panel at the foot of "Cập nhật" (version, commit and build date
// are in "Bản đang chạy" there).
import { useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';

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
  // An old link to /settings/about lands here with #about: open the panel.
  const opened = typeof window !== 'undefined' && window.location.hash === '#about' ? true : undefined;

  return (
    <details className="panel upd-about" id="about" open={opened}>
      <summary>
        <h2 id={`${id}-t`}>{t('settings.about.title')}</h2>
      </summary>
      <p className="muted">{t('settings.about.lead')}</p>
      <dl className="about-facts">
        <Fact name={t('settings.about.license')}>{t('settings.about.licenseText')}</Fact>
        <Fact name={t('settings.about.credit')}>{t('settings.about.creditText')}</Fact>
      </dl>

      <section aria-labelledby={`${id}-s`}>
        <h3 id={`${id}-s`}>{t('settings.about.server')}</h3>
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

      <section aria-labelledby={`${id}-p`}>
        <h3 id={`${id}-p`}>{t('settings.about.thirdParty')}</h3>
        <p className="muted">{t('settings.about.thirdLead')}</p>
        <h4 className="set-group">{t('settings.about.included')}</h4>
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
        <h4 className="set-group">{t('settings.about.web')}</h4>
        <PackageTable rows={WEB_PACKAGES.map((w) => ({ name: w.name, license: w.license }))} />
        <h4 className="set-group">{t('settings.about.serverLibs')}</h4>
        {info ? <PackageTable rows={info.packages} /> : <p className="muted">{failed ? t('settings.about.error') : '…'}</p>}
      </section>
    </details>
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
