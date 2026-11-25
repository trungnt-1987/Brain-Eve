// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Settings. This first step holds the per-browser display choices; security, lock, channels
// and backup settings move here in later steps of the redesign.
import { useTranslation } from 'react-i18next';

import { LanguageSwitch } from '../components/LanguageSwitch';
import { THEMES, useTheme } from '../ui/theme';

export function SettingsPage() {
  const { t } = useTranslation();
  const [theme, changeTheme] = useTheme();
  return (
    <div className="page">
      <section className="panel" aria-labelledby="set-display">
        <h2 className="page-title" id="set-display">
          {t('settings.display')}
        </h2>
        <fieldset className="choice">
          <legend>{t('shell.theme')}</legend>
          {THEMES.map((key) => (
            <label key={key}>
              <input type="radio" name="theme" value={key} checked={theme === key} onChange={() => changeTheme(key)} />
              {t(`shell.themes.${key}`)}
            </label>
          ))}
        </fieldset>
        <div className="choice">
          <span className="legend">{t('common.language')}</span>
          <LanguageSwitch />
        </div>
        <p className="muted">{t('settings.browserOnly')}</p>
      </section>
    </div>
  );
}
