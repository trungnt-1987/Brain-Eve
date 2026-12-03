// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Phone bottom bar (round 12 P4): Tổng quan · Trò chuyện · Nhiệm vụ · Thông báo (with the
// unread number) · Thêm, which opens the whole menu. Shown below 720 px only; the ☰ button in
// the top bar is gone there. Every target is at least 48 px tall.
import { Bell, LayoutDashboard, Menu, MessageCircle, SquareKanban } from 'lucide-react';
import { forwardRef } from 'react';
import { useTranslation } from 'react-i18next';
import { NavLink } from 'react-router';

interface Props {
  unread: number;
  menuOpen: boolean;
  onMenu: () => void;
}

const LINKS = [
  { id: 'overview', path: '/overview', icon: LayoutDashboard },
  { id: 'chat', path: '/chat', icon: MessageCircle },
  { id: 'tasks', path: '/tasks', icon: SquareKanban },
] as const;

export const BottomBar = forwardRef<HTMLButtonElement, Props>(function BottomBar({ unread, menuOpen, onMenu }, moreRef) {
  const { t } = useTranslation();
  const count = unread > 99 ? '99+' : String(unread);
  return (
    <nav className="bottombar" aria-label={t('shell.bottomNav')}>
      {LINKS.map(({ id, path, icon: Icon }) => (
        <NavLink key={id} to={path} className="bb-item">
          <Icon aria-hidden="true" />
          <span>{t(`nav.short.${id}`, { defaultValue: t(`nav.${id}`) })}</span>
        </NavLink>
      ))}
      {/* The word comes first in the markup and the icon is moved above it by CSS (order), so
          the visible text reads "Thông báo 3", as the spoken name "Thông báo, 3 chưa đọc"
          starts (WCAG 2.5.3). The space between them is not drawn in a grid. */}
      <NavLink
        to="/notifications"
        className="bb-item bb-notices"
        aria-label={unread > 0 ? t('notify.bell.labelUnread', { count: unread }) : t('nav.notifications')}
      >
        <span className="bb-label" aria-hidden="true">
          {t('nav.notifications')}
        </span>{' '}
        <span className="bb-icon">
          <Bell aria-hidden="true" />
          {unread > 0 && (
            <span className="bb-count" aria-hidden="true">
              {count}
            </span>
          )}
        </span>
      </NavLink>
      {/* The name starts with the word on screen (WCAG 2.5.3) and differs from the "Thêm" (Add)
          buttons of the screens. */}
      <button
        type="button"
        className="bb-item"
        ref={moreRef}
        aria-label={t('shell.moreLabel')}
        aria-expanded={menuOpen}
        onClick={onMenu}
      >
        <Menu aria-hidden="true" />
        <span aria-hidden="true">{t('shell.more')}</span>
      </button>
    </nav>
  );
});
