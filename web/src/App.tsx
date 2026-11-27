// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Top level: loading, the sign-in page, the lock screen, or the app. A locked session shows
// only the lock screen; the app is unmounted until it opens again (M9 PR2).
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { BrowserRouter } from 'react-router';

import { getSession, lockSession, logout, onAuthEvent, type SessionInfo } from './api';
import { LockScreen } from './auth/LockScreen';
import { BrainsProvider } from './brains/BrainsContext';
import { listenSession, postSession } from './auth/sessionChannel';
import { LoginPage } from './pages/LoginPage';
import { AppShell } from './shell/AppShell';
import { forgetCachedPalette } from './ui/display';
import { forgetBrainData } from './notes/drafts';

type State =
  | { kind: 'loading' }
  | { kind: 'anonymous'; notice: string | null }
  | { kind: 'signed-in'; session: SessionInfo };

export function App() {
  const { t } = useTranslation();
  const [state, setState] = useState<State>({ kind: 'loading' });

  const markLocked = useCallback(() => {
    setState((s) => (s.kind === 'signed-in' && !s.session.locked ? { ...s, session: { ...s.session, locked: true } } : s));
  }, []);

  const signedOut = useCallback((notice: string | null = null) => {
    setState({ kind: 'anonymous', notice });
  }, []);

  /** Ask the server where the session stands (another tab may have changed it). */
  const reload = useCallback(() => {
    getSession()
      .then((session) => setState(session ? { kind: 'signed-in', session } : { kind: 'anonymous', notice: null }))
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    let active = true;
    getSession()
      .then((session) => {
        if (active) setState(session ? { kind: 'signed-in', session } : { kind: 'anonymous', notice: null });
      })
      .catch(() => {
        if (active) setState({ kind: 'anonymous', notice: null });
      });
    return () => {
      active = false;
    };
  }, []);

  // Any request that finds the session locked or ended, and messages from other tabs.
  useEffect(() => {
    const stopApi = onAuthEvent((event) => {
      if (event === 'locked') markLocked();
      else signedOut(t('login.ended'));
    });
    const stopTabs = listenSession((message) => {
      if (message.type === 'locked') markLocked();
      else if (message.type === 'unlocked') reload();
      else if (message.type === 'signed-out') signedOut();
    });
    return () => {
      stopApi();
      stopTabs();
    };
  }, [markLocked, signedOut, reload, t]);

  async function lock() {
    markLocked();
    postSession({ type: 'locked' });
    try {
      await lockSession();
    } catch {
      // the lock screen asks the server again when it unlocks
    }
  }

  async function signOut() {
    try {
      await logout();
    } finally {
      forgetCachedPalette();
      forgetBrainData();
      postSession({ type: 'signed-out' });
      signedOut();
    }
  }

  if (state.kind === 'signed-in' && state.session.locked) {
    return (
      <LockScreen
        session={state.session}
        onUnlocked={(session) => {
          setState({ kind: 'signed-in', session });
          postSession({ type: 'unlocked' });
        }}
        onEnded={(notice) => signedOut(notice)}
        onSignOut={signOut}
      />
    );
  }

  if (state.kind === 'signed-in') {
    // Pages live under /b/<Brain id>/ (ADR 0012); links inside the app stay "/chat", ...
    return (
      <BrainsProvider>
        {(brainId) => (
          <BrowserRouter basename={`/b/${brainId}`}>
            <AppShell
              session={state.session}
              onSignOut={signOut}
              onLock={lock}
              onSessionChange={(session) => setState({ kind: 'signed-in', session })}
            />
          </BrowserRouter>
        )}
      </BrainsProvider>
    );
  }

  if (state.kind === 'loading') {
    return (
      <p className="auth-loading" role="status">
        {t('common.loading')}
      </p>
    );
  }

  return (
    <LoginPage
      notice={state.notice}
      onSignedIn={(session) => {
        setState({ kind: 'signed-in', session });
        postSession({ type: 'unlocked' });
      }}
    />
  );
}
