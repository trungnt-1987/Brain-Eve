// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Small pieces shared by the projects screens: the icon tile and error messages.
import type { TFunction } from 'i18next';
import {
  BookOpen,
  Briefcase,
  Camera,
  ChartColumn,
  Code,
  Folder,
  GraduationCap,
  Heart,
  House,
  type LucideIcon,
  Music,
  Network,
  Rocket,
  Server,
  Shield,
  Star,
  Wrench,
} from 'lucide-react';

import { ApiError } from '../../api';

export const PROJECT_ICONS: Record<string, LucideIcon> = {
  folder: Folder,
  briefcase: Briefcase,
  book: BookOpen,
  code: Code,
  server: Server,
  shield: Shield,
  network: Network,
  chart: ChartColumn,
  home: House,
  heart: Heart,
  star: Star,
  rocket: Rocket,
  graduation: GraduationCap,
  wrench: Wrench,
  camera: Camera,
  music: Music,
};

/** The coloured square with the project's icon. */
export function ProjectTile({ icon, color, size = 'md' }: { icon: string; color: string; size?: 'sm' | 'md' | 'lg' }) {
  const Icon = PROJECT_ICONS[icon] ?? Folder;
  return (
    <span className={`proj-tile proj-tile-${size} proj-c-${color}`} aria-hidden="true">
      <Icon />
    </span>
  );
}

/** A translated message for an API error from the projects endpoints. */
export function projectError(err: unknown, t: TFunction, maxBytes = 20 * 1024 * 1024): string {
  if (!(err instanceof ApiError)) return t('projects.errors.generic', { message: (err as Error).message });
  const mb = Math.round(maxBytes / (1024 * 1024));
  const reason = typeof err.details.reason === 'string' ? err.details.reason : '';
  if (err.code === 'invalid_document' && reason) {
    return t(`projects.errors.reasons.${reason}`, { defaultValue: t('projects.errors.reasons.unreadable') });
  }
  if (err.code === 'conflict' && typeof err.details.name === 'string') return t('projects.errors.duplicate');
  if (err.code === 'conflict' && err.message.includes('already')) return t('projects.errors.duplicate');
  const known = [
    'invalid_project',
    'limit_reached',
    'drive_unavailable',
    'conflict',
    'wrong_code',
    'account_locked',
    'too_large',
    'not_found',
    'rate_limited',
  ];
  if (known.includes(err.code)) {
    return t(`projects.errors.${err.code}`, { mb, limit: String(err.details.limit ?? '') });
  }
  return t('projects.errors.generic', { message: err.message });
}

/** Local date and time in the owner's language. */
export function formatWhen(iso: string, language: string): string {
  return new Date(iso).toLocaleString(language === 'vi' ? 'vi-VN' : 'en-GB', {
    dateStyle: 'short',
    timeStyle: 'short',
  });
}

export function formatDay(iso: string, language: string): string {
  return new Date(iso).toLocaleDateString(language === 'vi' ? 'vi-VN' : 'en-GB');
}
