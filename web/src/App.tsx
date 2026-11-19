// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { getSession, logout, type SessionInfo } from './api';
import { LanguageSwitch } from './components/LanguageSwitch';
import { HomePage } from './pages/HomePage';
import { LoginPage } from './pages/LoginPage';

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

  return (
    <div className="shell">
      <header>
        <strong>{t('app.name')}</strong>
        <span className="tagline">{t('app.tagline')}</span>
        <LanguageSwitch />
      </header>
      {state.kind === 'loading' && <p>{t('common.loading')}</p>}
      {state.kind === 'anonymous' && (
        <LoginPage onSignedIn={(session) => setState({ kind: 'signed-in', session })} />
      )}
      {state.kind === 'signed-in' && <HomePage session={state.session} onSignOut={signOut} />}
    </div>
  );
}
