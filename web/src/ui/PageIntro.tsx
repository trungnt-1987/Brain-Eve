// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One short line at the top of a screen, the rest folded under "Tìm hiểu thêm" (D1/F9, M12a):
// read once, the long text stops pushing the content down, and is still there when needed.
import { useTranslation } from 'react-i18next';

export function PageIntro({ text, more }: { text: string; more?: string }) {
  const { t } = useTranslation();
  return (
    <div className="page-intro">
      <p className="muted">{text}</p>
      {more && (
        <details>
          <summary>{t('common.learnMore')}</summary>
          <p className="muted">{more}</p>
        </details>
      )}
    </div>
  );
}
