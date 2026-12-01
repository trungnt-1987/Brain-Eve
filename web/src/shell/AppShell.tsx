// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Eve One frame, laid out like the ma_nguon-mau dashboard at the owner's request (25/11):
// sidebar (logo, top rows, folding groups, System pinned at the bottom, language and collapse
// at the foot) | top bar (brain picker; Notifications, light/dark and Settings on the right)
// + the current screen under its title. Each screen has its own URL. On narrow screens the
// sidebar becomes a drawer, opened from "Thêm" in the phone bottom bar (M9 PR10, P4).
import { ChevronRight, Eye, EyeOff, Lock, Moon, PanelLeft, SlidersHorizontal, Sun, X } from 'lucide-react';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router';

import type { SessionInfo } from '../api';
import { useIdleLock } from '../auth/useIdleLock';
import '../auth/auth.css';
import { pagePath, sourcePath } from '../features/notify/api';
import { BellMenu } from '../features/notify/BellMenu';
import { NoticeToasts, useNoticeToasts } from '../features/notify/NoticeToasts';
import { NotificationsPage } from '../features/notify/NotificationsPage';
import { type InboxItem, patchInbox, unreadCount } from '../features/tasks/api';
import '../features/tasks/i18n';
import '../features/tasks/tasks.css';
import { TasksPage } from '../features/tasks/TasksPage';
import { useInboxStream } from '../features/tasks/useInboxStream';
import { WebhooksPage } from '../features/tasks/WebhooksPage';
import { ChannelsPage } from '../features/channels/ChannelsPage';
import { ModelsPage } from '../features/models/ModelsPage';
import { ConnectionsPage } from '../features/mcp/ConnectionsPage';
import { ToolsPage } from '../features/tools/ToolsPage';
import { ProjectPage } from '../features/projects/ProjectPage';
import { ProjectsPage } from '../features/projects/ProjectsPage';
import { BrainsPage } from '../brains/BrainsPage';
import { useBrains } from '../brains/BrainsContext';
import { BrainPage } from '../pages/BrainPage';
import { ChatPage } from '../pages/ChatPage';
import { LearningPage } from '../features/learning/LearningPage';
import { OverviewPage } from '../pages/OverviewPage';
import { PlannedPage } from '../pages/PlannedPage';
import { SettingsPage } from '../features/settings/SettingsPage';
import { UpdatePage } from '../features/update/UpdatePage';
import { useUpdateBrief } from '../features/update/useUpdateBrief';
import '../features/update/i18n';
import '../features/update/update.css';
import { ShortcutsHotkey } from '../features/settings/shortcuts';
import { version } from '../../package.json';
import { LanguageSwitch } from '../components/LanguageSwitch';
import { InstallButton, IosInstallHint } from '../pwa/PwaBands';
import { ScreenBoundary } from './ScreenBoundary';
import { applyPalette, cachedPalette, loadDisplay, resetDisplay } from '../ui/display';
import { useIsDark, useTheme } from '../ui/theme';
import { BottomBar } from './BottomBar';
import { BrainPicker } from './BrainPicker';
import { EveLockup } from './Logo';
import { type GroupId, HOME_PATH, NAV_GROUPS, NAV_TOP, type Screen, screenForPath } from './nav';
import './shell.css';

const COLLAPSE_KEY = 'eve.sidebar.collapsed';
const CLOSED_GROUPS_KEY = 'eve.nav.closed';

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(COLLAPSE_KEY) === '1';
  } catch {
    return false;
  }
}

function readClosedGroups(): GroupId[] {
  try {
    const value: unknown = JSON.parse(window.localStorage.getItem(CLOSED_GROUPS_KEY) ?? '[]');
    return Array.isArray(value) ? value.filter((id): id is GroupId => NAV_GROUPS.some((g) => g.id === id)) : [];
  } catch {
    return [];
  }
}

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
  /** Lock the session now (button, or the idle timer). */
  onLock: () => void;
  /** The account page changed something the session reports (PIN, lock time). */
  onSessionChange: (session: SessionInfo) => void;
}

/** Same line as the drawer and the bottom bar in shell.css. */
const NARROW = '(max-width: 720px)';

function useNarrow(): boolean {
  const query = () => typeof window.matchMedia === 'function' && window.matchMedia(NARROW).matches;
  const [narrow, setNarrow] = useState(query);
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return;
    const list = window.matchMedia(NARROW);
    const change = () => setNarrow(list.matches);
    list.addEventListener('change', change);
    return () => list.removeEventListener('change', change);
  }, []);
  return narrow;
}

