// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The bell (round 11, T1 and T7): a box under the bell with the 20 newest notices of this Brain,
// "Đọc hết" and "Mở trang Thông báo", and under them a line for each other Brain that has
// unread notices. The number on the bell counts every Brain; only counts cross Brains, never
// text. A click on a notice opens what it is about and marks it read (T2). On a phone the box
// covers the screen.
import { Bell, Brain, CheckCheck, Settings, X } from 'lucide-react';
import { type KeyboardEvent, useCallback, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';

import { openBrain } from '../../brains/api';
import { useBrains } from '../../brains/BrainsContext';
import { formatDayMonth, formatTime, sameDay } from '../../ui/datetime';
import { type InboxItem, patchInbox, readAll } from '../tasks/api';
import { type BrainUnread, brainsUnread, listNotices, sourcePath } from './api';
import './i18n';
import { CategoryIcon } from './kinds';
import './notify.css';

/** How many notices the box shows (T1). */
export const BELL_ITEMS = 20;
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
  /** "Ẩn nội dung" is on: the unread number is not shown or spoken. */
  hideCount?: boolean;
}

function shortWhen(iso: string): string {
  return sameDay(iso, new Date()) ? formatTime(iso) : formatDayMonth(iso);
}

export function BellMenu({ unread, liveVersion, onChanged, current, hideCount = false }: Props) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { current: brain, brains } = useBrains();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<InboxItem[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [others, setOthers] = useState<BrainUnread[]>([]);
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
    listNotices({ view: 'all', limit: BELL_ITEMS })
      .then((list) => {
        setItems(list);
        setFailed(false);
      })
      .catch(() => setFailed(true));
  }, []);

  useEffect(() => {
    if (open) load();
  }, [open, liveVersion, load]);

  useEffect(() => {
    if (!open) return undefined;
    countOthers();
    panelRef.current?.querySelector<HTMLElement>('button:not([disabled]), a[href]')?.focus();
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', onPointer);
    return () => document.removeEventListener('pointerdown', onPointer);
    // countOthers only when the box opens, not each time the Brain list changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  function close(focusButton = false) {
    setOpen(false);
    if (focusButton) buttonRef.current?.focus();
  }

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape' && open) {
      event.preventDefault();
      close(true);
    }
  }

  async function openItem(item: InboxItem) {
    close();
    navigate(sourcePath(item));
    if (!item.read) {
      try {
        await patchInbox(item.id, { read: true });
      } finally {
        onChanged();
      }
    }
  }

  async function markAll() {
    try {
      await readAll();
      load();
    } finally {
      onChanged();
    }
  }

  const shownOthers = several ? others : [];
  const otherUnread = shownOthers.reduce((sum, b) => sum + b.unread, 0);
  const total = hideCount ? 0 : unread + otherUnread;
  const totalLabel = total > 99 ? '99+' : String(total);

  return (
    <div className="nt-bell" ref={rootRef} onKeyDown={onKey}>
      <button
        ref={buttonRef}
        type="button"
        className="bell"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        aria-current={current ? 'page' : undefined}
        aria-label={total > 0 ? t('notify.bell.labelUnread', { count: total }) : t('notify.bell.label')}
        onClick={() => (open ? close() : setOpen(true))}
      >
        <Bell aria-hidden="true" />
        <span className="bell-text">{t('notify.bell.label')}</span>
        {/* A space between the word and the count, so the visible text reads "Thông báo 3" and
            the spoken name "Thông báo, 3 chưa đọc" starts with it (WCAG 2.5.3). Flex drops it. */}
        {total > 0 && ' '}
        {total > 0 && (
          <span className="bell-count" aria-hidden="true">
            {totalLabel}
          </span>
        )}
      </button>
      {open && (
        <div className="nt-pop" id={panelId} role="dialog" aria-label={t('notify.bell.title')} ref={panelRef}>
          <div className="nt-pop-head">
            <span className="nt-pop-title">{t('notify.bell.title')}</span>
            <button type="button" className="btn-soft nt-pop-btn" disabled={unread === 0} onClick={() => void markAll()}>
              <CheckCheck aria-hidden="true" />
              {t('notify.bell.readAll')}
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
          {failed && (
            <p className="error" role="alert">
              {t('notify.bell.failed')}
            </p>
          )}
          {items !== null && items.length === 0 && !failed && <p className="nt-pop-empty">{t('notify.bell.empty')}</p>}
          {items !== null && items.length > 0 && (
            <ul className="nt-pop-list">
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    className={`nt-pop-row${item.read ? '' : ' unread'}`}
                    onClick={() => void openItem(item)}
                  >
                    <CategoryIcon category={item.category} />
                    <span className="nt-pop-text">
                      <b>{item.title}</b>
                      <small>
                        {t(`notify.categories.${item.category}`)}
                        {item.untrusted && ` · ${t('notify.page.untrusted')}`}
                      </small>
                    </span>
                    <time dateTime={item.created_at} className="nt-pop-time">
                      {shortWhen(item.created_at)}
                    </time>
                    {!item.read && (
                      <span className="nt-dot">
                        <span className="visually-hidden">{t('notify.bell.unread')}</span>
                      </span>
                    )}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {shownOthers.length > 0 && (
            <div className="nt-pop-others" role="group" aria-label={t('notify.bell.otherBrains')}>
              {shownOthers.map((b) => (
                <button key={b.id} type="button" className="nt-pop-other" onClick={() => openBrain(b.id, '/notifications')}>
                  <Brain aria-hidden="true" />
                  <span>{t('notify.bell.otherBrain', { name: b.label, count: b.unread })}</span>
                </button>
              ))}
            </div>
          )}
          <div className="nt-pop-foot">
            <Link to="/notifications" className="btn-soft" onClick={() => close()}>
              {t('notify.bell.openPage')}
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
