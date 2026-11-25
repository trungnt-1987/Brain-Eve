// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Account, under System in the sidebar: who is signed in, and sign-out. Password, TOTP and
// device settings join it in a later step of the redesign.
import { LogOut } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import type { SessionInfo } from '../api';

export function AccountPage({ session, onSignOut }: { session: SessionInfo; onSignOut: () => void }) {
  const { t } = useTranslation();
  const role = t(`shell.role.${session.role === 'owner' ? 'owner' : 'other'}`);
  return (
    <div className="page">
      <section className="panel" aria-labelledby="acct-who">
        <div className="acct-card">
          <span className="acct-avatar" aria-hidden="true">
            {session.username.slice(0, 1).toUpperCase()}
          </span>
          <div className="acct-name">
            <b id="acct-who">{session.username}</b>
            <small>{role}</small>
          </div>
          <button type="button" className="btn-soft acct-out" onClick={onSignOut}>
            <LogOut aria-hidden="true" />
            {t('home.logout')}
          </button>
        </div>
        <p className="muted">{t('account.later')}</p>
      </section>
    </div>
  );
}
