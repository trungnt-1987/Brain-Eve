// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Screens load on demand (Cổng 3, v0.1.8, item 1.8): the first page opens with the shell and the
// Overview only; each other screen is fetched the first time it is opened, so the start is lighter,
// most of all on a phone. Overview stays in the main file because it is the page everyone lands on.
import { lazy } from 'react';
import { useTranslation } from 'react-i18next';

export const ChatPage = lazy(() => import('../pages/ChatPage').then((m) => ({ default: m.ChatPage })));
export const BrainPage = lazy(() => import('../pages/BrainPage').then((m) => ({ default: m.BrainPage })));
export const FilesPage = lazy(() => import('../features/files/FilesPage').then((m) => ({ default: m.FilesPage })));
export const TasksPage = lazy(() => import('../features/tasks/TasksPage').then((m) => ({ default: m.TasksPage })));
export const WebhooksPage = lazy(() => import('../features/tasks/WebhooksPage').then((m) => ({ default: m.WebhooksPage })));
export const ApprovalsPage = lazy(() => import('../features/approvals/ApprovalsPage').then((m) => ({ default: m.ApprovalsPage })));
export const NotificationsPage = lazy(() => import('../features/notify/NotificationsPage').then((m) => ({ default: m.NotificationsPage })));
export const LearningPage = lazy(() => import('../features/learning/LearningPage').then((m) => ({ default: m.LearningPage })));
export const PartnersPage = lazy(() => import('../features/partners/PartnersPage').then((m) => ({ default: m.PartnersPage })));
export const ChatbotsPage = lazy(() => import('../features/chatbots/ChatbotsPage').then((m) => ({ default: m.ChatbotsPage })));
export const TeamsPage = lazy(() => import('../features/teams/TeamsPage').then((m) => ({ default: m.TeamsPage })));
export const StorePage = lazy(() => import('../features/store/StorePage').then((m) => ({ default: m.StorePage })));
export const SkillsPage = lazy(() => import('../features/skills/SkillsPage').then((m) => ({ default: m.SkillsPage })));
export const RecurringPage = lazy(() => import('../features/recurring/RecurringPage').then((m) => ({ default: m.RecurringPage })));
export const MeetingsPage = lazy(() => import('../features/meetings/MeetingsPage').then((m) => ({ default: m.MeetingsPage })));
export const ProjectsPage = lazy(() => import('../features/projects/ProjectsPage').then((m) => ({ default: m.ProjectsPage })));
export const ProjectPage = lazy(() => import('../features/projects/ProjectPage').then((m) => ({ default: m.ProjectPage })));
export const ConnectPage = lazy(() => import('../features/connect/ConnectPage').then((m) => ({ default: m.ConnectPage })));
export const ChannelsPage = lazy(() => import('../features/channels/ChannelsPage').then((m) => ({ default: m.ChannelsPage })));
export const SettingsPage = lazy(() => import('../features/settings/SettingsPage').then((m) => ({ default: m.SettingsPage })));

/** Shown while a screen is being fetched; announced to screen readers as a status. */
export function ScreenLoading() {
  const { t } = useTranslation();
  return (
    <p className="screen-loading" role="status">
      {t('common.loading')}
    </p>
  );
}
