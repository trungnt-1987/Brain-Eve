// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Left column of the chat screen: new chat, search, and the chats in groups (pinned, today,
// yesterday, this week, ...). Delete asks inside the row instead of a browser dialog.
import { MessageSquarePlus, Pin, PinOff, Search, Trash2, X } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { Conversation, SearchHit } from '../api';
import { groupChats } from './groups';

interface Props {
  chats: Conversation[];
  activeId: string | null;
  hits: SearchHit[] | null;
  query: string;
  now: Date;
  busy: boolean;
  onQuery: (value: string) => void;
  onSearch: (event: FormEvent) => void;
  onClearSearch: () => void;
  onOpen: (chat: Conversation | null) => void;
  onOpenHit: (hit: SearchHit) => void;
  onPin: (chat: Conversation) => void;
  onDelete: (chat: Conversation) => void;
}

export function ChatList({
  chats,
  activeId,
  hits,
  query,
  now,
  busy,
  onQuery,
  onSearch,
  onClearSearch,
  onOpen,
  onOpenHit,
  onPin,
  onDelete,
}: Props) {
  const { t, i18n } = useTranslation();
  const [deleting, setDeleting] = useState<string | null>(null);
  const loc = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const when = (iso: string) => {
    const d = new Date(iso);
    return d.toDateString() === now.toDateString()
      ? d.toLocaleTimeString(loc, { hour: '2-digit', minute: '2-digit' })
      : d.toLocaleDateString(loc, { day: '2-digit', month: '2-digit' });
  };

  return (
    <nav className="cx-list" aria-label={t('chat.history')}>
      <button
        type="button"
        className="cx-new"
        onClick={() => onOpen(null)}
        disabled={busy}
        title={`${t('chat.new')} (${t('chat.newShortcut')})`}
      >
        <MessageSquarePlus aria-hidden="true" />
        <span>{t('chat.new')}</span>
        <kbd>{t('chat.newShortcut')}</kbd>
      </button>
      <form className="cx-search" role="search" onSubmit={onSearch}>
        <Search aria-hidden="true" />
        <label className="visually-hidden" htmlFor="chat-search">
          {t('chat.search')}
        </label>
        <input
          id="chat-search"
          type="search"
          placeholder={t('chat.search')}
          value={query}
          maxLength={200}
          onChange={(e) => onQuery(e.target.value)}
        />
        {hits && (
          <button type="button" className="cx-icon" onClick={onClearSearch} aria-label={t('chat.clearSearch')}>
            <X aria-hidden="true" />
          </button>
        )}
      </form>

      {hits ? (
        <ul className="cx-hits" aria-label={t('chat.results')}>
          {hits.length === 0 && <li className="muted">{t('chat.noResults')}</li>}
          {hits.map((hit) => (
            <li key={hit.message_id}>
              <button type="button" onClick={() => onOpenHit(hit)}>
                <strong>{hit.conversation_title || t('chat.untitled')}</strong>
                <span>
                  {hit.snippet.map((part, i) =>
                    part.match ? <mark key={i}>{part.text}</mark> : <span key={i}>{part.text}</span>,
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : chats.length === 0 ? (
        <p className="muted cx-list-empty">{t('chat.noChats')}</p>
      ) : (
        <div className="cx-groups">
          {groupChats(chats, now).map((group) => (
            <section key={group.id} aria-labelledby={`cx-g-${group.id}`}>
              <h3 id={`cx-g-${group.id}`}>{t(`chat.groups.${group.id}`)}</h3>
              <ul>
                {group.items.map((c) => (
                  <li key={c.id} className={c.id === activeId ? 'active' : undefined}>
                    {deleting === c.id ? (
                      <div className="cx-ask" role="group" aria-label={t('chat.delete')}>
                        <span>{t('chat.confirmDeleteShort')}</span>
                        <button
                          type="button"
                          className="cx-danger"
                          onClick={() => {
                            setDeleting(null);
                            onDelete(c);
                          }}
                        >
                          {t('chat.deleteYes')}
                        </button>
                        <button type="button" onClick={() => setDeleting(null)}>
                          {t('common.cancel')}
                        </button>
                      </div>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="cx-item"
                          aria-current={c.id === activeId ? 'true' : undefined}
                          onClick={() => onOpen(c)}
                        >
                          <span className="cx-item-title">
                            {c.pinned && <Pin aria-hidden="true" className="cx-pin" />}
                            {c.title || t('chat.untitled')}
                          </span>
                          <small>{when(c.updated_at)}</small>
                        </button>
                        <span className="cx-item-tools">
                          <button
                            type="button"
                            className="cx-icon"
                            onClick={() => onPin(c)}
                            aria-label={t(c.pinned ? 'chat.unpinOf' : 'chat.pinOf', {
                              title: c.title || t('chat.untitled'),
                            })}
                            title={t(c.pinned ? 'chat.unpin' : 'chat.pin')}
                          >
                            {c.pinned ? <PinOff aria-hidden="true" /> : <Pin aria-hidden="true" />}
                          </button>
                          <button
                            type="button"
                            className="cx-icon"
                            onClick={() => setDeleting(c.id)}
                            aria-label={t('chat.deleteOf', { title: c.title || t('chat.untitled') })}
                            title={t('chat.delete')}
                          >
                            <Trash2 aria-hidden="true" />
                          </button>
                        </span>
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </nav>
  );
}
