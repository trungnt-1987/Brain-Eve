// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { SessionInfo } from '../api';
import { BrainPage } from './BrainPage';

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
}

export function HomePage({ session, onSignOut }: Props) {
  const { t } = useTranslation();
  const [view, setView] = useState<'home' | 'brain'>('home');
  if (view === 'brain') {
    return (
      <main>
        <button type="button" className="secondary" onClick={() => setView('home')}>
          {t('brain.back')}
        </button>
        <h1>{t('brain.title')}</h1>
        <BrainPage />
      </main>
    );
  }
  return (
    <main className="card">
      <h1>{t('home.welcome', { username: session.username })}</h1>
      <p>{t('home.placeholder')}</p>
      <div className="actions">
        <button type="button" onClick={() => setView('brain')}>
          {t('brain.open')}
        </button>
        <button type="button" onClick={onSignOut}>
          {t('home.logout')}
        </button>
      </div>
    </main>
  );
}
