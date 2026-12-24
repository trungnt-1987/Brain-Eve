// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The screens of Eve One and how the sidebar groups them. Paths are language-neutral so a link
// keeps working when the owner switches between Vietnamese and English.
//
// M9.2 UI review (owner, 30/11, G1-G5): the sidebar has the daily screens on top and one group
// "Học và kết nối"; MCP, channels and webhooks are the three tabs of one "Kết nối" screen; the
// admin screens (Brains, Models, Tools, Backup) are sections of Settings, opened from the
// account button at the foot. Screens that are not built yet are not in the menu.
// v0.0.3 A4 (owner 05/12 U1): Team sits in "Công việc & học tập", right after Nhiệm vụ.
// M12 (owner, 02/12): Dự án and Nhiệm vụ fold into a group "Công việc" above "Học và kết nối".
// M12 (owner, 03/12): "Kết nối" splits into three screens of that group: Kết nối MCP, Kênh nhắn tin
// and Webhook; the old tab addresses /connections/channels and /connections/webhooks send there.
// Then Tự học moves into "Công việc & học tập" and the group below is just "Kết nối" (its id stays
// 'learn' so a folded group is remembered).
// Icons (owner, 03/12): Second Brain takes the brain of the Brain picker, Dự án an open folder (no
// longer a kanban like Nhiệm vụ), Kênh nhắn tin two speech bubbles.
import {
  AudioLines,
  Bell,
  Bot,
  Brain,
  BriefcaseBusiness,
  FolderOpen,
  FolderTree,
  Headset,
  LayoutDashboard,
  type LucideIcon,
  MessageCircle,
  MessagesSquare,
  Plug,
  Repeat,
  Settings,
  ShieldCheck,
  Sparkles,
  SquareKanban,
  Store,
  Users,
  UsersRound,
  Wand2,
  Webhook,
} from 'lucide-react';

export type ScreenId =
  | 'chat'
  | 'projects'
  | 'overview'
  | 'brain'
  | 'files'
  | 'learning'
  | 'partners'
  | 'chatbots'
  | 'skills'
  | 'tasks'
  | 'teams'
  | 'recurring'
  | 'meetings'
  | 'connections'
  | 'channels'
  | 'webhooks'
  | 'store'
  | 'settings'
  | 'notifications'
  | 'approvals';

export interface Screen {
  id: ScreenId;
  path: string;
  icon: LucideIcon;
}

export const SCREENS: readonly Screen[] = [
  { id: 'overview', path: '/overview', icon: LayoutDashboard },
  { id: 'chat', path: '/chat', icon: MessageCircle },
  { id: 'projects', path: '/projects', icon: FolderOpen },
  { id: 'tasks', path: '/tasks', icon: SquareKanban },
  // Cuộc họp (v0.1.30): recordings and, later, minutes.
  { id: 'meetings', path: '/meetings', icon: AudioLines },
  { id: 'teams', path: '/teams', icon: Users },
  { id: 'recurring', path: '/recurring', icon: Repeat },
  { id: 'brain', path: '/brain', icon: Brain },
  { id: 'files', path: '/files', icon: FolderTree },
  { id: 'learning', path: '/learning', icon: Sparkles },
  { id: 'partners', path: '/partners', icon: UsersRound },
  // Chatbot (v0.0.3 Đợt 3, 3A; Q10): customer bots made from a Trợ lý.
  { id: 'chatbots', path: '/chatbots', icon: Headset },
  { id: 'skills', path: '/skills', icon: Wand2 },
  { id: 'connections', path: '/connections', icon: Plug },
  { id: 'channels', path: '/channels', icon: MessagesSquare },
  { id: 'webhooks', path: '/webhooks', icon: Webhook },
  // Eve Store (v0.1.24): packs of assistants and skills, the last row of the Kết nối group.
  { id: 'store', path: '/store', icon: Store },
  { id: 'settings', path: '/settings', icon: Settings },
  { id: 'notifications', path: '/notifications', icon: Bell },
  // Behind the "Phê duyệt" button next to the bell (v0.0.3 Đợt 3, 3A), not in the sidebar.
  { id: 'approvals', path: '/approvals', icon: ShieldCheck },
];

const BY_ID = Object.fromEntries(SCREENS.map((s) => [s.id, s])) as Record<ScreenId, Screen>;

/** One screen by its id. */
export const screenById = (id: ScreenId): Screen => BY_ID[id];

export type GroupId = 'work' | 'ai' | 'learn';

export interface NavGroup {
  id: GroupId;
  icon: LucideIcon;
  items: readonly Screen[];
}

/** Rows that stand alone at the top of the sidebar: what the owner uses every day (G1). */
export const NAV_TOP: readonly Screen[] = [BY_ID.overview, BY_ID.chat, BY_ID.brain, BY_ID.files];

/** Notifications sit behind the bell, Settings behind the account button, so neither is in a
 * group. Kỹ năng and Trợ lý sit in "Công việc & học tập" (v0.0.3, owner 05/12 C1: no "Năng lực" group). */
export const NAV_GROUPS: readonly NavGroup[] = [
  // Cổng 3 (owner 15/12, A2): four parts. The top rows above stay without a title; then Công việc,
  // Trợ lý AI and Kết nối (the id 'learn' stays so a folded group is remembered). Nothing is dropped:
  // Phê duyệt and Thông báo sit in the top bar, the admin screens in Settings.
  { id: 'work', icon: BriefcaseBusiness, items: [BY_ID.projects, BY_ID.tasks, BY_ID.meetings, BY_ID.recurring] },
  { id: 'ai', icon: Bot, items: [BY_ID.partners, BY_ID.teams, BY_ID.chatbots, BY_ID.skills, BY_ID.learning] },
  { id: 'learn', icon: Plug, items: [BY_ID.connections, BY_ID.channels, BY_ID.webhooks, BY_ID.store] },
];

/** Addresses from before the regrouping, and where they go now (G2, G3): saved links, bell
 * notices and other screens keep working. */
export const MOVED: readonly { from: string; to: string }[] = [
  { from: '/connections/channels', to: '/channels' },
  { from: '/connections/webhooks', to: '/webhooks' },
  { from: '/brains', to: '/settings/brains' },
  { from: '/tools', to: '/settings/tools' },
  { from: '/models', to: '/settings/models' },
  { from: '/engine', to: '/settings/models' },
  { from: '/backup', to: '/settings/backup' },
  { from: '/update', to: '/settings/update' },
  { from: '/account', to: '/settings/account' },
];

export const HOME_PATH = '/overview';

export function screenForPath(pathname: string): Screen | undefined {
  return SCREENS.find((s) => pathname === s.path || pathname.startsWith(`${s.path}/`));
}
