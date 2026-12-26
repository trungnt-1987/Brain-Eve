// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Left column of the chat screen: new chat, the project menu, search, and the chats in groups
// (pinned, unread, today, yesterday, this week, ...). Each row has a "..." menu (also on right
// click or a long press) like ma_nguon-mau's history: pin, move into a project, rename in place,
// export as .md, mark read or unread, archive and delete. Archived chats have their own view,
// opened from the row at the bottom of the list.
import { Archive, ChevronRight, Folder, MessageSquarePlus, MoreHorizontal, Pin, Search, X } from 'lucide-react';
import { type FormEvent, type PointerEvent, type ReactNode, useCallback, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { Conversation, SearchHit } from '../api';
import type { Project } from '../features/projects/api';
import { groupChats } from './groups';
import { type MenuAt, type RowAction, RowMenu } from './RowMenu';
import { formatDayMonth, formatTime, sameDay } from '../ui/datetime';
import { ActionSheet } from '../ui/Sheet';
import { useLongPress } from '../ui/useLongPress';
import { useKept } from '../ui/useKept';
import { usePhone } from '../ui/usePhone';
import { PhoneChatRow, useChatRows } from './phone';

/** A long press on a phone opens the row menu, as a right click does with a mouse. */
const LONG_PRESS_MS = 550;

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
  /** An item of the row menu (rename is done here and arrives through ``onRename``). */
  onAction: (chat: Conversation, action: Exclude<RowAction, { type: 'rename' }>) => void;
  onRename: (chat: Conversation, title: string) => Promise<boolean>;
  /** The project menu, shown under the new chat button. */
  scopeMenu?: ReactNode;
  projects?: Project[];
  /** Show each chat's project on its row (when every chat is listed). */
  showProject?: boolean;
  emptyText?: string;
  /** The list shows the archived chats; ``archivedCount`` is how many there are. */
  archivedView?: boolean;
  archivedCount?: number | string;
  onArchivedView?: (open: boolean) => void;
  /** Set while the server has older chats than the ones listed. */
  onOlder?: () => void;
}

