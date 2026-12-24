// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Thông báo page (round 11, T2 and T3): Chưa đọc · Tất cả · Đã lưu trữ with counts, a filter
// by kind, a search that ignores case and accents, notices grouped by day, and more as the list
// scrolls. A click on a notice opens what it is about (its card, or its job's run history) and
// marks it read; a notice with nothing to open unfolds in place. Settings live in
// Settings › Thông báo (T5), behind the gear.
import { Archive, ArchiveRestore, CheckCheck, ListFilter, Mail, MailOpen, Radio, Search, Settings, Trash2 } from 'lucide-react';
import { Fragment, useCallback, useEffect, useReducer, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useSearchParams } from 'react-router';

import { PhoneHead } from '../../shell/phone/PhoneBar';
import { formatDateTime, formatTime } from '../../ui/datetime';
import { PhoneChips } from '../../ui/phoneKit';
import { ActionSheet, Said } from '../../ui/Sheet';
import { usePhone } from '../../ui/usePhone';
import { deleteInbox, type InboxItem, patchInbox, readAll } from '../tasks/api';
import { UndoToasts, useUndo } from '../tasks/UndoToasts';
import type { StreamState } from '../tasks/useInboxStream';
import {
  CATEGORIES,
  type Category,
  hasSource,
  type InboxCounts,
  inboxCounts,
  listNotices,
  MAX_QUERY,
  PAGE_SIZE,
  openTarget,
  type View,
  VIEWS,
} from './api';
import './i18n';
import { FeedbackButtons } from './filter';
import { CategoryIcon, categoryLabel, type DayGroup, dayGroup } from './kinds';
import { PhoneNotice } from './PhoneNotice';
import './notify.css';

interface Props {
  /** Bumped by the shell for every notice that arrives on the live stream. */
  liveVersion: number;
  stream: StreamState;
  /** Something was read, archived or deleted: the shell counts again. */
  onChanged: () => void;
}

const SEARCH_WAIT_MS = 300;
/** Longest list asked for again when a live notice comes (what was loaded stays loaded). */
const MAX_RELOAD = 200;

function longBody(body: string): boolean {
  return body.length > 180 || body.split('\n').length > 3;
}

function useDebounced(value: string, ms: number): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), ms);
    return () => window.clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

