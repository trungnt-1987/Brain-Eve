// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { SessionInfo } from '../api';
import { Workspace } from '../features/tasks/Workspace';
import { BrainPage } from './BrainPage';
import { ChatPage } from './ChatPage';
import { LearningPage } from './LearningPage';

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
}

type View = 'home' | 'brain' | 'learning';

export function HomePage({ session, onSignOut }: Props) {
  const { t } = useTranslation();
  const [view, setView] = useState<View>('home');
  if (view !== 'home') {
    return (
      <main>
        <button type="button" className="secondary" onClick={() => setView('home')}>
          {t('brain.back')}
        </button>
        <h1>{view === 'brain' ? t('brain.title') : t('learning.title')}</h1>
        {view === 'brain' ? <BrainPage /> : <LearningPage />}
      </main>
    );
  }
  return (
    <main className="home">
      <div className="home-bar">
        <h1>{t('home.welcome', { username: session.username })}</h1>
        <button type="button" className="secondary" onClick={() => setView('brain')}>
          {t('brain.open')}
        </button>
        <button type="button" className="secondary" onClick={() => setView('learning')}>
          {t('learning.open')}
        </button>
        <button type="button" onClick={onSignOut}>
          {t('home.logout')}
        </button>
      </div>
      <Workspace chat={<ChatPage />} />
    </main>
  );
}
