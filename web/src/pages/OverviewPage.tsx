// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Landing screen after sign-in. The widgets (today's reminders, items to handle, chatbot and
// system status) come in a later step of the redesign; for now it greets and links onward.
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import type { SessionInfo } from '../api';
import { SCREENS } from '../shell/nav';

const QUICK = SCREENS.filter((s) => !s.planned && !['overview', 'settings', 'account'].includes(s.id));

export function OverviewPage({ session }: { session: SessionInfo }) {
  const { t } = useTranslation();
  return (
    <div className="page">
      <section className="panel">
        <h2 className="page-title">{t('home.welcome', { username: session.username })}</h2>
        <p className="muted">{t('overview.lead')}</p>
        <ul className="quick-links">
          {QUICK.map(({ id, path, icon: Icon }) => (
            <li key={id}>
              <Link to={path}>
                <Icon aria-hidden="true" />
                <span>{t(`nav.${id}`)}</span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
