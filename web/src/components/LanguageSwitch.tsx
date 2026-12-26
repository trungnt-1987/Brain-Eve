// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { useTranslation } from 'react-i18next';

import { LANGUAGES, type Language, rememberLanguage, switchLanguage } from '../i18n';
import { changeDisplay } from '../ui/display';

const LABELS: Record<Language, string> = { vi: 'Tiếng Việt', en: 'English' };

/** Language picker. With ``account`` (signed in) the choice is also saved for every device
 * (M9.2); on the sign-in screen it only lives in this browser. */
export function LanguageSwitch({ account = false }: { account?: boolean }) {
  const { t, i18n } = useTranslation();
  return (
    <label className="lang">
      <span className="visually-hidden">{t('common.language')}</span>
      <select
        aria-label={t('common.language')}
        value={i18n.language}
        onChange={(event) => {
          const lang = event.target.value as Language;
          if (account) {
            // Shown at once; put back if the server refuses.
            changeDisplay({ language: lang }).catch(() => undefined);
            return;
          }
          rememberLanguage(lang);
          void switchLanguage(lang);
        }}
      >
        {LANGUAGES.map((lang) => (
          <option key={lang} value={lang}>
            {LABELS[lang]}
          </option>
        ))}
      </select>
    </label>
  );
}
