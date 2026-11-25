// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Eve One frame: sidebar (logo, screens, account menu) | top bar + the current screen.
// Each screen has its own URL. On narrow screens the sidebar becomes a drawer.
import { Bell, Menu, Moon, PanelLeft, Sun, X } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router';

import type { SessionInfo } from '../api';
import { unreadCount } from '../features/tasks/api';
import '../features/tasks/i18n';
import { InboxPage } from '../features/tasks/InboxPage';
import { JobsPage } from '../features/tasks/JobsPage';
import { KanbanBoard } from '../features/tasks/KanbanBoard';
import '../features/tasks/tasks.css';
import { useInboxStream } from '../features/tasks/useInboxStream';
import { BrainPage } from '../pages/BrainPage';
import { ChatPage } from '../pages/ChatPage';
import { LearningPage } from '../pages/LearningPage';
import { OverviewPage } from '../pages/OverviewPage';
import { PlannedPage } from '../pages/PlannedPage';
import { SettingsPage } from '../pages/SettingsPage';
import { AccountMenu } from './AccountMenu';
import { EveLockup } from './Logo';
import { useTheme } from '../ui/theme';
import { HOME_PATH, MAIN_SCREENS, screenForPath } from './nav';
import './shell.css';

const COLLAPSE_KEY = 'eve.sidebar.collapsed';

/** The mode the page shows now; "system" resolves through the OS setting. */
function effectiveDark(theme: string): boolean {
  if (theme === 'dark') return true;
  if (theme === 'light') return false;
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches;
}

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(COLLAPSE_KEY) === '1';
  } catch {
    return false;
  }
}

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
}

export function AppShell({ session, onSignOut }: Props) {
  const { t } = useTranslation();
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [drawer, setDrawer] = useState(false);
  const [unread, setUnread] = useState(0);
  const [liveVersion, setLiveVersion] = useState(0);
  const mainRef = useRef<HTMLElement>(null);
  const [theme, changeTheme] = useTheme();
  const dark = effectiveDark(theme);

  const refresh = useCallback(() => {
    unreadCount()
      .then((r) => setUnread(r.count))
      .catch(() => undefined);
  }, []);

  const stream = useInboxStream(
    () => {
      setLiveVersion((n) => n + 1);
      setUnread((n) => n + 1);
    },
    (count) => setUnread(count),
  );

  useEffect(() => {
    refresh();
    // A click on a push notification focuses this tab and asks for the inbox.
    const onMessage = (event: MessageEvent<{ type?: string }>) => {
      if (event.data?.type === 'eve-open') navigate('/notifications');
    };
    navigator.serviceWorker?.addEventListener('message', onMessage);
    return () => navigator.serviceWorker?.removeEventListener('message', onMessage);
  }, [refresh, navigate]);

  const screen = screenForPath(location.pathname);
  const title = screen ? t(`nav.${screen.id}`) : t('app.name');

  // Window title per screen.
  useEffect(() => {
    document.title = screen ? `${title} · ${t('app.name')}` : t('app.name');
  }, [screen, title, t]);

  // Escape closes the drawer.
  useEffect(() => {
    if (!drawer) return;
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') setDrawer(false);
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [drawer]);

  function toggleCollapsed() {
    setCollapsed((value) => {
      try {
        window.localStorage.setItem(COLLAPSE_KEY, value ? '0' : '1');
      } catch {
        // ignore: the choice just will not survive a reload
      }
      return !value;
    });
  }

  const unreadLabel = unread > 99 ? '99+' : String(unread);

  return (
    <div className={`app${collapsed ? ' collapsed' : ''}${drawer ? ' drawer-open' : ''}`}>
      <a className="skip-link" href="#main" onClick={() => mainRef.current?.focus()}>
        {t('shell.skip')}
      </a>
      {/* Following any link in the sidebar closes the drawer on narrow screens. */}
      <aside
        className="side"
        aria-label={t('shell.sidebar')}
        onClick={(event) => {
          if ((event.target as Element).closest('a')) setDrawer(false);
        }}
      >
        <div className="side-head">
          <NavLink to={HOME_PATH} className="side-brand" aria-label={t('app.name')}>
            <EveLockup />
          </NavLink>
          <button type="button" className="icon-btn drawer-close" aria-label={t('shell.closeMenu')} onClick={() => setDrawer(false)}>
            <X aria-hidden="true" />
          </button>
        </div>
        <nav className="side-nav" aria-label={t('shell.mainNav')}>
          {MAIN_SCREENS.map(({ id, path, icon: Icon }) => {
            const label = t(`nav.${id}`);
            return (
              <NavLink key={id} to={path} className="nav-link" title={collapsed ? label : undefined}>
                <Icon aria-hidden="true" />
                <span className="nav-label">{label}</span>
              </NavLink>
            );
          })}
        </nav>
        <AccountMenu session={session} onSignOut={onSignOut} />
      </aside>
      <div className="scrim" aria-hidden="true" onClick={() => setDrawer(false)} />
      <div className="main">
        <header className="topbar">
          <button
            type="button"
            className="icon-btn only-wide"
            aria-label={collapsed ? t('shell.expand') : t('shell.collapse')}
            aria-pressed={collapsed}
            onClick={toggleCollapsed}
          >
            <PanelLeft aria-hidden="true" />
          </button>
          <button
            type="button"
            className="icon-btn only-narrow"
            aria-label={t('shell.openMenu')}
            aria-expanded={drawer}
            onClick={() => setDrawer(true)}
          >
            <Menu aria-hidden="true" />
          </button>
          <h1>{title}</h1>
          <div className="topbar-actions">
            <button
              type="button"
              className="icon-btn"
              aria-label={t('shell.toggleTheme', { mode: t(`shell.themes.${dark ? 'light' : 'dark'}`) })}
              title={t('shell.toggleTheme', { mode: t(`shell.themes.${dark ? 'light' : 'dark'}`) })}
              onClick={() => changeTheme(dark ? 'light' : 'dark')}
            >
              {dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
            </button>
            <Link
              to="/notifications"
              className="bell"
              aria-current={screen?.id === 'notifications' ? 'page' : undefined}
              aria-label={unread > 0 ? t('shell.bellUnread', { count: unread }) : t('nav.notifications')}
            >
              <Bell aria-hidden="true" />
              <span className="bell-text">{t('nav.notifications')}</span>
              {unread > 0 && (
                <span className="bell-count" aria-hidden="true">
                  {unreadLabel}
                </span>
              )}
            </Link>
          </div>
        </header>
        <main id="main" className="content" ref={mainRef} tabIndex={-1}>
          <Routes>
            <Route index element={<Navigate to={HOME_PATH} replace />} />
            <Route path="overview" element={<OverviewPage session={session} />} />
            <Route path="chat" element={<ChatPage />} />
            <Route path="brain" element={<BrainPage />} />
            <Route path="tasks" element={<KanbanBoard />} />
            <Route path="reminders" element={<JobsPage />} />
            <Route
              path="notifications"
              element={<InboxPage liveVersion={liveVersion} stream={stream} onChanged={refresh} />}
            />
            <Route path="inbox" element={<Navigate to="/notifications" replace />} />
            <Route path="learning" element={<LearningPage />} />
            <Route path="backup" element={<PlannedPage screen="backup" />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="*" element={<Navigate to={HOME_PATH} replace />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
