// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { type ReactNode, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import './i18n';
import './tasks.css';
import { unreadCount } from './api';
import { InboxPage } from './InboxPage';
import { JobsPage } from './JobsPage';
import { KanbanBoard } from './KanbanBoard';
import { useInboxStream } from './useInboxStream';

export type Tab = 'chat' | 'jobs' | 'kanban' | 'inbox';
const TABS: Tab[] = ['chat', 'jobs', 'kanban', 'inbox'];

interface Props {
  chat: ReactNode;
}

/** Tabs for chat and background work, with a live unread badge on the inbox. */
export function Workspace({ chat }: Props) {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>('chat');
  const [unread, setUnread] = useState(0);
  const [liveVersion, setLiveVersion] = useState(0);

  const refresh = useCallback(() => {
    unreadCount()
      .then((r) => setUnread(r.count))
      .catch(() => undefined);
  }, []);

  const stream = useInboxStream(
    () => {
      setLiveVersion((n) => n + 1);
      setUnread((n) => n + 1);
    },
    (count) => setUnread(count),
  );

  useEffect(() => {
    refresh();
    // A click on a push notification focuses this tab and asks for the inbox.
    const onMessage = (event: MessageEvent<{ type?: string }>) => {
      if (event.data?.type === 'eve-open') setTab('inbox');
    };
    navigator.serviceWorker?.addEventListener('message', onMessage);
    return () => navigator.serviceWorker?.removeEventListener('message', onMessage);
  }, [refresh]);

  return (
    <div className="workspace">
      <nav className="tabs" role="tablist">
        {TABS.map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={tab === id ? 'tab active' : 'tab'}
            onClick={() => setTab(id)}
          >
            {t(`tasks.tabs.${id}`)}
            {id === 'inbox' && unread > 0 && (
              <span className="badge" aria-label={`${unread}`}>
                {unread > 99 ? '99+' : unread}
              </span>
            )}
          </button>
        ))}
      </nav>
      <div hidden={tab !== 'chat'}>{chat}</div>
      {tab === 'jobs' && <JobsPage />}
      {tab === 'kanban' && <KanbanBoard />}
      {tab === 'inbox' && <InboxPage liveVersion={liveVersion} stream={stream} onChanged={refresh} />}
    </div>
  );
}
