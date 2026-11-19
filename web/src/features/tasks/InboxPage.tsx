// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { useEffect, useReducer, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { deleteInbox, type InboxItem, listInbox, patchInbox, pushTest, readAll } from './api';
import { disablePush, enablePush, type PushState, pushState } from './push';
import type { StreamState } from './useInboxStream';

interface Props {
  /** Bumped by the parent for every item that arrives on the live stream. */
  liveVersion: number;
  stream: StreamState;
  onChanged: () => void;
}

/** Results of reminders, jobs and webhooks, with browser notification settings (EVE-039). */
export function InboxPage({ liveVersion, stream, onChanged }: Props) {
  const { t, i18n } = useTranslation();
  const [items, setItems] = useState<InboxItem[]>([]);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [push, setPush] = useState<PushState>('off');
  const [notice, setNotice] = useState<string | null>(null);

  const [version, reload] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    listInbox({ unread: unreadOnly })
      .then((list) => {
        if (active) setItems(list);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [unreadOnly, version, liveVersion]);

  useEffect(() => {
    pushState()
      .then(setPush)
      .catch(() => setPush('unsupported'));
  }, []);

  async function act(action: () => Promise<unknown>) {
    try {
      await action();
      reload();
      onChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  async function togglePush() {
    try {
      setPush(push === 'on' ? await disablePush() : await enablePush());
    } catch (err) {
      setError((err as Error).message);
    }
  }

  const time = (iso: string) => new Date(iso).toLocaleString(i18n.language === 'vi' ? 'vi-VN' : 'en-GB');

  return (
    <section className="tasks-panel">
      <div className="tasks-toolbar">
        <h2>{t('tasks.inbox.title')}</h2>
        <span className={`status ${stream === 'live' ? 'status-open' : ''}`}>
          {stream === 'live' ? t('tasks.inbox.live') : t('tasks.inbox.offline')}
        </span>
        <label>
          <input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} />{' '}
          {t('tasks.inbox.unreadOnly')}
        </label>
        <button type="button" onClick={() => void act(readAll)}>
          {t('tasks.inbox.readAll')}
        </button>
      </div>

      <div className="tasks-toolbar push-row">
        {push === 'unsupported' && <span className="muted">{t('tasks.push.unsupported')}</span>}
        {push === 'denied' && <span className="muted">{t('tasks.push.denied')}</span>}
        {(push === 'on' || push === 'off') && (
          <button type="button" onClick={() => void togglePush()}>
            {push === 'on' ? t('tasks.push.disable') : t('tasks.push.enable')}
          </button>
        )}
        {push === 'on' && (
          <button
            type="button"
            onClick={() =>
              void pushTest()
                .then((r) => setNotice(t('tasks.push.sent', { count: r.count })))
                .catch((err: Error) => setError(err.message))
            }
          >
            {t('tasks.push.test')}
          </button>
        )}
        {notice && <span className="muted">{notice}</span>}
      </div>

      {error && <p className="error">{t('tasks.error', { message: error })}</p>}
      {items.length === 0 && <p className="muted">{t('tasks.inbox.empty')}</p>}
      <ul className="inbox-list">
        {items.map((item) => (
          <li key={item.id} className={`inbox-item level-${item.level} ${item.read ? 'read' : 'unread'}`}>
            <div className="inbox-head">
              <span className="tag">{t(`tasks.inbox.kind.${item.kind}`)}</span>
              <strong>{item.title}</strong>
              <span className="muted">{time(item.created_at)}</span>
            </div>
            {item.untrusted && <p className="untrusted">{t('tasks.inbox.untrusted')}</p>}
            {item.body && <pre className="inbox-body">{item.body}</pre>}
            <div className="inbox-actions">
              <button type="button" onClick={() => void act(() => patchInbox(item.id, { read: !item.read }))}>
                {item.read ? t('tasks.inbox.markUnread') : t('tasks.inbox.markRead')}
              </button>
              <button type="button" onClick={() => void act(() => patchInbox(item.id, { archived: true }))}>
                {t('tasks.inbox.archive')}
              </button>
              <button type="button" className="icon" onClick={() => void act(() => deleteInbox(item.id))}>
                {t('tasks.inbox.delete')}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
