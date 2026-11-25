// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The screens of Eve One, in sidebar order (decision round 2). Paths are language-neutral
// so a link keeps working when the owner switches between Vietnamese and English.
import {
  Archive,
  Bell,
  Brain,
  Clock,
  LayoutDashboard,
  type LucideIcon,
  MessageCircle,
  Settings,
  Sparkles,
  SquareKanban,
} from 'lucide-react';

export type ScreenId =
  | 'overview'
  | 'chat'
  | 'brain'
  | 'tasks'
  | 'reminders'
  | 'notifications'
  | 'learning'
  | 'backup'
  | 'settings';

export interface Screen {
  id: ScreenId;
  path: string;
  icon: LucideIcon;
}

export const SCREENS: readonly Screen[] = [
  { id: 'overview', path: '/overview', icon: LayoutDashboard },
  { id: 'chat', path: '/chat', icon: MessageCircle },
  { id: 'brain', path: '/brain', icon: Brain },
  { id: 'tasks', path: '/tasks', icon: SquareKanban },
  { id: 'reminders', path: '/reminders', icon: Clock },
  { id: 'notifications', path: '/notifications', icon: Bell },
  { id: 'learning', path: '/learning', icon: Sparkles },
  { id: 'backup', path: '/backup', icon: Archive },
  { id: 'settings', path: '/settings', icon: Settings },
];

/** Screens in the sidebar. Notifications sit behind the bell at the top right and Settings
 *  in the account menu (owner feedback 25/11). */
export const MAIN_SCREENS = SCREENS.filter((s) => s.id !== 'settings' && s.id !== 'notifications');

export const HOME_PATH = '/overview';

export function screenForPath(pathname: string): Screen | undefined {
  return SCREENS.find((s) => pathname === s.path || pathname.startsWith(`${s.path}/`));
}