export function AppShell({ session, onSignOut, onLock, onSessionChange }: Props) {
  const { t } = useTranslation();
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [closedGroups, setClosedGroups] = useState(readClosedGroups);
  const [drawer, setDrawer] = useState(false);
  const [unread, setUnread] = useState(0);
  const [liveVersion, setLiveVersion] = useState(0);
  const mainRef = useRef<HTMLElement>(null);
  const [, changeTheme] = useTheme();
  const dark = useIsDark();

  // Display choices of this account (M9.2): the cached palette paints before the first frame,
  // the server's answer follows; signing out goes back to Eve blue for the sign-in screen.
  useLayoutEffect(() => {
    applyPalette(cachedPalette());
    void loadDisplay();
    return () => resetDisplay();
  }, []);
  const [veiled, setVeiled] = useState(false);
  const [iosHint, setIosHint] = useState(false);
  const showRef = useRef<HTMLButtonElement>(null);

  useIdleLock(session.lock_minutes, onLock);

  // Only what can be seen can be reached with Tab or a screen reader (security review PR10b, L2/N1):
  // - while hidden, everything but the veil;
  // - on a phone, the drawer is a dialog: while it is open the screen and the bottom bar behind
  //   its scrim are out of reach, and while it is closed (off screen) the drawer itself is.
  // This runs before the drawer's focus effect below, so the drawer is reachable when it opens.
  const narrow = useNarrow();
  useEffect(() => {
    const app = document.querySelector('.app');
    if (!app) return;
    for (const el of Array.from(app.children)) {
      if (el.classList.contains('veil') || el.classList.contains('scrim')) continue;
      const side = el.classList.contains('side');
      const away = veiled || (narrow && (side ? !drawer : drawer));
      if (away) el.setAttribute('inert', '');
      else el.removeAttribute('inert');
    }
    if (veiled) showRef.current?.focus();
  }, [veiled, narrow, drawer]);

  const refresh = useCallback(() => {
    unreadCount()
      .then((r) => setUnread(r.count))
      .catch(() => undefined);
  }, []);

  const toasts = useNoticeToasts();
  const { current: brain } = useBrains();
  // A newer release is out (round 13 U8: a red dot in the menu, plus one bell notice).
  const updateBrief = useUpdateBrief(session.role === 'owner');

  const stream = useInboxStream(
    (item) => {
      setLiveVersion((n) => n + 1);
      // A kind whose bell is off arrives already read: it is kept but not counted (T4).
      if (!item.read && !item.archived) setUnread((n) => n + 1);
      toasts.offer(item);
    },
    (count) => setUnread(count),
  );

  /** A toast opens what its notice is about and marks it read (T2, T6). */
  const openNotice = useCallback(
    (item: InboxItem) => {
      navigate(sourcePath(item));
      if (!item.read) {
        patchInbox(item.id, { read: true })
          .catch(() => undefined)
          .finally(refresh);
      }
    },
    [navigate, refresh],
  );

  useEffect(() => {
    refresh();
    // A click on a push notification focuses this tab and asks for the notice's screen: in this
    // Brain the router goes there, a notice of another Brain loads that Brain (ADR 0012).
    const onMessage = (event: MessageEvent<{ type?: string; url?: string }>) => {
      if (event.data?.type !== 'eve-open') return;
      const target = pagePath(String(event.data.url ?? '/notifications'), window.location.origin, brain.id);
      if (target === null) return;
      if (target.brain === brain.id) navigate(target.path === '/' ? '/notifications' : target.path);
      else window.location.assign(`/b/${target.brain}${target.path}`);
    };
    navigator.serviceWorker?.addEventListener('message', onMessage);
    return () => navigator.serviceWorker?.removeEventListener('message', onMessage);
  }, [refresh, navigate, brain.id]);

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

  // The drawer opens from "Thêm" in the bottom bar (round 12 P4): the focus goes into it, and
  // back to "Thêm" when it closes without following a link.
  const moreRef = useRef<HTMLButtonElement>(null);
  const drawerCloseRef = useRef<HTMLButtonElement>(null);
  const drawerWasOpen = useRef(false);
  const followedLink = useRef(false);
  useEffect(() => {
    if (drawer) drawerCloseRef.current?.focus();
    else if (drawerWasOpen.current) {
      // After a link the new screen takes the focus; otherwise "Thêm" does.
      if (followedLink.current) mainRef.current?.focus({ preventScroll: true });
      else if (!document.activeElement || document.activeElement === document.body || document.activeElement.closest('.side'))
        moreRef.current?.focus();
    }
    followedLink.current = false;
    drawerWasOpen.current = drawer;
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

  function toggleGroup(id: GroupId) {
    setClosedGroups((list) => {
      const next = list.includes(id) ? list.filter((g) => g !== id) : [...list, id];
      try {
        window.localStorage.setItem(CLOSED_GROUPS_KEY, JSON.stringify(next));
      } catch {
        // ignore: the choice just will not survive a reload
      }
      return next;
    });
  }

  /** Screens that carry a red dot now. */
  const dotted = (id: Screen['id']) => id === 'update' && updateBrief.available;

  function navLink({ id, path, icon: Icon, planned }: Screen) {
    const label = t(`nav.${id}`);
    const dot = dotted(id);
    const full = dot ? `${label} (${t('update.dot')})` : label;
    return (
      <NavLink
        key={id}
        to={path}
        className="nav-link"
        title={collapsed ? full : undefined}
        aria-label={dot ? full : undefined}
      >
        <Icon aria-hidden="true" />
        <span className="nav-label">{label}</span>
        {dot && <span className="nav-dot" aria-hidden="true" />}
        {planned && (
          <span className="nav-soon" aria-hidden="true">
            {t('shell.soon')}
          </span>
        )}
      </NavLink>
    );
  }

  function navGroup(group: (typeof NAV_GROUPS)[number]) {
    const open = !closedGroups.includes(group.id);
    const label = t(`nav.group.${group.id}`);
    const GroupIcon = group.icon;
    const hasActive = group.items.some((item) => item.id === screen?.id);
    const groupDot = !open && group.items.some((item) => dotted(item.id));
    return (
      <div key={group.id} className={`nav-group${open ? '' : ' closed'}${hasActive ? ' has-active' : ''}`}>
        <button
          type="button"
          className="nav-grp-btn"
          aria-expanded={open}
          aria-controls={`nav-grp-${group.id}`}
          aria-label={groupDot ? `${label} (${t('update.dot')})` : undefined}
          onClick={() => toggleGroup(group.id)}
        >
          <GroupIcon aria-hidden="true" />
          <span className="nav-label">{label}</span>
          {/* Folded, the group still tells that something inside wants a look. */}
          {groupDot && <span className="nav-dot" aria-hidden="true" />}
          <ChevronRight className="nav-grp-chev" aria-hidden="true" />
        </button>
        {/* A folded group still shows its icons on the collapsed rail. */}
        <div
          className="nav-grp-items"
          id={`nav-grp-${group.id}`}
          role="group"
          aria-label={label}
          hidden={!open && !collapsed}
        >
          {group.items.map(navLink)}
        </div>
      </div>
    );
  }

  const ScreenIcon = screen?.icon;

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
          if ((event.target as Element).closest('a')) {
            followedLink.current = drawer;
            setDrawer(false);
          }
        }}
      >
        <div className="side-head">
          <NavLink to={HOME_PATH} className="side-brand" aria-label={t('app.name')}>
            <EveLockup />
          </NavLink>
          <button
            type="button"
            ref={drawerCloseRef}
            className="icon-btn drawer-close"
            aria-label={t('shell.closeMenu')}
            onClick={() => setDrawer(false)}
          >
            <X aria-hidden="true" />
          </button>
        </div>
        <nav className="side-nav" aria-label={t('shell.mainNav')}>
          <div className="nav-top">{NAV_TOP.map(navLink)}</div>
          <div className="nav-groups">{NAV_GROUPS.filter((g) => !g.foot).map(navGroup)}</div>
          <div className="nav-foot">{NAV_GROUPS.filter((g) => g.foot).map(navGroup)}</div>
        </nav>
        <div className="side-foot">
          <InstallButton compact={collapsed} onIos={() => setIosHint(true)} />
          <div className="side-lang">
            <LanguageSwitch account />
          </div>
          <div className="side-meta">
            <button
              type="button"
              className="icon-btn only-wide"
              aria-label={collapsed ? t('shell.expand') : t('shell.collapse')}
              title={collapsed ? t('shell.expand') : t('shell.collapse')}
              aria-pressed={collapsed}
              onClick={toggleCollapsed}
            >
              <PanelLeft aria-hidden="true" />
            </button>
            <span className="side-ver">
              {t('app.name')} v{version}
            </span>
          </div>
        </div>
      </aside>
      <div className="scrim" aria-hidden="true" onClick={() => setDrawer(false)} />
      <div className="main">
        <header className="topbar">
          <BrainPicker />
          <div className="topbar-actions">
            <BellMenu
              unread={unread}
              liveVersion={liveVersion}
              onChanged={refresh}
              current={screen?.id === 'notifications'}
              hideCount={veiled}
            />
            <button
              type="button"
              className="icon-btn"
              aria-label={t('shell.toggleTheme', { mode: t(`shell.themes.${dark ? 'light' : 'dark'}`) })}
              title={t('shell.toggleTheme', { mode: t(`shell.themes.${dark ? 'light' : 'dark'}`) })}
              onClick={() => changeTheme(dark ? 'light' : 'dark')}
            >
              {dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
            </button>
            <button
              type="button"
              className="icon-btn"
              aria-label={t('shell.hide')}
              title={t('shell.hide')}
              onClick={() => setVeiled(true)}
            >
              <EyeOff aria-hidden="true" />
            </button>
            <button type="button" className="icon-btn" aria-label={t('shell.lock')} title={t('shell.lock')} onClick={onLock}>
              <Lock aria-hidden="true" />
            </button>
            {/* On a phone the top bar has no room for six 44 px controls and the Brain name
                (PR10, P5); Settings stays two taps away in "Thêm". */}
            <Link
              to="/settings"
              className="icon-btn only-wide"
              aria-label={t('nav.settings')}
              title={t('nav.settings')}
              aria-current={screen?.id === 'settings' ? 'page' : undefined}
            >
              <SlidersHorizontal aria-hidden="true" />
            </Link>
          </div>
        </header>
        <main id="main" className="content" ref={mainRef} tabIndex={-1}>
          <div className="page-head">
            {ScreenIcon && <ScreenIcon className="page-head-icon" aria-hidden="true" />}
            <div>
              <h1>{title}</h1>
              {screen && <p className="page-sub">{t(`sub.${screen.id}`)}</p>}
            </div>
          </div>
          <ScreenBoundary resetKey={location.pathname}>
          <Routes>
            <Route index element={<Navigate to={HOME_PATH} replace />} />
            <Route path="overview" element={<OverviewPage session={session} liveVersion={liveVersion} />} />
            <Route path="chat" element={<ChatPage />} />
            <Route path="brain" element={<BrainPage />} />
            <Route path="tasks" element={<TasksPage />} />
            {/* Nhắc hẹn is the "Eve làm" tab of Nhiệm vụ since round 10 (B3). */}
            <Route path="reminders" element={<Navigate to="/tasks?tab=eve" replace />} />
            <Route path="webhooks" element={<WebhooksPage />} />
            <Route
              path="notifications"
              element={<NotificationsPage liveVersion={liveVersion} stream={stream} onChanged={refresh} />}
            />
            <Route path="inbox" element={<Navigate to="/notifications" replace />} />
            <Route path="learning" element={<LearningPage />} />
            <Route path="projects" element={<ProjectsPage />} />
            <Route path="projects/:projectId" element={<ProjectPage />} />
            <Route path="tools" element={<ToolsPage />} />
            <Route path="connections" element={<ConnectionsPage />} />
            <Route path="channels" element={<ChannelsPage />} />
            <Route path="models" element={<ModelsPage />} />
            <Route path="backup" element={<PlannedPage screen="backup" />} />
            {['settings', 'settings/:section'].map((path) => (
              <Route
                key={path}
                path={path}
                element={
                  <SettingsPage session={session} onSignOut={onSignOut} onLock={onLock} onSessionChange={onSessionChange} />
                }
              />
            ))}
            <Route path="brains" element={<BrainsPage />} />
            <Route path="update" element={<UpdatePage />} />
            {/* Account moved into Settings (round 12 S2). */}
            <Route path="account" element={<Navigate to="/settings/account" replace />} />
            <Route path="*" element={<Navigate to={HOME_PATH} replace />} />
          </Routes>
          </ScreenBoundary>
        </main>
      </div>
      {/* Behind the veil the bar is inert; its unread number is dropped too, for screen readers
          that do not honour inert. */}
      <BottomBar ref={moreRef} unread={veiled ? 0 : unread} menuOpen={drawer} onMenu={() => setDrawer((open) => !open)} />
      {/* Hidden behind the veil: a toast must not show what the veil covers. */}
      {!veiled && <NoticeToasts state={toasts} onOpen={openNotice} />}
      {!veiled && <ShortcutsHotkey />}
      {!veiled && <IosInstallHint open={iosHint} onClose={() => setIosHint(false)} />}
      {veiled && (
        <div className="veil" role="dialog" aria-modal="true" aria-labelledby="veil-title">
          <div className="veil-box">
            <EyeOff aria-hidden="true" />
            <p id="veil-title">{t('shell.veiled')}</p>
            <button type="button" ref={showRef} className="btn-soft" onClick={() => setVeiled(false)}>
              <Eye aria-hidden="true" />
              {t('shell.show')}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
