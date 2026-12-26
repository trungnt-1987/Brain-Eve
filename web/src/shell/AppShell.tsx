// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Eve One frame: sidebar (logo, the daily screens, one folding group, then the account button
// and the collapse switch at the foot) | top bar (Brain picker; Notifications and Lock on the
// right) + the current screen under its title. Each screen has its own URL. On narrow screens
// the sidebar gives way to a bottom sheet, opened from "Thêm" in the phone bottom bar, and the top bar
// to one row with the screen's name and its actions (v0.1.29, shell/phone/).
// M9.2 UI review (owner, 30/11, G1/G4): Settings moved from the top bar into the account menu.
// M12 (owner, 02/12): no "hide the content" any more; lock, language and light/dark are one row
// of icon buttons at the foot, the version line shows the version alone with "Đăng xuất".
import { ChevronRight, Lock, Moon, PanelLeft, Sun } from 'lucide-react';
import { lazy, type ReactNode, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router';

import type { SessionInfo } from '../api';
import { useIdleLock } from '../auth/useIdleLock';
import '../auth/auth.css';
import { handleScreens, inDesktop } from '../desktop/bridge';
import '../features/update/update.css';
import { AccountNudges } from '../features/welcome/AccountNudges';
import '../features/approvals/ApprovalsButton';
import { pagePath, sourcePath } from '../features/notify/api';
import { BellMenu } from '../features/notify/BellMenu';
import { NoticeToasts, useNoticeToasts } from '../features/notify/NoticeToasts';
import { ConfirmHost } from '../ui/ConfirmDialog';
import { type InboxItem, patchInbox, unreadCount } from '../features/tasks/api';
import '../features/tasks/tasks.css';
import { useInboxStream } from '../features/tasks/useInboxStream';
import { useBrains } from '../brains/BrainsContext';
import { OverviewPage } from '../pages/OverviewPage';
import {
  ApprovalsPage,
  BrainPage,
  ChannelsPage,
  ChatbotsPage,
  ChatPage,
  ConnectPage,
  FilesPage,
  LearningPage,
  MeetingsPage,
  NotificationsPage,
  PartnersPage,
  ProjectPage,
  ProjectsPage,
  RecurringPage,
  ScreenLoading,
  SettingsPage,
  SkillsPage,
  TasksPage,
  TeamsPage,
  WebhooksPage,
  StorePage,
} from './screens';
import { useUpdateBrief } from '../features/update/useUpdateBrief';
import { formatDateTime } from '../ui/datetime';
import { ShortcutsHotkey } from '../features/settings/shortcuts';
import { version } from '../../package.json';
import { InstallButton, IosInstallHint } from '../pwa/PwaBands';
import { ScreenBoundary } from './ScreenBoundary';
import { applyPalette, cachedPalette, loadDisplay, resetDisplay } from '../ui/display';
import { isShown, onSeenAgain } from '../ui/seen';
import { useIsDark, useTheme } from '../ui/theme';
import { FootTools, SignedInAs, SystemSettingsLink } from './AccountMenu';
import { BottomBar } from './BottomBar';
import { HeaderSlot } from './HeaderSlot';
import { BrainPicker } from './BrainPicker';
import { BRAND_NAME, EveLockup } from './Logo';
import { startPresence } from '../pwa/presence';
import { noteStep } from '../ui/layers';
import { forgetKept } from '../ui/useKept';
import { usePhone } from '../ui/usePhone';
import { type GroupId, HOME_PATH, MOVED, NAV_GROUPS, NAV_TOP, type Screen, screenForPath } from './nav';
import { MenuSheet } from './phone/MenuSheet';
import { PhoneBarProvider, PhoneBell } from './phone/PhoneBar';
import './shell.css';
import './phone/phone.css';

/** The version line of Eve for Windows. */
const UpdateLine = lazy(() => import('../desktop/window').then((m) => ({ default: m.UpdateLine })));

/** How long the live stream may take to say the number of unread notices. */
const FIRST_COUNT_MS = 3000;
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

/** An old address: the same query and hash at the new one (G2, G3). */
function Moved({ to }: { to: string }) {
  const { search, hash } = useLocation();
  return <Navigate to={`${to}${search}${hash}`} replace />;
}

export function AppShell({ session, onSignOut, onLock, onSessionChange }: Props) {
  const { t, i18n } = useTranslation();
  const i18nHas = (key: string) => i18n.exists(key);
  const location = useLocation();
  const navigate = useNavigate();
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const [closedGroups, setClosedGroups] = useState(readClosedGroups);
  const phone = usePhone();
  const [menu, setMenu] = useState(false);
  const [unread, setUnread] = useState(0);
  const [liveVersion, setLiveVersion] = useState(0);
  const mainRef = useRef<HTMLElement>(null);
  const [, changeTheme] = useTheme();
  const dark = useIsDark();
  const themeLabel = t('shell.toggleTheme', { mode: t(`shell.themes.${dark ? 'light' : 'dark'}`) });

  // Display choices of this account (M9.2): the cached palette paints before the first frame,
  // the server's answer follows; signing out goes back to Eve blue for the sign-in screen.
  useLayoutEffect(() => {
    applyPalette(cachedPalette());
    void loadDisplay();
    return () => resetDisplay();
  }, []);
  const [iosHint, setIosHint] = useState(false);

  // The style sheets of the phone layout look for this mark (shell/phone/phone.css): the sheets and
  // dialogs hang on <body>, outside the shell.
  useLayoutEffect(() => {
    document.documentElement.classList.toggle('phone-ui', phone);
    return () => document.documentElement.classList.remove('phone-ui');
  }, [phone]);

  // Nothing could open it again before the first PIN of Eve for Windows.
  useIdleLock(session.no_secret ? 0 : session.lock_minutes, onLock);

  // Ids of notices counted from the live stream since the server last gave the number: one
  // that arrives twice (a reconnect, another tab) is counted once (v0.1.13).
  const counted = useRef<Set<number>>(new Set());
  /** The server gave the number, or was asked for it. */
  const heard = useRef(false);
  const refresh = useCallback(() => {
    heard.current = true;
    unreadCount()
      .then((r) => {
        counted.current.clear();
        setUnread(r.count);
      })
      .catch(() => undefined);
  }, []);

  // The number on the bell is only a copy: reading on a phone or in another tab leaves it stale
  // here. Ask the server again when this page is seen again and once a minute while it is.
  useEffect(() => {
    const stop = onSeenAgain(refresh);
    const timer = window.setInterval(() => {
      if (isShown()) refresh();
    }, 60_000);
    // The live stream says the first number; where it cannot (cut off by a proxy), ask for it.
    const first = window.setTimeout(() => {
      if (!heard.current) refresh();
    }, typeof EventSource === 'undefined' ? 0 : FIRST_COUNT_MS);
    return () => {
      stop();
      window.clearInterval(timer);
      window.clearTimeout(first);
    };
  }, [refresh]);

  const toasts = useNoticeToasts();
  const { current: brain } = useBrains();
  // A newer release is out (round 13 U8: a red dot in the menu, plus one bell notice).
  const updateBrief = useUpdateBrief(session.role === 'owner');
  // Version line at the foot of the sidebar: the server's own version and the commit it was built
  // from (owner only; anyone else sees the web build's number), so the owner can tell which build
  // runs between two releases (Hỏi đáp 01/12).
  const running = updateBrief.running;
  const versionTitle = running
    ? [
        t('shell.versionTitle', { version: running.version }),
        running.commit ? t('shell.versionCommit', { commit: running.commit }) : null,
        running.built_at ? t('shell.versionBuilt', { when: formatDateTime(running.built_at) }) : null,
      ]
        .filter(Boolean)
        .join('\n')
    : undefined;

  const stream = useInboxStream(
    (item) => {
      setLiveVersion((n) => n + 1);
      // A kind whose bell is off arrives already read: it is kept but not counted (T4).
      if (!item.read && !item.archived && !counted.current.has(item.id)) {
        counted.current.add(item.id);
        setUnread((n) => n + 1);
      }
      toasts.offer(item);
    },
    (count) => {
      heard.current = true;
      counted.current.clear();
      setUnread(count);
    },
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

  // Which chat this page shows, for the phone (2E table N4).
  useEffect(() => startPresence(), []);

  useEffect(() => {
    // A click on a push notification focuses this tab and asks for the notice's screen: in this
    // Brain the router goes there, a notice of another Brain loads that Brain (ADR 0012).
    const open = (url: string) => {
      const target = pagePath(url, window.location.origin, brain.id);
      if (target === null) return;
      if (target.brain === brain.id) navigate(target.path === '/' ? '/notifications' : target.path);
      else window.location.assign(`/b/${target.brain}${target.path}`);
    };
    const onMessage = (event: MessageEvent<{ type?: string; url?: string }>) => {
      if (event.data?.type === 'eve-open') open(String(event.data.url ?? '/notifications'));
    };
    navigator.serviceWorker?.addEventListener('message', onMessage);
    const stopScreens = handleScreens(open); // Eve for Windows: the tray menu, a notice of Windows
    return () => {
      navigator.serviceWorker?.removeEventListener('message', onMessage);
      stopScreens();
    };
  }, [navigate, brain.id]);

  const screen = screenForPath(location.pathname);
  const title = screen ? t(`nav.${screen.id}`) : t('app.name');

  // Where the browser's Back starts from (a phone closes the open sheet first).
  useEffect(noteStep, [location]);

  // What was typed in a form that a change of layout closed goes no further than its screen.
  useEffect(() => forgetKept, [location.pathname]);

  // Window title per screen.
  useEffect(() => {
    document.title = screen ? `${title} · ${t('app.name')}` : t('app.name');
  }, [screen, title, t]);

  // "Thêm" of the bottom bar opens the menu sheet; after a link the new screen takes the focus,
  // otherwise the sheet gives it back to "Thêm".
  const followedLink = useRef(false);
  const closeMenu = useCallback((followed: boolean) => {
    followedLink.current = followed;
    setMenu(false);
  }, []);
  useEffect(() => {
    if (!menu && followedLink.current) {
      followedLink.current = false;
      mainRef.current?.focus({ preventScroll: true });
    }
  }, [menu]);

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

  function navLink({ id, path, icon: Icon }: Screen) {
    const label = t(`nav.${id}`);
    return (
      <NavLink key={id} to={path} className="nav-link" title={collapsed ? label : undefined}>
        <Icon aria-hidden="true" />
        <span className="nav-label">{label}</span>
      </NavLink>
    );
  }

  function navGroup(group: (typeof NAV_GROUPS)[number]) {
    const open = !closedGroups.includes(group.id);
    const label = t(`nav.group.${group.id}`);
    const GroupIcon = group.icon;
    const hasActive = group.items.some((item) => item.id === screen?.id);
    return (
      <div key={group.id} className={`nav-group${open ? '' : ' closed'}${hasActive ? ' has-active' : ''}`}>
        <button
          type="button"
          className="nav-grp-btn"
          aria-expanded={open}
          aria-controls={`nav-grp-${group.id}`}
          onClick={() => toggleGroup(group.id)}
        >
          <GroupIcon aria-hidden="true" />
          <span className="nav-label">{label}</span>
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

  const help = screen && i18nHas(`sub.${screen.id}`) ? t(`sub.${screen.id}`) : undefined;
  // "Phê duyệt" next to the bell (shared approval queue, Đợt 3 3A), on a phone too (v0.1.31).
  const bell = (
    <>
      <HeaderSlot name="approvals" liveVersion={liveVersion} screenId={screen?.id ?? null} />
      <BellMenu unread={unread} liveVersion={liveVersion} onChanged={refresh} current={screen?.id === 'notifications'} />
    </>
  );

  const shell = (bar: ReactNode, full: boolean) => (
    <div className={`app${collapsed ? ' collapsed' : ''}${phone ? ' phone' : ''}${full ? ' phone-full' : ''}`}>
      <a className="skip-link" href="#main" onClick={() => mainRef.current?.focus()}>
        {t('shell.skip')}
      </a>
      {!phone && (
        <aside className="side" aria-label={t('shell.sidebar')}>
          <div className="side-head">
            <NavLink to={HOME_PATH} className="side-brand" aria-label={BRAND_NAME}>
              <EveLockup />
            </NavLink>
          </div>
          <nav className="side-nav" aria-label={t('shell.mainNav')}>
            <div className="nav-top">{NAV_TOP.map(navLink)}</div>
            <div className="nav-groups">{NAV_GROUPS.map(navGroup)}</div>
          </nav>
          <div className="side-foot">
            <InstallButton compact={collapsed} onIos={() => setIosHint(true)} />
            <SystemSettingsLink inSettings={screen?.id === 'settings'} updateDot={updateBrief.available} />
            <div className="foot-row">
              <SignedInAs session={session} />
              <FootTools />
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
              <span className="side-ver" title={versionTitle}>
                v{running?.version ?? version}
              </span>
            </div>
          </div>
        </aside>
      )}
      <div className="main">
        {phone ? (
          <header className="topbar pb">
            <PhoneBell value={bell}>{bar}</PhoneBell>
          </header>
        ) : (
          <header className="topbar">
            <BrainPicker />
            <div className="topbar-actions">
              {bell}
              {/* Light/dark beside the lock as well as in the sidebar foot (owner, M12 03/12). */}
              <button
                type="button"
                className="icon-btn tool-btn tool-plain"
                aria-label={themeLabel}
                title={themeLabel}
                onClick={() => changeTheme(dark ? 'light' : 'dark')}
              >
                {dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
              </button>
              <button type="button" className="icon-btn tool-btn tool-plain" aria-label={t('shell.lock')} title={t('shell.lock')} onClick={onLock}>
                <Lock aria-hidden="true" />
              </button>
            </div>
          </header>
        )}
        <main id="main" className="content" ref={mainRef} tabIndex={-1}>
          {!phone && (
            <div className="page-head">
              {ScreenIcon && <ScreenIcon className="page-head-icon" aria-hidden="true" />}
              <div>
                <h1>{title}</h1>
                {/* "Trò chuyện" has no line under its title (owner, M12 02/12). */}
                {help && <p className="page-sub">{help}</p>}
              </div>
            </div>
          )}
          {inDesktop() && (
            <Suspense fallback={null}>
              <UpdateLine />
            </Suspense>
          )}
          <AccountNudges session={session} onSessionChange={onSessionChange} />
          <ScreenBoundary resetKey={location.pathname}>
          <Suspense fallback={<ScreenLoading />}>
          <Routes>
            <Route index element={<Navigate to={HOME_PATH} replace />} />
            <Route path="overview" element={<OverviewPage session={session} liveVersion={liveVersion} unread={unread} />} />
            <Route path="chat" element={<ChatPage />} />
            <Route path="brain" element={<BrainPage />} />
            <Route path="files" element={<FilesPage />} />
            <Route path="tasks" element={<TasksPage />} />
            {/* Nhắc hẹn is the "Eve làm" tab of Nhiệm vụ since round 10 (B3). */}
            <Route path="reminders" element={<Navigate to="/tasks?tab=eve" replace />} />
            <Route
              path="notifications"
              element={<NotificationsPage liveVersion={liveVersion} stream={stream} onChanged={refresh} />}
            />
            <Route path="inbox" element={<Navigate to="/notifications" replace />} />
            {/* "Phê duyệt" next to the bell (v0.0.3 Đợt 3, 3A): owner only. */}
            <Route path="approvals" element={<ApprovalsPage liveVersion={liveVersion} />} />
            <Route path="learning" element={<LearningPage />} />
            <Route path="partners" element={<PartnersPage session={session} />} />
            <Route path="chatbots" element={<ChatbotsPage />} />
            <Route path="teams" element={<TeamsPage />} />
            <Route path="skills" element={<SkillsPage owner={session.role === 'owner'} />} />
            <Route path="recurring" element={<RecurringPage />} />
            <Route path="meetings/*" element={<MeetingsPage />} />
            <Route path="projects" element={<ProjectsPage />} />
            <Route path="projects/:projectId" element={<ProjectPage />} />
            {['connections', 'connections/:tab'].map((path) => (
              <Route key={path} path={path} element={<ConnectPage />} />
            ))}
            {/* Own screens since M12 (owner 03/12), were tabs of "Kết nối". */}
            <Route path="channels" element={<ChannelsPage />} />
            <Route path="webhooks" element={<WebhooksPage />} />
            <Route path="store" element={<StorePage />} />
            {['settings', 'settings/:section'].map((path) => (
              <Route
                key={path}
                path={path}
                element={
                  <SettingsPage
                    session={session}
                    onSignOut={onSignOut}
                    onLock={onLock}
                    onSessionChange={onSessionChange}
                    updateDot={updateBrief.available}
                  />
                }
              />
            ))}
            {/* Addresses from before the regrouping (round 12 S2, M9.2 G2/G3). */}
            {MOVED.map(({ from, to }) => (
              <Route key={from} path={from.slice(1)} element={<Moved to={to} />} />
            ))}
            <Route path="*" element={<Navigate to={HOME_PATH} replace />} />
          </Routes>
          </Suspense>
          </ScreenBoundary>
        </main>
      </div>
      <BottomBar menuOpen={menu} onMenu={() => setMenu(true)} />
      {phone && menu && (
        <MenuSheet
          session={session}
          version={`v${running?.version ?? version}`}
          updateDot={updateBrief.available}
          install={<InstallButton compact={false} onIos={() => setIosHint(true)} />}
          onLock={onLock}
          onClose={closeMenu}
        />
      )}
      <NoticeToasts state={toasts} onOpen={openNotice} />
      <ConfirmHost />
      <ShortcutsHotkey />
      <IosInstallHint open={iosHint} onClose={() => setIosHint(false)} />
    </div>
  );

  return (
    <PhoneBarProvider title={title} help={help}>
      {shell}
    </PhoneBarProvider>
  );
}