export function NotificationsPage({ liveVersion, stream, onChanged }: Props) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const phone = usePhone();
  const [params, setParams] = useSearchParams();
  const focusId = Number(params.get('item')) || null;
  const [view, setView] = useState<View>(focusId ? 'all' : 'unread');
  const [category, setCategory] = useState<Category | ''>('');
  const [query, setQuery] = useState('');
  const words = useDebounced(query.trim(), SEARCH_WAIT_MS);
  const [items, setItems] = useState<InboxItem[]>([]);
  const [more, setMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [counts, setCounts] = useState<InboxCounts | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Set<number>>(() => new Set(focusId ? [focusId] : []));
  const [hidden, setHidden] = useState<Set<number>>(new Set());
  const [version, reload] = useReducer((n: number) => n + 1, 0);
  const undo = useUndo();
  const loaded = useRef(0);
  const sentinel = useRef<HTMLLIElement>(null);
  const filterKey = `${view}|${category}|${words}`;
  const lastKey = useRef(filterKey);

  // The first page, again after a change or a live notice; a live notice keeps what was loaded.
  useEffect(() => {
    let active = true;
    const fresh = lastKey.current !== filterKey;
    lastKey.current = filterKey;
    const limit = fresh ? PAGE_SIZE : Math.min(MAX_RELOAD, Math.max(PAGE_SIZE, loaded.current));
    if (fresh) setLoading(true);
    listNotices({ view, category: category || null, q: words, limit })
      .then((list) => {
        if (!active) return;
        setItems(list);
        loaded.current = list.length;
        setMore(list.length === limit);
        setError(null);
      })
      .catch((err: Error) => active && setError(err.message))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [filterKey, view, category, words, version, liveVersion]);

  useEffect(() => {
    let active = true;
    inboxCounts(view)
      .then((c) => active && setCounts(c))
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [view, version, liveVersion]);

  // A push about a notice with nothing else to open: show it, unfolded, and mark it read.
  useEffect(() => {
    if (!focusId) return;
    const item = items.find((i) => i.id === focusId);
    if (!item) return;
    document.getElementById(`nt-item-${focusId}`)?.scrollIntoView?.({ block: 'center' });
    if (!item.read) void act(() => patchInbox(item.id, { read: true }), false);
    // only when the notice first shows up
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusId, items.some((i) => i.id === focusId)]);

  const loadMore = useCallback(() => {
    const last = items[items.length - 1];
    if (!last || loadingMore || !more) return;
    setLoadingMore(true);
    listNotices({ view, category: category || null, q: words, beforeId: last.id })
      .then((list) => {
        setItems((old) => [...old, ...list.filter((i) => !old.some((o) => o.id === i.id))]);
        loaded.current += list.length;
        setMore(list.length === PAGE_SIZE);
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoadingMore(false));
  }, [items, loadingMore, more, view, category, words]);

  // More as the list scrolls (T3); the button stays for the keyboard.
  useEffect(() => {
    const node = sentinel.current;
    if (!node || !more || typeof IntersectionObserver === 'undefined') return undefined;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) loadMore();
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [more, loadMore]);

  async function act(action: () => Promise<unknown>, again = true) {
    setError(null);
    try {
      await action();
      if (again) reload();
      onChanged();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  function chooseView(next: View) {
    setView(next);
    if (params.has('item')) {
      const p = new URLSearchParams(params);
      p.delete('item');
      setParams(p, { replace: true });
    }
  }

  function toggle(id: number) {
    setExpanded((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function open(item: InboxItem) {
    if (!item.read) void act(() => patchInbox(item.id, { read: true }), false);
    // A notice with no screen of its own opens in the Eve Core chat (2E table N1).
    navigate(await openTarget(item));
  }

  function remove(item: InboxItem) {
    setHidden((old) => new Set(old).add(item.id));
    undo.push({
      // A toast never repeats text from outside Eve (G8).
      text: item.untrusted ? t('notify.page.deletedExternal') : t('notify.page.deleted', { title: item.title }),
      undo: () =>
        setHidden((old) => {
          const next = new Set(old);
          next.delete(item.id);
          return next;
        }),
      commit: async () => {
        await deleteInbox(item.id);
        onChanged();
        reload();
      },
    });
  }

  const shown = items.filter((i) => !hidden.has(i.id));
  const now = new Date();
  const groups: { group: DayGroup; items: InboxItem[] }[] = [];
  for (const item of shown) {
    const group = dayGroup(item.created_at, now);
    const last = groups[groups.length - 1];
    if (last && last.group === group) last.items.push(item);
    else groups.push({ group, items: [item] });
  }

  const [choosing, setChoosing] = useState(false);

  const emptyText = words ? t('notify.page.empty.search') : t(`notify.page.empty.${view}`);

  if (phone) {
    return (
      <section className="nt-page-phone" aria-label={t('nav.notifications')}>
        <PhoneHead
          bell={false}
          search={{ value: query, onChange: (q) => setQuery(q.slice(0, MAX_QUERY)), label: t('notify.page.search') }}
          menu={[
            {
              icon: CheckCheck,
              label: t('notify.page.readAll'),
              disabled: !counts || counts.views.unread === 0,
              onSelect: () => void act(readAll),
            },
            { icon: Settings, label: t('notify.page.settings'), to: '/settings/notify' },
            { icon: Radio, label: stream === 'live' ? t('notify.page.live') : t('notify.page.offline'), disabled: true },
          ]}
        />
        <PhoneChips
          label={t('notify.page.lists')}
          chips={VIEWS.map((v) => ({ id: v, label: t(`notify.views.${v}`), count: counts?.views[v] }))}
          value={view}
          onChange={chooseView}
          end={
            <button
              type="button"
              className={`pb-ib quiet${category ? ' on' : ''}`}
              aria-label={`${t('notify.page.category')}: ${category ? t(`notify.categories.${category}`) : t('notify.page.allCategories')}`}
              aria-haspopup="dialog"
              onClick={() => setChoosing(true)}
            >
              <ListFilter aria-hidden="true" />
            </button>
          }
        />
        {choosing && (
          <ActionSheet
            title={t('notify.page.category')}
            onClose={() => setChoosing(false)}
            items={[
              { id: 'all', label: t('notify.page.allCategories'), checked: category === '', onSelect: () => setCategory('') },
              ...CATEGORIES.map((c) => ({
                id: c,
                mark: <CategoryIcon category={c} />,
                label: `${t(`notify.categories.${c}`)}${counts ? ` (${counts.categories[c]})` : ''}`,
                checked: category === c,
                onSelect: () => setCategory(c),
              })),
            ]}
          />
        )}
        {error && (
          <Said>
            <p className="error ph-pad" role="alert">
              {t('notify.page.error', { message: error })}
            </p>
          </Said>
        )}
        {loading && <p className="ph-empty">{t('notify.page.loading')}</p>}
        {!loading && shown.length === 0 && <p className="ph-empty">{emptyText}</p>}
        {groups.map(({ group, items: list }) => (
          <Fragment key={`${group}-${list[0]?.id}`}>
            <h2 className="ph-h">{t(`notify.page.${group}`)}</h2>
            <ul className="ph-list">
              {list.map((item) => (
                <PhoneNotice
                  key={item.id}
                  item={item}
                  id={`nt-item-${item.id}`}
                  focus={focusId === item.id}
                  unfolded={focusId === item.id}
                  when={group === 'earlier' ? formatDateTime(item.created_at) : formatTime(item.created_at)}
                  onOpen={() => void open(item)}
                  onRead={() => void act(() => patchInbox(item.id, { read: !item.read }))}
                  onArchive={() => void act(() => patchInbox(item.id, { archived: !item.archived }))}
                  onDelete={() => remove(item)}
                />
              ))}
            </ul>
          </Fragment>
        ))}
        {more && !loading && (
          <ul className="nt-list-more">
            <li ref={sentinel} className="ph-row">
              <button type="button" className="secondary grow" disabled={loadingMore} onClick={loadMore}>
                {loadingMore ? t('notify.page.loading') : t('notify.page.loadMore')}
              </button>
            </li>
          </ul>
        )}
        <UndoToasts undo={undo} />
      </section>
    );
  }

  return (
    <section className="nt-page panel" aria-labelledby="nt-page-title">
      <h2 className="visually-hidden" id="nt-page-title">
        {t('nav.notifications')}
      </h2>
      <div className="nt-bar">
        <div className="tk-filters" role="group" aria-label={t('notify.page.lists')}>
          {VIEWS.map((v) => (
            <button key={v} type="button" className="tk-chip" aria-pressed={view === v} onClick={() => chooseView(v)}>
              {t(`notify.views.${v}`)} <span className="tk-count">{counts?.views[v] ?? ''}</span>
            </button>
          ))}
        </div>
        <span className={`status ${stream === 'live' ? 'status-open' : ''}`}>
          {stream === 'live' ? t('notify.page.live') : t('notify.page.offline')}
        </span>
        <Link to="/settings/notify" className="icon-btn" aria-label={t('notify.page.settings')} title={t('notify.page.settings')}>
          <Settings aria-hidden="true" />
        </Link>
      </div>
      <div className="nt-bar">
        <label className="nt-cat">
          <span>{t('notify.page.category')}</span>
          <select value={category} onChange={(e) => setCategory(e.target.value as Category | '')}>
            <option value="">{t('notify.page.allCategories')}</option>
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {t(`notify.categories.${c}`)}
                {counts ? ` (${counts.categories[c]})` : ''}
              </option>
            ))}
          </select>
        </label>
        <label className="nt-search">
          <Search aria-hidden="true" />
          <span className="visually-hidden">{t('notify.page.search')}</span>
          <input
            type="search"
            value={query}
            maxLength={MAX_QUERY}
            placeholder={t('notify.page.search')}
            title={t('notify.page.searchHint')}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <button
          type="button"
          className="secondary nt-readall"
          disabled={!counts || counts.views.unread === 0}
          onClick={() => void act(readAll)}
        >
          <CheckCheck aria-hidden="true" />
          {t('notify.page.readAll')}
        </button>
      </div>

      {error && (
        <p className="error" role="alert">
          {t('notify.page.error', { message: error })}
        </p>
      )}
      {loading && <p className="muted">{t('notify.page.loading')}</p>}
      {!loading && shown.length === 0 && <p className="muted nt-empty">{emptyText}</p>}

      {groups.map(({ group, items: list }) => (
        <Fragment key={`${group}-${list[0]?.id}`}>
          <h3 className="nt-day">{t(`notify.page.${group}`)}</h3>
          <ul className="nt-list">
            {list.map((item) => {
              const isOpen = expanded.has(item.id);
              const long = longBody(item.body);
              return (
                <li
                  key={item.id}
                  id={`nt-item-${item.id}`}
                  className={`nt-item level-${item.level}${item.read ? ' read' : ' unread'}${focusId === item.id ? ' focus' : ''}`}
                >
                  <CategoryIcon category={item.category} />
                  <div className="nt-main">
                    <div className="nt-head">
                      <button
                        type="button"
                        className="nt-title"
                        title={hasSource(item) ? undefined : t('notify.page.askCore')}
                        onClick={() => void open(item)}
                      >
                        {item.title}
                      </button>
                      {!item.read && (
                        <span className="nt-dot">
                          <span className="visually-hidden">{t('notify.page.unread')}</span>
                        </span>
                      )}
                    </div>
                    <p className="nt-meta">
                      <span>{categoryLabel(item.category, t)}</span>
                      {item.filtered && <span className="nt-why">{t(`notify.filter.why.${item.filtered}`)}</span>}
                      <time dateTime={item.created_at} title={formatDateTime(item.created_at)}>
                        {group === 'earlier' ? formatDateTime(item.created_at) : formatTime(item.created_at)}
                      </time>
                    </p>
                    {item.untrusted && <p className="untrusted">{t('notify.page.untrusted')}</p>}
                    {item.body && <p className={`nt-body${isOpen ? ' open' : ''}`}>{item.body}</p>}
                    {item.body && long && (
                      <button type="button" className="nt-more" aria-expanded={isOpen} onClick={() => toggle(item.id)}>
                        {isOpen ? t('notify.page.less') : t('notify.page.more')}
                      </button>
                    )}
                    <FeedbackButtons item={item} />
                  </div>
                  <div className="nt-actions">
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`${item.read ? t('notify.page.markUnread') : t('notify.page.markRead')}: ${item.title}`}
                      title={item.read ? t('notify.page.markUnread') : t('notify.page.markRead')}
                      onClick={() => void act(() => patchInbox(item.id, { read: !item.read }))}
                    >
                      {item.read ? <Mail aria-hidden="true" /> : <MailOpen aria-hidden="true" />}
                    </button>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`${item.archived ? t('notify.page.unarchive') : t('notify.page.archive')}: ${item.title}`}
                      title={item.archived ? t('notify.page.unarchive') : t('notify.page.archive')}
                      onClick={() => void act(() => patchInbox(item.id, { archived: !item.archived }))}
                    >
                      {item.archived ? <ArchiveRestore aria-hidden="true" /> : <Archive aria-hidden="true" />}
                    </button>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`${t('notify.page.delete')}: ${item.title}`}
                      title={t('notify.page.delete')}
                      onClick={() => remove(item)}
                    >
                      <Trash2 aria-hidden="true" />
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        </Fragment>
      ))}
      {more && !loading && (
        <ul className="nt-list">
          <li ref={sentinel} className="nt-more-row">
            <button type="button" className="secondary" disabled={loadingMore} onClick={loadMore}>
              {loadingMore ? t('notify.page.loading') : t('notify.page.loadMore')}
            </button>
          </li>
        </ul>
      )}
      <UndoToasts undo={undo} />
    </section>
  );
}
