// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Phone bottom bar (round 12 P4; order and items changed by the owner 04/12/2026), left to right:
// Thêm (opens the whole menu) · Dự án · Nhiệm vụ · Trò chuyện · Tổng quan. Notifications stay on
// the bell of the top bar. Shown below 720 px only; the ☰ button in the top bar is gone there.
// Every target is at least 48 px tall.
import { FolderOpen, LayoutDashboard, Menu, MessageCircle, SquareKanban } from 'lucide-react';
import { forwardRef } from 'react';
import { useTranslation } from 'react-i18next';
import { NavLink } from 'react-router';

interface Props {
  menuOpen: boolean;
  onMenu: () => void;
}

const LINKS = [
  { id: 'projects', path: '/projects', icon: FolderOpen },
  { id: 'tasks', path: '/tasks', icon: SquareKanban },
  { id: 'chat', path: '/chat', icon: MessageCircle },
  { id: 'overview', path: '/overview', icon: LayoutDashboard },
] as const;

export const BottomBar = forwardRef<HTMLButtonElement, Props>(function BottomBar({ menuOpen, onMenu }, moreRef) {
  const { t } = useTranslation();
  return (
    <nav className="bottombar" aria-label={t('shell.bottomNav')}>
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
      {LINKS.map(({ id, path, icon: Icon }) => (
        <NavLink key={id} to={path} className="bb-item">
          <Icon aria-hidden="true" />
          <span>{t(`nav.short.${id}`, { defaultValue: t(`nav.${id}`) })}</span>
        </NavLink>
      ))}
    </nav>
  );
});
