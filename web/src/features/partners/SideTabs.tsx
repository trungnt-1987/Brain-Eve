// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The tabs of the Cộng sự page's right column (v0.1.4): Lịch sử, Công việc, Cài đặt. The first
// tab is the one that shows whenever an assistant, Eve Core or a workflow is picked.
import { History, ListChecks, Settings } from 'lucide-react';
import { type ReactNode, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';

export type SideTabId = 'history' | 'work' | 'settings';

const ICONS = { history: History, work: ListChecks, settings: Settings } as const;

interface Props {
  tabs: readonly SideTabId[];
  /** Number to show on a tab (jobs that wait for the owner), or 0 for none. */
  badges?: Partial<Record<SideTabId, number>>;
  children: (tab: SideTabId) => ReactNode;
}

export function SideTabs({ tabs, badges, children }: Props) {
  const { t } = useTranslation();
  const base = useId();
  const [tab, setTab] = useState<SideTabId>(tabs[0] ?? 'history');
  return (
    <>
      <div className="pt-sidetabs" role="tablist" aria-label={t('partners.side.label')}>
        {tabs.map((id) => {
          const Icon = ICONS[id];
          const badge = badges?.[id] ?? 0;
          return (
            <button
              key={id}
              type="button"
              role="tab"
              id={`${base}-${id}`}
              aria-selected={tab === id}
              aria-controls={`${base}-panel`}
              title={t(`partners.side.${id}`)}
              className="pt-sidetab"
              onClick={() => setTab(id)}
            >
              <Icon aria-hidden="true" />
              <span>{t(`partners.side.${id}`)}</span>
              {badge > 0 && (
                <i className="pt-sidetab-dot" aria-label={t('partners.side.needsYou', { count: badge })}>
                  {badge}
                </i>
              )}
            </button>
          );
        })}
      </div>
      <div role="tabpanel" id={`${base}-panel`} aria-labelledby={`${base}-${tab}`} className="pt-sidepanel">
        {children(tab)}
      </div>
    </>
  );
}
