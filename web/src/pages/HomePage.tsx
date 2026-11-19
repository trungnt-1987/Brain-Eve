// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { useTranslation } from 'react-i18next';

import type { SessionInfo } from '../api';
import { Workspace } from '../features/tasks/Workspace';
import { ChatPage } from './ChatPage';

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
}

export function HomePage({ session, onSignOut }: Props) {
  const { t } = useTranslation();
  return (
    <main className="home">
      <div className="home-bar">
        <h1>{t('home.welcome', { username: session.username })}</h1>
        <button type="button" onClick={onSignOut}>
          {t('home.logout')}
        </button>
      </div>
      <Workspace chat={<ChatPage />} />
    </main>
  );
}
