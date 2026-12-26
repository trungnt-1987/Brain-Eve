// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Nhiệm vụ" (round 10, B3): what used to be Công việc and Nhắc hẹn, as two tabs: "Của tôi"
// (the owner's cards) and "Eve làm" (reminders, recurring jobs, the system's background work).
// The same page is the Nhiệm vụ tab of a project (B4); there the project's own "tab" key is
// taken, so the page keeps its tab under ``tabKey``.
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import { PhoneSeg } from '../../ui/phoneKit';
import { EveTab } from './EveTab';
import { MyTasks } from './MyTasks';
import { usePhone } from './phone';
import { UndoToasts, useUndo } from './UndoToasts';
import './i18n';

export type TaskTab = 'mine' | 'eve';
const TABS: readonly TaskTab[] = ['mine', 'eve'];

interface Props {
  projectId?: string;
  /** The search parameter that holds the tab: "tab" on its own page. */
  tabKey?: string;
  /** Inside a project's side panel: no Bảng view, the drawer lies over the page. */
  compact?: boolean;
}

export function TasksPage({ projectId, tabKey = 'tab', compact = false }: Props) {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const tab: TaskTab = params.get(tabKey) === 'eve' ? 'eve' : 'mine';
  const undo = useUndo();
  // On a phone, the page of all tasks shows its lists first (04/12); in a project they are chips.
  const phone = usePhone();

  function show(next: TaskTab, card?: string) {
    const p = new URLSearchParams(params);
    if (next === 'mine') p.delete(tabKey);
    else p.set(tabKey, next);
    p.delete('list');
    p.delete('filter');
    if (card) p.set('card', card);
    else p.delete('card');
    setParams(p);
  }

  if (phone) {
    const tabs = (
      <PhoneSeg<TaskTab>
        label={t('tasks.page.tabsLabel')}
        options={TABS.map((name) => ({ id: name, label: t(`tasks.page.tabs.${name}`) }))}
        value={tab}
        onChange={(next) => show(next)}
      />
    );
    return (
      <div className="page tk-phone">
        {tab === 'mine' ? (
          <MyTasks projectId={projectId} undo={undo} compact={compact} phone tabs={tabs} onShowEve={() => show('eve')} />
        ) : (
          <EveTab projectId={projectId} undo={undo} compact={compact} phone tabs={tabs} onOpenCard={(card) => show('mine', card)} />
        )}
        <UndoToasts undo={undo} />
      </div>
    );
  }

  const id = (name: TaskTab) => `tk-tab-${projectId ? 'p-' : ''}${name}`;

  return (
    <div className={compact ? 'tk-page tk-compact' : 'tk-page'}>
      <div className="tabs" role="tablist" aria-label={t('tasks.page.tabsLabel')}>
        {TABS.map((name) => (
          <button
            key={name}
            type="button"
            role="tab"
            id={id(name)}
            aria-selected={tab === name}
            aria-controls="tk-tabpanel"
            className={tab === name ? 'on' : undefined}
            onClick={() => show(name)}
          >
            {t(`tasks.page.tabs.${name}`)}
          </button>
        ))}
      </div>
      <div id="tk-tabpanel" role="tabpanel" aria-labelledby={id(tab)}>
        {tab === 'mine' ? (
          <MyTasks projectId={projectId} undo={undo} compact={compact} onShowEve={() => show('eve')} />
        ) : (
          <EveTab projectId={projectId} undo={undo} onOpenCard={(card) => show('mine', card)} />
        )}
      </div>
      <UndoToasts undo={undo} />
    </div>
  );
}
