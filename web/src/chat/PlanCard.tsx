// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kế hoạch 2/5" (v0.4.0, "+" menu > Kế hoạch việc dài): the checklist the Model keeps on a job of
// three or more steps with the tool eve_plan. Always open; it changes as the Model updates it.
import { Check, Circle, LoaderCircle } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export interface PlanItem {
  text: string;
  status: 'pending' | 'in_progress' | 'completed';
}

export function PlanCard({ items }: { items: PlanItem[] }) {
  const { t } = useTranslation();
  if (items.length === 0) return null;
  const done = items.filter((i) => i.status === 'completed').length;
  return (
    <section className="cx-plan" aria-label={t('chat.plan.title')}>
      <h4>{t('chat.plan.progress', { done, count: items.length })}</h4>
      <ol aria-live="polite">
        {items.map((item, index) => (
          <li key={`${index}-${item.text}`} className={`cx-plan-${item.status}`}>
            {item.status === 'completed' ? (
              <Check aria-label={t('chat.plan.done')} />
            ) : item.status === 'in_progress' ? (
              <LoaderCircle aria-label={t('chat.plan.active')} />
            ) : (
              <Circle aria-label={t('chat.plan.pending')} />
            )}
            <span>{item.text}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
