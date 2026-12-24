// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The four number cards at the top of the Overview (v0.1.9, Bento style): what needs handling,
// today's reminders, channels switched on and the main Model. Each one is a link to where the
// number comes from; a source that has not loaded or failed shows a dash and its own words.
import { Bot, Clock, Cpu, Flag, type LucideIcon } from 'lucide-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { formatTime } from '../ui/datetime';
import { PhoneTile } from '../ui/phoneKit';
import { usePhone } from '../ui/usePhone';
import { channelHealth, type OverviewData, type Source, todayEntries, todoItems } from './data';

interface Kpi {
  id: string;
  icon: LucideIcon;
  label: string;
  value: ReactNode;
  sub: ReactNode;
  to: string;
  /** Something needs the owner: the sub line turns red. */
  alert?: boolean;
  /** A long word (a Model name) takes the smaller size. */
  text?: boolean;
}

export function KpiRow({
  data,
  now,
  loaded,
  failed,
}: {
  data: OverviewData;
  now: Date;
  loaded: ReadonlySet<Source>;
  failed: ReadonlySet<Source>;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const dash = '–';
  const down = (...sources: Source[]) => sources.some((s) => failed.has(s)) && !sources.some((s) => loaded.has(s));
  const ready = (...sources: Source[]) => sources.some((s) => loaded.has(s));

  // Việc cần xử lý: the same list as the card below, so the number always matches it.
  const items = todoItems(data, now);
  const todoReady = ready('channels', 'unread', 'proposals', 'board', 'jobs');
  const first = items[0];
  const todo: Kpi = {
    id: 'todo',
    icon: Flag,
    label: t('overview.card.todo'),
    value: todoReady ? items.length : dash,
    sub: !todoReady
      ? t(down('channels', 'unread', 'proposals', 'board', 'jobs') ? 'overview.kpi.failed' : 'common.loading')
      : !first
        ? t('overview.kpi.todoNone')
        : first.kind === 'channel'
          ? t('overview.todo.channel', { name: first.label })
          : t(`overview.todo.${first.kind}`, { count: first.count }),
    to: first?.to ?? '/tasks',
    alert: first?.kind === 'channel' || first?.kind === 'jobError' || first?.kind === 'overdue',
  };

  // Nhắc hẹn hôm nay: runs of today; the sub line names the next one still to come.
  const entries = data.jobs ? todayEntries(data.jobs, now) : [];
  const upcoming = entries.find((e) => !e.past);
  const reminders: Kpi = {
    id: 'reminders',
    icon: Clock,
    label: t('overview.card.reminders'),
    value: data.jobs ? entries.length : dash,
    sub: !data.jobs
      ? t(failed.has('jobs') ? 'overview.kpi.failed' : 'common.loading')
      : entries.length === 0
        ? t('overview.kpi.remindersNone')
        : upcoming
          ? t('overview.kpi.remindersNext', { time: formatTime(upcoming.at) })
          : t('overview.kpi.remindersDone'),
    to: '/tasks?tab=eve',
  };

  // Kênh đang bật: switched on out of those this install offers.
  const offered = (data.channels ?? []).filter((c) => c.available);
  const on = offered.filter((c) => c.enabled);
  const attention = offered.filter((c) => channelHealth(c).state === 'attention').length;
  const channels: Kpi = {
    id: 'channels',
    icon: Bot,
    label: t('overview.kpi.channels'),
    value: data.channels ? `${on.length}/${offered.length}` : dash,
    sub: !data.channels
      ? t(failed.has('channels') ? 'overview.kpi.failed' : 'common.loading')
      : attention > 0
        ? t('overview.bots.attention', { count: attention })
        : on.length === 0
          ? t('overview.bots.noneOn')
          : on.map((c) => c.label).join(', '),
    to: '/channels',
    alert: attention > 0,
  };

  // Model chính: the first card of the order of use, then the ones that stand in for it.
  const list = data.providers;
  const main = list?.providers.find((p) => p.id === list.default);
  const backups = (list?.order ?? [])
    .filter((id) => id !== list?.default)
    .map((id) => list?.providers.find((p) => p.id === id)?.label)
    .filter((label): label is string => Boolean(label));
  const model: Kpi = {
    id: 'model',
    icon: Cpu,
    label: t('overview.kpi.model'),
    value: main ? main.label : dash,
    text: true,
    sub: !list
      ? t(failed.has('providers') ? 'overview.kpi.failed' : 'common.loading')
      : !main
        ? t('overview.kpi.modelNone')
        : backups.length > 0
          ? t('overview.kpi.modelBackup', { names: backups.join(', ') })
          : main.default_model,
    to: '/settings/models',
    alert: Boolean(main && !main.configured),
  };

  // Phone (v0.1.29): one line each, two in a row; the sub lines are in the lists right below.
  if (phone) {
    const shownModel = main?.default_model || model.value;
    return (
      <div className="ph-tiles" role="group" aria-label={t('overview.kpi.label')}>
        {[todo, { ...reminders, label: t('overview.kpi.remindersShort') }, channels, { ...model, label: t('overview.kpi.modelShort'), value: shownModel }].map((k) => (
          <PhoneTile key={k.id} icon={k.icon} tone={k.alert ? 'err' : undefined} label={k.label} value={k.value} to={k.to} />
        ))}
      </div>
    );
  }

  return (
    <ul className="ov-kpis" aria-label={t('overview.kpi.label')}>
      {[todo, reminders, channels, model].map((k) => (
        <li key={k.id}>
          <Link to={k.to} className={`ov-kpi${k.alert ? ' alert' : ''}`} data-kpi={k.id}>
            <span className="ov-kpi-label">
              <k.icon aria-hidden="true" />
              {k.label}
            </span>
            <span className={`ov-kpi-value${k.text ? ' text' : ''}`}>{k.value}</span>
            <span className="ov-kpi-sub">{k.sub}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
