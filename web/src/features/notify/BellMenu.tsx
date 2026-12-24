// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The bell (round 11, T1 and T7): a box under the bell with the 20 newest notices of this Brain,
// "Đọc hết" and "Mở trang Thông báo", and under them a line for each other Brain that has
// unread notices. The number on the bell counts every Brain; only counts cross Brains, never
// text. A click on a notice opens what it is about and marks it read (T2). On a phone the box
// is a bottom sheet with a second tab for what waits on the Phê duyệt page (v0.1.29). M12 D2-35, as in ma_nguon-mau: the box opens on the unread notices with
// "N chưa đọc" in its head and "Xem N tin đã đọc" under them, each notice has an X (with
// Hoàn tác) and says how long ago it came ("vừa xong", "5 phút"). 2E (bell round 2): "Nên báo" /
// "Không cần báo" under each notice, "Đã lọc (N)" for what the filter kept quiet, and the
// "Bộ lọc" panel in the box.
import { Bell, Brain, CheckCheck, Settings, SlidersHorizontal, X } from 'lucide-react';
import { type KeyboardEvent, lazy, Suspense, useCallback, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';
import { Link, useNavigate } from 'react-router';

import { openBrain } from '../../brains/api';
import { useBrains } from '../../brains/BrainsContext';
import { formatDayMonth, formatTime } from '../../ui/datetime';
import { Sheet } from '../../ui/Sheet';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { deleteInbox, type InboxItem, patchInbox, readAll } from '../tasks/api';
import { UndoToasts, useUndo } from '../tasks/UndoToasts';
import { type BrainUnread, brainsUnread, inboxCounts, listNotices, openTarget } from './api';
import './i18n';
import { FeedbackButtons, FilterPanel } from './filter';
import { CategoryIcon, categoryLabel } from './kinds';
import { PhoneNotice } from './PhoneNotice';
import './notify.css';

/** Only a phone shows it here, on its second tab: loaded when that tab opens. */
const ApprovalsList = lazy(() => import('../approvals/ApprovalsPage').then((m) => ({ default: m.ApprovalsList })));

/** How many notices the box shows (T1). */
export const BELL_ITEMS = 30;
/** How often the other Brains are counted while the page is visible. */
export const OTHERS_POLL_MS = 60_000;

interface Props {
  /** Unread notices of this Brain (kept by the shell from the live stream). */
  unread: number;
  /** Bumped for every notice that arrives on the live stream. */
  liveVersion: number;
  /** Something was marked read: the shell asks the server for the count again. */
  onChanged: () => void;
  /** The Thông báo page is the screen shown now. */
  current: boolean;
  /** Items waiting on the Phê duyệt page. On a phone they are a tab of the bell and count on it
   * (v0.1.29); null keeps the bell to notices only. */
  approvals?: number | null;
  /** "Ẩn nội dung" is on: the unread number is not shown or spoken. */
  hideCount?: boolean;
}

/** How long ago, as in ma_nguon-mau: "vừa xong", "N phút", "N giờ", then the day and time. */
export function ago(iso: string, t: TFunction, now: Date = new Date()): string {
  const minutes = Math.floor((now.getTime() - new Date(iso).getTime()) / 60_000);
  if (minutes < 1) return t('notify.bell.justNow');
  if (minutes < 60) return t('notify.bell.minutes', { count: minutes });
  if (minutes < 24 * 60) return t('notify.bell.hours', { count: Math.floor(minutes / 60) });
  return `${formatDayMonth(iso)} ${formatTime(iso)}`;
}

export function BellMenu({ unread, liveVersion, onChanged, current, approvals = null, hideCount = false }: Props) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { current: brain, brains } = useBrains();
  const phone = usePhone();
  const [open, setOpen] = useKept('bell.open', false);
  const [tab, setTab] = useKept<'notices' | 'approvals'>('bell.tab', 'notices');
  const [items, setItems] = useState<InboxItem[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [others, setOthers] = useState<BrainUnread[]>([]);
  // The box opens on the unread notices; "Xem N tin đã đọc" shows every notice.
  const [showRead, setShowRead] = useState(false);
  const [readCount, setReadCount] = useState(0);
  // "Đã lọc (N)" (2E): what the filter kept from ringing, opened on demand.
  const [filteredCount, setFilteredCount] = useState(0);
  const [showFiltered, setShowFiltered] = useState(false);
  const [filtered, setFiltered] = useState<InboxItem[] | null>(null);
  const [showFilter, setShowFilter] = useState(false);
  const [hidden, setHidden] = useState<Set<number>>(() => new Set());
  const undo = useUndo();
  const panelId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const several = brains.length > 1;

  const countOthers = useCallback(() => {
    if (!several) return;
    brainsUnread()
      .then((rows) => setOthers(rows.filter((r) => r.id !== brain.id && r.unread > 0)))
      .catch(() => undefined);
  }, [several, brain.id]);

  // Other Brains have no live stream here: count them now and then while the page is seen.
  useEffect(() => {
    if (!several) return undefined;
    countOthers();
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') countOthers();
    }, OTHERS_POLL_MS);
    return () => window.clearInterval(timer);
  }, [several, countOthers]);

  const load = useCallback(() => {
    listNotices({ view: showRead ? 'all' : 'unread', limit: BELL_ITEMS })
      .then((list) => {
        setItems(list);
        setFailed(false);
      })
      .catch(() => setFailed(true));
    inboxCounts('all')
      .then((counts) => {
        setReadCount(Math.max(0, counts.views.all - counts.views.unread));
        setFilteredCount(counts.views.filtered ?? 0);
      })
      .catch(() => undefined);
    if (showFiltered) {
      listNotices({ view: 'filtered', limit: BELL_ITEMS })
        .then(setFiltered)
        .catch(() => setFiltered([]));
    }
  }, [showRead, showFiltered]);

  useEffect(() => {
    if (open) load();
  }, [open, liveVersion, load]);

  useEffect(() => {
    if (!open) return undefined;
    countOthers();
    // On a phone the box is a bottom sheet, which looks after the focus and its own closing.
    if (!phone) panelRef.current?.querySelector<HTMLElement>('button:not([disabled]), a[href]')?.focus();
    const onPointer = (event: PointerEvent) => {
      if (!phone && !rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', onPointer);
    return () => document.removeEventListener('pointerdown', onPointer);
    // countOthers only when the box opens, not each time the Brain list changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, phone]);

  function close(focusButton = false) {
    setOpen(false);
    setShowRead(false);
    setShowFiltered(false);
    setShowFilter(false);
    setTab('notices');
    if (focusButton) buttonRef.current?.focus();
  }

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    // The sheet of a phone answers Esc itself, also for a menu opened over it.
    if (event.key === 'Escape' && open && !phone) {
      event.preventDefault();
      close(true);
    }
  }

  async function openItem(item: InboxItem) {
    close();
    navigate(await openTarget(item));
    if (!item.read) {
      try {
        await patchInbox(item.id, { read: true });
      } finally {
        onChanged();
        countOthers();
      }
    }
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
        load();
      },
    });
    // The row goes away: the focus stays in the box, on its head.
    panelRef.current?.querySelector<HTMLElement>('.nt-pop-head button:not([disabled]), .nt-pop-head a')?.focus();
  }

  async function setRead(item: InboxItem, read: boolean) {
    try {
      await patchInbox(item.id, { read });
      load();
    } finally {
      onChanged();
      countOthers();
    }
  }

  async function markAll() {
    try {
      await readAll();
      load();
    } finally {
      onChanged();
      countOthers();
    }
  }

  const shownOthers = several ? others : [];
  const otherUnread = shownOthers.reduce((sum, b) => sum + b.unread, 0);
  const waiting = phone ? (approvals ?? 0) : 0;
  const total = hideCount ? 0 : unread + otherUnread + waiting;
  const totalLabel = total > 99 ? '99+' : String(total);
  const shown = items?.filter((i) => !hidden.has(i.id)) ?? null;

  const otherBrains = shownOthers.length > 0 && (
    <div className="nt-pop-others" role="group" aria-label={t('notify.bell.otherBrains')}>
      {shownOthers.map((b) => (
        <button key={b.id} type="button" className="nt-pop-other" onClick={() => openBrain(b.id, '/notifications')}>
          <Brain aria-hidden="true" />
          <span>{t('notify.bell.otherBrain', { name: b.label, count: b.unread })}</span>
        </button>
      ))}
    </div>
  );
  const listNotice = (item: InboxItem) => (
    <PhoneNotice
      key={item.id}
      item={item}
      when={ago(item.created_at, t)}
      onOpen={() => void openItem(item)}
      onRead={() => void setRead(item, !item.read)}
      onDelete={() => remove(item)}
    />
  );
  const phoneBox = phone && (
    <Sheet
      title={t('notify.bell.title')}
      tall
      className="nt-sheet"
      closeLabel={t('notify.bell.close')}
      onClose={() => close(true)}
      actions={
        <>
          <button
            type="button"
            className="pb-ib quiet"
            aria-label={t('notify.bell.readAll')}
            disabled={unread === 0}
            onClick={() => void markAll()}
          >
            <CheckCheck aria-hidden="true" />
          </button>
          <button
            type="button"
            className="pb-ib quiet"
            aria-pressed={showFilter}
            aria-label={t('notify.filter.open')}
            onClick={() => {
              setTab('notices');
              setShowFilter((v) => !v);
            }}
          >
            <SlidersHorizontal aria-hidden="true" />
          </button>
          <Link to="/settings/notify" className="pb-ib quiet" aria-label={t('notify.bell.settings')} onClick={() => close()}>
            <Settings aria-hidden="true" />
          </Link>
          <button type="button" className="pb-ib quiet" aria-label={t('notify.bell.close')} onClick={() => close(true)}>
            <X aria-hidden="true" />
          </button>
        </>
      }
    >
      {approvals !== null && (
        <div className="ph-tabs" role="tablist" aria-label={t('notify.bell.title')}>
          <button type="button" role="tab" aria-selected={tab === 'notices'} onClick={() => setTab('notices')}>
            {t('notify.bell.title')} {unread > 0 && <i className="ph-n">{unread}</i>}
          </button>
          <button type="button" role="tab" aria-selected={tab === 'approvals'} onClick={() => setTab('approvals')}>
            {t('nav.approvals')} <i className={approvals > 0 ? 'ph-n' : 'ph-q'}>{approvals}</i>
          </button>
        </div>
      )}
      {tab === 'approvals' && (
        <div className="nt-sheet-approvals">
          <Suspense fallback={<p className="ph-empty">{t('notify.page.loading')}</p>}>
            <ApprovalsList tab="pending" liveVersion={liveVersion} />
          </Suspense>
          <Link to="/approvals" className="secondary nt-sheet-page" onClick={() => close()}>
            {t('notify.phone.openApprovals')}
          </Link>
        </div>
      )}
      {tab === 'notices' && showFilter && (
        <div className="nt-pop-filter" role="region" aria-label={t('notify.filter.title')}>
          <FilterPanel compact />
        </div>
      )}
      {tab === 'notices' && !showFilter && (
        <>
          {failed && (
            <p className="error" role="alert">
              {t('notify.bell.failed')}
            </p>
          )}
          {shown !== null && shown.length === 0 && !failed && (
            <p className="ph-empty">{showRead || readCount === 0 ? t('notify.bell.empty') : t('notify.bell.noneUnread')}</p>
          )}
          {shown !== null && shown.length > 0 && <ul className="ph-list">{shown.map(listNotice)}</ul>}
          {!showRead && readCount > 0 && shown !== null && (
            <button type="button" className="nt-pop-more" onClick={() => setShowRead(true)}>
              {t('notify.bell.showRead', { count: readCount })}
            </button>
          )}
          {filteredCount > 0 && (
            <button type="button" className="nt-pop-more" aria-expanded={showFiltered} onClick={() => setShowFiltered((v) => !v)}>
              {t('notify.filter.filteredBox', { count: filteredCount })}
            </button>
          )}
          {showFiltered && filtered !== null && <ul className="ph-list">{filtered.map(listNotice)}</ul>}
          {otherBrains}
          <Link to="/notifications" className="secondary nt-sheet-page" onClick={() => close()}>
            {t('notify.bell.openPage')}
          </Link>
        </>
      )}
    </Sheet>
  );

  return (
    <div className="nt-bell" ref={rootRef} onKeyDown={onKey}>
      <button
        ref={buttonRef}
        type="button"
        className={total > 0 ? 'tool-btn bell has-unread' : 'tool-btn bell'}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open && !phone ? panelId : undefined}
        aria-current={current ? 'page' : undefined}
        aria-label={
          waiting > 0 && !hideCount
            ? t('notify.phone.bellBoth', { notices: unread + otherUnread, approvals: waiting })
            : total > 0
              ? t('notify.bell.labelUnread', { count: total })
              : t('notify.bell.label')
        }
        onClick={() => (open ? close() : setOpen(true))}
      >
        {/* Only the bell and the count are shown (06/12); the spoken name stays
            "Thông báo, 3 chưa đọc" through aria-label. */}
        <Bell aria-hidden="true" />
        {total > 0 && (
          <span className="bell-count" aria-hidden="true">
            {totalLabel}
          </span>
        )}
      </button>
      {open && phone && phoneBox}
      {open && !phone && (
        <div className="nt-pop" id={panelId} role="dialog" aria-label={t('notify.bell.title')} ref={panelRef}>
          <div className="nt-pop-head">
            <span className="nt-pop-title">
              {t('notify.bell.title')}
              <small className="nt-pop-sub">
                {unread > 0 ? t('notify.bell.unreadCount', { count: unread }) : t('notify.bell.allRead')}
              </small>
            </span>
            <button type="button" className="secondary nt-pop-btn" disabled={unread === 0} onClick={() => void markAll()}>
              <CheckCheck aria-hidden="true" />
              {t('notify.bell.readAll')}
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-pressed={showFilter}
              aria-label={t('notify.filter.open')}
              title={t('notify.filter.open')}
              onClick={() => setShowFilter((v) => !v)}
            >
              <SlidersHorizontal aria-hidden="true" />
            </button>
            <Link
              to="/settings/notify"
              className="icon-btn"
              aria-label={t('notify.bell.settings')}
              title={t('notify.bell.settings')}
              onClick={() => close()}
            >
              <Settings aria-hidden="true" />
            </Link>
            <button type="button" className="icon-btn nt-pop-close" aria-label={t('notify.bell.close')} onClick={() => close(true)}>
              <X aria-hidden="true" />
            </button>
          </div>
          {showFilter && (
            <div className="nt-pop-filter" role="region" aria-label={t('notify.filter.title')}>
              <FilterPanel compact />
            </div>
          )}
          {!showFilter && failed && (
            <p className="error" role="alert">
              {t('notify.bell.failed')}
            </p>
          )}
          {!showFilter && shown !== null && shown.length === 0 && !failed && (
            <p className="nt-pop-empty">{showRead || readCount === 0 ? t('notify.bell.empty') : t('notify.bell.noneUnread')}</p>
          )}
          {!showFilter && shown !== null && shown.length > 0 && (
            <ul className="nt-pop-list">
              {shown.map((item) => (
                <li key={item.id} className="nt-pop-item">
                  <button
                    type="button"
                    className={`nt-pop-row${item.read ? '' : ' unread'}`}
                    onClick={() => void openItem(item)}
                  >
                    {!item.read && (
                      <span className="nt-dot">
                        <span className="visually-hidden">{t('notify.bell.unread')}</span>
                      </span>
                    )}
                    <CategoryIcon category={item.category} />
                    <span className="nt-pop-text">
                      <b>{item.title}</b>
                      <small>
                        {categoryLabel(item.category, t)}
                        {item.untrusted && ` · ${t('notify.page.untrusted')}`}
                      </small>
                    </span>
                    <time dateTime={item.created_at} className="nt-pop-time">
                      {ago(item.created_at, t)}
                    </time>
                  </button>
                  <button
                    type="button"
                    className="icon-btn nt-pop-del"
                    aria-label={`${t('notify.bell.delete')}: ${item.title}`}
                    title={t('notify.bell.delete')}
                    onClick={() => remove(item)}
                  >
                    <X aria-hidden="true" />
                  </button>
                  <FeedbackButtons item={item} />
                </li>
              ))}
            </ul>
          )}
          {!showFilter && !showRead && readCount > 0 && shown !== null && (
            <button type="button" className="nt-pop-more" onClick={() => setShowRead(true)}>
              {t('notify.bell.showRead', { count: readCount })}
            </button>
          )}
          {!showFilter && filteredCount > 0 && (
            <div className="nt-pop-filtered">
              <button
                type="button"
                className="nt-pop-more"
                aria-expanded={showFiltered}
                onClick={() => setShowFiltered((v) => !v)}
              >
                {t('notify.filter.filteredBox', { count: filteredCount })}
              </button>
              {showFiltered && filtered !== null && (
                <ul className="nt-pop-list">
                  {filtered.map((item) => (
                    <li key={item.id} className="nt-pop-item filtered">
                      <button type="button" className="nt-pop-row" onClick={() => void openItem(item)}>
                        <CategoryIcon category={item.category} />
                        <span className="nt-pop-text">
                          <b>{item.title}</b>
                          <small>
                            {t(`notify.groups.${item.group ?? 'other'}`, { defaultValue: categoryLabel(item.category, t) })}
                            {item.filtered && ` · ${t(`notify.filter.why.${item.filtered}`)}`}
                            {item.untrusted && ` · ${t('notify.page.untrusted')}`}
                          </small>
                        </span>
                        <time dateTime={item.created_at} className="nt-pop-time">
                          {ago(item.created_at, t)}
                        </time>
                      </button>
                      <FeedbackButtons item={item} />
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {otherBrains}
          <div className="nt-pop-foot">
            <Link to="/notifications" className="secondary" onClick={() => close()}>
              {t('notify.bell.openPage')}
            </Link>
          </div>
        </div>
      )}
      <UndoToasts undo={undo} />
    </div>
  );
}
