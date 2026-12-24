// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What one version brings, by kind: on the update page and in the window of Eve for Windows.
import { CircleDot, ShieldCheck, Sparkles, TriangleAlert, Wrench } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import type { Release } from './api';
import './i18n';
import './update.css';

const SHOWN_KINDS = ['features', 'fixes', 'security', 'notes', 'other'] as const;
const KIND_ICON = { features: Sparkles, fixes: Wrench, security: ShieldCheck, notes: TriangleAlert, other: CircleDot };

export function ordered(release: Release) {
  const rank = (kind: string) => SHOWN_KINDS.indexOf(kind as (typeof SHOWN_KINDS)[number]);
  return release.sections.filter((s) => s.items.length > 0).sort((a, b) => rank(a.kind) - rank(b.kind));
}

export function Changes({ release }: { release: Release }) {
  const { t } = useTranslation();
  const sections = ordered(release);
  if (sections.length === 0) return <p className="muted">{t('update.news.empty')}</p>;
  return (
    <div className="upd-changes">
      {sections.map((section, index) => {
        const Icon = KIND_ICON[section.kind];
        return (
          <section key={`${section.title}-${index}`} className={`upd-group upd-${section.kind}`}>
            <h5 className="upd-group-title">
              <Icon aria-hidden="true" />
              <span className="upd-kind">{t(`update.kind.${section.kind}`)}</span>
              {section.kind === 'other' && <span className="muted"> · {section.title}</span>}
              <span className="sbadge plain">{section.items.length}</span>
            </h5>
            <ul className="upd-items">
              {section.items.map((item, i) => (
                <li key={i}>
                  <b>{item.title}</b>
                  {item.summary && <span className="upd-sum">{item.summary}</span>}
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}
