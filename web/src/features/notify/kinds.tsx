// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What the bell, the toasts and the Thông báo page share: an icon per kind of notice, the
// title shown for text from outside, and the day group of a notice.
import { AlarmClock, CircleAlert, CircleCheck, type LucideIcon, NotebookPen, Repeat, Server, Sparkles, Webhook } from 'lucide-react';
import type { TFunction } from 'i18next';

import { currentOptions, sameDay } from '../../ui/datetime';
import type { InboxItem } from '../tasks/api';
import type { Category } from './api';

export const CATEGORY_ICONS: Record<Category, LucideIcon> = {
  reminder: AlarmClock,
  job: CircleCheck,
  job_error: CircleAlert,
  webhook: Webhook,
  system: Server,
  learning: Sparkles,
  learning_digest: NotebookPen,
  loop: Repeat,
};

export function CategoryIcon({ category }: { category: Category }) {
  const Icon = CATEGORY_ICONS[category] ?? Server;
  return <Icon className={`nt-icon nt-icon-${category}`} aria-hidden="true" />;
}

/** The name of a kind of notice; one this web does not know yet reads "Khác", never a key (F12). */
export function categoryLabel(category: string | undefined, t: TFunction): string {
  const other = t('notify.categories.other');
  return category ? t(`notify.categories.${category}`, { defaultValue: other }) : other;
}

/** Text from outside Eve never pops up under Eve's name: a toast says only that one came (G8). */
export function toastTitle(item: InboxItem, t: TFunction): string {
  return item.untrusted ? t('notify.toast.external') : item.title;
}

export type DayGroup = 'today' | 'yesterday' | 'earlier';

/** Hôm nay, Hôm qua or Trước đó in the owner's time zone (T3). */
export function dayGroup(iso: string, now: Date = new Date()): DayGroup {
  const options = currentOptions();
  if (sameDay(iso, now, options)) return 'today';
  const yesterday = new Date(now.getTime() - 24 * 3600 * 1000);
  if (sameDay(iso, yesterday, options)) return 'yesterday';
  return 'earlier';
}

/** Kinds that pop up as a toast while the web is open (T6): reminders, failures, warnings. */
export function wantsToast(item: InboxItem): boolean {
  if (item.read || item.archived) return false; // the bell is off for its kind
  return item.category === 'reminder' || item.category === 'job_error' || item.level !== 'info';
}