interface OpenMenu {
  id: string;
  at: MenuAt;
  /** The "..." button, which gets the focus back when the menu closes from the keyboard. */
  trigger: HTMLElement | null;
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
  onAction,
  onRename,
  scopeMenu,
  projects = [],
  showProject = false,
  emptyText,
  archivedView = false,
  archivedCount = 0,
  onArchivedView,
  onOlder,
}: Props) {
  const { t } = useTranslation();
  const phone = usePhone();
  const hold = useLongPress();
  const chatRows = useChatRows({ name: 'list', projects, busy, onAction, onRename });
  /** The chat whose "⋯" sheet is open (phone). */
  const [acting, setActing] = useState<Conversation | null>(null);
  const [menu, setMenu] = useState<OpenMenu | null>(null);
  // A computer names a chat in its row, a phone in a sheet (``chatRows``): each keeps its own over a turn.
  const [renaming, setRenaming] = useKept<{ id: string; value: string } | null>(`chat.renaming.${phone ? 'sheet' : 'row'}`, null);
  const press = useRef<{ timer: number; x: number; y: number } | null>(null);
  const swallowClick = useRef(false);
  const byId = new Map(projects.map((p) => [p.id, p]));
  const when = (iso: string) => {
    return sameDay(iso, now) ? formatTime(iso) : formatDayMonth(iso);
  };
  const menuChat = menu ? chats.find((c) => c.id === menu.id) : undefined;

  const closeMenu = useCallback(
    (restoreFocus: boolean) => {
      const trigger = menu?.trigger;
      setMenu(null);
      if (restoreFocus) trigger?.focus();
    },
    [menu],
  );

  function openFromButton(chat: Conversation, button: HTMLElement) {
    if (menu?.id === chat.id) {
      setMenu(null);
      return;
    }
    const r = button.getBoundingClientRect();
    setMenu({ id: chat.id, at: { x: r.right, y: r.bottom + 4, above: r.top - 4, alignRight: true }, trigger: button });
  }

  function openAt(chat: Conversation, x: number, y: number, row: HTMLElement) {
    setMenu({
      id: chat.id,
      at: { x, y, above: y, alignRight: false },
      trigger: row.querySelector<HTMLElement>('.cx-more'),
    });
  }

  function cancelPress() {
    if (press.current) window.clearTimeout(press.current.timer);
    press.current = null;
  }

  function startPress(chat: Conversation, event: PointerEvent<HTMLLIElement>) {
    swallowClick.current = false;
    if (event.pointerType !== 'touch' || renaming?.id === chat.id) return;
    const { clientX: x, clientY: y } = event;
    const row = event.currentTarget;
    cancelPress();
    press.current = {
      x,
      y,
      timer: window.setTimeout(() => {
        press.current = null;
        swallowClick.current = true;
        openAt(chat, x, y, row);
      }, LONG_PRESS_MS),
    };
  }

  function movePress(event: PointerEvent<HTMLLIElement>) {
    const p = press.current;
    if (p && Math.hypot(event.clientX - p.x, event.clientY - p.y) > 10) cancelPress();
  }

  function act(chat: Conversation, action: RowAction) {
    if (action.type === 'rename') {
      closeMenu(false);
      chatRows.close();
      setRenaming({ id: chat.id, value: chat.title });
      return;
    }
    closeMenu(true);
    onAction(chat, action);
  }

  function saveRename(event: FormEvent, chat: Conversation) {
    event.preventDefault();
    const title = renaming?.value.trim();
    setRenaming(null);
    if (!title || title === chat.title) return;
    // Not taken: the box opens again with the text, unless another one was opened meanwhile.
    void onRename(chat, title).then((ok) => ok || setRenaming((now) => now ?? { id: chat.id, value: title }));
  }

  // Phone: the list fills a sheet. One search box, one strip of chips, then one line per chat.
  if (phone) {
    return (
      <nav className="cx-ph-list" aria-label={t('chat.history')}>
        <form className="ph-find" role="search" onSubmit={onSearch}>
          <Search aria-hidden="true" />
          <input
            type="search"
            enterKeyHint="search"
            aria-label={t('chat.search')}
            placeholder={t('chat.search')}
            value={query}
            maxLength={200}
            onChange={(e) => {
              onQuery(e.target.value);
              if (!e.target.value && hits) onClearSearch();
            }}
          />
        </form>
        {!hits && (scopeMenu || archivedCount !== 0 || archivedView) && (
          <div className="ph-strip">
            <div className="ph-chips">
              {scopeMenu}
              {(archivedCount !== 0 || archivedView) && (
                <button type="button" className="ph-chip" aria-pressed={archivedView} onClick={() => onArchivedView?.(!archivedView)}>
                  <Archive aria-hidden="true" />
                  {t('chat.archived.row')} <em>{archivedCount}</em>
                </button>
              )}
            </div>
          </div>
        )}
        {hits ? (
          hits.length === 0 ? (
            <p className="ph-empty">{t('chat.noResults')}</p>
          ) : (
            <ul className="ph-list" aria-label={t('chat.results')}>
              {hits.map((hit) => (
                <li key={hit.message_id} className="ph-li two plain">
                  <button type="button" className="ph-main" onClick={() => onOpenHit(hit)}>
                    <b>{hit.conversation_title || t('chat.untitled')}</b>
                    <small className="l2">
                      {hit.snippet.map((part, i) =>
                        part.match ? <mark key={i}>{part.text}</mark> : <span key={i}>{part.text}</span>,
                      )}
                    </small>
                  </button>
                </li>
              ))}
            </ul>
          )
        ) : chats.length === 0 ? (
          <p className="ph-empty">{archivedView ? t('chat.archived.empty') : (emptyText ?? t('chat.noChats'))}</p>
        ) : (
          groupChats(chats, now, archivedView).map((group) => (
            <section key={group.id} aria-labelledby={`cx-g-${group.id}`}>
              <h3 id={`cx-g-${group.id}`} className="ph-h">
                {t(`chat.groups.${group.id}`)}
              </h3>
              <ul className="ph-list">
                {group.items.map((c) => (
                  <PhoneChatRow
                    key={c.id}
                    chat={c}
                    active={c.id === activeId}
                    now={now}
                    project={showProject && c.project_id ? byId.get(c.project_id)?.name : undefined}
                    onOpen={() => onOpen(c)}
                    onMenu={() => setActing(c)}
                    press={hold(() => setActing(c))}
                  />
                ))}
              </ul>
            </section>
          ))
        )}
        {onOlder && !hits && (
          <button type="button" className="ph-more" onClick={onOlder}>
            {t('chat.older')}
          </button>
        )}
        {acting && (
          <ActionSheet title={acting.title || t('chat.untitled')} items={chatRows.rows(acting)} onClose={() => setActing(null)} />
        )}
        {chatRows.sheets}
      </nav>
    );
  }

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
      {archivedView && !hits && (
        <div className="cx-arch-head">
          <Archive aria-hidden="true" />
          <span>{t('chat.archived.viewing')}</span>
          <button type="button" onClick={() => onArchivedView?.(false)}>
            {t('chat.archived.back')}
          </button>
        </div>
      )}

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
        <p className="muted cx-list-empty">
          {archivedView ? t('chat.archived.empty') : (emptyText ?? t('chat.noChats'))}
        </p>
      ) : (
        <div className="cx-groups">
          {groupChats(chats, now, archivedView).map((group) => (
            <section key={group.id} aria-labelledby={`cx-g-${group.id}`}>
              <h2 id={`cx-g-${group.id}`}>{t(`chat.groups.${group.id}`)}</h2>
              <ul>
                {group.items.map((c) => {
                  const title = c.title || t('chat.untitled');
                  const project = showProject && c.project_id ? byId.get(c.project_id) : undefined;
                  return (
                    <li
                      key={c.id}
                      className={
                        [c.id === activeId && 'active', menu?.id === c.id && 'menu-open'].filter(Boolean).join(' ') ||
                        undefined
                      }
                      onContextMenu={(e) => {
                        if (renaming?.id === c.id) return;
                        e.preventDefault();
                        cancelPress();
                        openAt(c, e.clientX, e.clientY, e.currentTarget);
                      }}
                      onPointerDown={(e) => startPress(c, e)}
                      onPointerMove={movePress}
                      onPointerUp={cancelPress}
                      onPointerCancel={cancelPress}
                    >
                      {renaming?.id === c.id ? (
                        <form className="cx-row-rename" onSubmit={(e) => saveRename(e, c)}>
                          <input
                            aria-label={t('chat.menu.renameLabel', { title })}
                            value={renaming.value}
                            maxLength={200}
                            autoFocus
                            onFocus={(e) => e.currentTarget.select()}
                            onChange={(e) => setRenaming({ id: c.id, value: e.target.value })}
                            onKeyDown={(e) => {
                              if (e.key === 'Escape') {
                                e.preventDefault();
                                setRenaming(null);
                              }
                            }}
                          />
                          <div>
                            <button type="button" onClick={() => setRenaming(null)}>
                              {t('common.cancel')}
                            </button>
                            <button type="submit" className="cx-rsave">
                              {t('chat.menu.save')}
                            </button>
                          </div>
                        </form>
                      ) : (
                        <>
                          <button
                            type="button"
                            className="cx-item"
                            aria-current={c.id === activeId ? 'true' : undefined}
                            onClick={() => {
                              if (swallowClick.current) {
                                swallowClick.current = false;
                                return;
                              }
                              onOpen(c);
                            }}
                          >
                            <span className="cx-item-title">
                              {c.unread && (
                                <span className="cx-dot">
                                  <span className="visually-hidden">{t('chat.menu.unreadDot')} </span>
                                </span>
                              )}
                              {c.pinned && !archivedView && <Pin aria-hidden="true" className="cx-pin" />}
                              <span className="cx-item-text">{title}</span>
                            </span>
                            <small>
                              {when(c.updated_at)}
                              {project && (
                                <span className="cx-item-proj">
                                  <Folder aria-hidden="true" />
                                  {project.name}
                                </span>
                              )}
                            </small>
                          </button>
                          <button
                            type="button"
                            className="cx-icon cx-more"
                            aria-haspopup="menu"
                            aria-expanded={menu?.id === c.id ? 'true' : 'false'}
                            aria-label={t('chat.menu.more', { title })}
                            title={t('chat.menu.moreShort')}
                            onClick={(e) => openFromButton(c, e.currentTarget)}
                          >
                            <MoreHorizontal aria-hidden="true" />
                          </button>
                        </>
                      )}
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
          {onOlder && (
            <button type="button" className="cx-older" onClick={onOlder}>
              {t('chat.older')}
            </button>
          )}
        </div>
      )}
      {!archivedView && !hits && archivedCount !== 0 && (
        <button type="button" className="cx-arch-row" onClick={() => onArchivedView?.(true)}>
          <Archive aria-hidden="true" />
          <span>{t('chat.archived.row')}</span>{' '}
          <span className="cx-arch-n">{archivedCount}</span>
          <ChevronRight aria-hidden="true" />
        </button>
      )}
      {menu && menuChat && (
        <RowMenu
          chat={menuChat}
          at={menu.at}
          projects={projects}
          busy={busy}
          onAction={(action) => act(menuChat, action)}
          onClose={closeMenu}
        />
      )}
    </nav>
  );
}
