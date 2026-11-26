// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Left column of the chat screen: new chat, the project menu, search, and the chats in groups
// (pinned, today, yesterday, this week, ...). Delete asks inside the row instead of a browser
// dialog; a chat moves into or out of a project from the folder menu on its row.
import { Folder, FolderInput, MessageSquarePlus, Pin, PinOff, Search, Trash2, X } from 'lucide-react';
import { type FormEvent, type ReactNode, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { Conversation, SearchHit } from '../api';
import type { Project } from '../features/projects/api';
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
  /** The project menu, shown under the new chat button. */
  scopeMenu?: ReactNode;
  projects?: Project[];
  /** Show each chat's project on its row (when every chat is listed). */
  showProject?: boolean;
  onMove?: (chat: Conversation, projectId: string | null) => void;
  emptyText?: string;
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
  scopeMenu,
  projects = [],
  showProject = false,
  onMove,
  emptyText,
}: Props) {
  const { t, i18n } = useTranslation();
  const [deleting, setDeleting] = useState<string | null>(null);
  const byId = new Map(projects.map((p) => [p.id, p]));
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
      {scopeMenu}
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
        <p className="muted cx-list-empty">{emptyText ?? t('chat.noChats')}</p>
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
                          <small>
                            {when(c.updated_at)}
                            {showProject && c.project_id && byId.get(c.project_id) && (
                              <span className="cx-item-proj">
                                <Folder aria-hidden="true" />
                                {byId.get(c.project_id)?.name}
                              </span>
                            )}
                          </small>
                        </button>
                        <span className="cx-item-tools">
                          {onMove && (
                            <span className="cx-pick cx-move" data-disabled={busy || undefined}>
                              <span className="cx-icon" aria-hidden="true">
                                <FolderInput />
                              </span>
                              <select
                                aria-label={t('chat.move.label', { title: c.title || t('chat.untitled') })}
                                title={t('chat.move.title')}
                                value={c.project_id ?? ''}
                                disabled={busy}
                                onChange={(e) => onMove(c, e.target.value || null)}
                              >
                                <option value="">{t('chat.move.none')}</option>
                                {projects.length > 0 && (
                                  <optgroup label={t('chat.scope.projects')}>
                                    {projects.map((p) => (
                                      <option key={p.id} value={p.id}>
                                        {p.name}
                                      </option>
                                    ))}
                                  </optgroup>
                                )}
                              </select>
                            </span>
                          )}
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
