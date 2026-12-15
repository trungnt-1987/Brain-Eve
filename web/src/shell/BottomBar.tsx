// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Phone bottom bar (round 12 P4; order and items changed by the owner 04/12/2026), left to right:
// Thêm (opens the whole menu) · Dự án · Nhiệm vụ · Trò chuyện · Tổng quan. Notifications stay on
// the bell of the top bar. Shown below 720 px only; the ☰ button in the top bar is gone there.
// Every target is at least 48 px tall.
import { FolderOpen, LayoutDashboard, Menu, MessageCircle, SquareKanban } from 'lucide-react';
import { forwardRef, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { NavLink } from 'react-router';

interface Props {
  menuOpen: boolean;
  onMenu: () => void;
}

/** A field that gets the focus while partly under the bar is moved up above it (WCAG 2.2, 2.4.11).
 * The browser scrolls only a field that is fully out of sight; one cut by the fixed bar, such as a
 * tall text box, stayed half hidden. scrollIntoView keeps html's scroll-padding-bottom (the bar). */
function useFocusAboveBar(): void {
  useEffect(() => {
    function onFocus(event: FocusEvent) {
      const el = event.target;
      if (!(el instanceof HTMLElement) || el.closest('.bottombar')) return;
      const bar = document.querySelector('.bottombar');
      if (!bar || getComputedStyle(bar).display === 'none') return;
      const top = bar.getBoundingClientRect().top;
      if (el.getBoundingClientRect().bottom > top + 1) el.scrollIntoView?.({ block: 'nearest' });
    }
    document.addEventListener('focusin', onFocus);
    return () => document.removeEventListener('focusin', onFocus);
  }, []);
}

const LINKS = [
  { id: 'projects', path: '/projects', icon: FolderOpen },
  { id: 'tasks', path: '/tasks', icon: SquareKanban },
  { id: 'chat', path: '/chat', icon: MessageCircle },
  { id: 'overview', path: '/overview', icon: LayoutDashboard },
] as const;

export const BottomBar = forwardRef<HTMLButtonElement, Props>(function BottomBar({ menuOpen, onMenu }, moreRef) {
  const { t } = useTranslation();
  useFocusAboveBar();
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
