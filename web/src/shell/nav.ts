// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The screens of Eve One and how the sidebar groups them. Owner feedback 25/11: lay the menu
// out the way the ma_nguon-mau dashboard does (a few rows on top, then groups that fold, with
// "System" pinned to the bottom); names and places get tuned later. Only the layout idea is
// taken from that project, nothing of its code. Paths are language-neutral so a link keeps
// working when the owner switches between Vietnamese and English.
import {
  Archive,
  Bell,
  Brain,
  CircleArrowUp,
  Cpu,
  FolderKanban,
  LayoutDashboard,
  Link2,
  type LucideIcon,
  MessageCircle,
  Network,
  Plug,
  Send,
  Settings,
  SlidersHorizontal,
  Sparkles,
  SquareKanban,
  Toolbox,
  UserRound,
  Webhook,
} from 'lucide-react';

export type ScreenId =
  | 'chat'
  | 'projects'
  | 'overview'
  | 'brain'
  | 'learning'
  | 'tools'
  | 'tasks'
  | 'connections'
  | 'channels'
  | 'webhooks'
  | 'engine'
  | 'backup'
  | 'settings'
  | 'account'
  | 'notifications'
  | 'brains'
  | 'update';

export interface Screen {
  id: ScreenId;
  path: string;
  icon: LucideIcon;
  /** The screen's web view is not built yet; it shows a placeholder. */
  planned?: boolean;
}

export const SCREENS: readonly Screen[] = [
  { id: 'chat', path: '/chat', icon: MessageCircle },
  { id: 'projects', path: '/projects', icon: FolderKanban },
  { id: 'overview', path: '/overview', icon: LayoutDashboard },
  { id: 'brain', path: '/brain', icon: Network },
  { id: 'learning', path: '/learning', icon: Sparkles },
  { id: 'tools', path: '/tools', icon: Toolbox },
  { id: 'tasks', path: '/tasks', icon: SquareKanban },
  { id: 'connections', path: '/connections', icon: Plug },
  { id: 'channels', path: '/channels', icon: Send },
  { id: 'webhooks', path: '/webhooks', icon: Webhook },
  { id: 'engine', path: '/engine', icon: Cpu, planned: true },
  { id: 'backup', path: '/backup', icon: Archive, planned: true },
  { id: 'settings', path: '/settings', icon: Settings },
  { id: 'account', path: '/account', icon: UserRound },
  { id: 'notifications', path: '/notifications', icon: Bell },
  { id: 'brains', path: '/brains', icon: Brain },
  { id: 'update', path: '/update', icon: CircleArrowUp },
];

const BY_ID = Object.fromEntries(SCREENS.map((s) => [s.id, s])) as Record<ScreenId, Screen>;

export type GroupId = 'brain' | 'skills' | 'connect' | 'system';

export interface NavGroup {
  id: GroupId;
  icon: LucideIcon;
  items: readonly Screen[];
  /** Pinned to the bottom of the sidebar. */
  foot?: boolean;
}

/** Rows that stand alone at the top of the sidebar, outside every group. Round 10 (B3):
 * "Nhiệm vụ" (tasks and Eve's reminders together) joins them and the "Việc" group goes. */
export const NAV_TOP: readonly Screen[] = [BY_ID.chat, BY_ID.projects, BY_ID.tasks];

/** Notifications sit behind the bell at the top right, so they are in no group. Owner, round 6
 * (B1): Tools lives under System, right below Backup. The Skills group ("Năng lực") comes back
 * when the skills/agents/workflows screen (EVE-113) is built; an empty group is not shown. */
export const NAV_GROUPS: readonly NavGroup[] = [
  { id: 'brain', icon: Brain, items: [BY_ID.overview, BY_ID.brain, BY_ID.learning] },
  { id: 'connect', icon: Link2, items: [BY_ID.connections, BY_ID.channels, BY_ID.webhooks] },
  {
    id: 'system',
    icon: SlidersHorizontal,
    // Account is a section of Settings since M9 PR9 (round 12 S2). "Cập nhật" sits right above
    // Settings (owner, 28/11; M9 PR11a).
    items: [BY_ID.brains, BY_ID.engine, BY_ID.backup, BY_ID.tools, BY_ID.update, BY_ID.settings],
    foot: true,
  },
];

export const HOME_PATH = '/overview';

export function screenForPath(pathname: string): Screen | undefined {
  return SCREENS.find((s) => pathname === s.path || pathname.startsWith(`${s.path}/`));
}
