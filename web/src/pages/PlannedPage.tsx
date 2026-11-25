// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Placeholder for a screen whose web view is not built yet (its server side may already work).
import { useTranslation } from 'react-i18next';

import type { ScreenId } from '../shell/nav';

export function PlannedPage({ screen }: { screen: ScreenId }) {
  const { t } = useTranslation();
  return (
    <div className="page">
      <section className="panel">
        <h2 className="page-title">{t(`nav.${screen}`)}</h2>
        <p className="muted">{t(`planned.${screen}`, { defaultValue: t('planned.generic') })}</p>
      </section>
    </div>
  );
}
