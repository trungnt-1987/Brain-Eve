// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { getSession, logout, type SessionInfo } from './api';
import { BrowserRouter } from 'react-router';

import { LanguageSwitch } from './components/LanguageSwitch';
import { LoginPage } from './pages/LoginPage';
import { AppShell } from './shell/AppShell';

type State = { kind: 'loading' } | { kind: 'anonymous' } | { kind: 'signed-in'; session: SessionInfo };

export function App() {
  const { t } = useTranslation();
  const [state, setState] = useState<State>({ kind: 'loading' });

  useEffect(() => {
    let active = true;
    getSession()
      .then((session) => {
        if (active) setState(session ? { kind: 'signed-in', session } : { kind: 'anonymous' });
      })
      .catch(() => {
        if (active) setState({ kind: 'anonymous' });
      });
    return () => {
      active = false;
    };
  }, []);

  async function signOut() {
    try {
      await logout();
    } finally {
      setState({ kind: 'anonymous' });
    }
  }

  if (state.kind === 'signed-in') {
    return (
      <BrowserRouter>
        <AppShell session={state.session} onSignOut={signOut} />
      </BrowserRouter>
    );
  }

  return (
    <div className="shell">
      <header className="shell-head">
        <strong>{t('app.name')}</strong>
        <span className="tagline">{t('app.tagline')}</span>
        <LanguageSwitch />
      </header>
      {state.kind === 'loading' && <p>{t('common.loading')}</p>}
      {state.kind === 'anonymous' && (
        <LoginPage onSignedIn={(session) => setState({ kind: 'signed-in', session })} />
      )}
    </div>
  );
}
