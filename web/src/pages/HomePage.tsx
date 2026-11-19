import { useTranslation } from 'react-i18next';

import type { SessionInfo } from '../api';

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
}

export function HomePage({ session, onSignOut }: Props) {
  const { t } = useTranslation();
  return (
    <main className="card">
      <h1>{t('home.welcome', { username: session.username })}</h1>
      <p>{t('home.placeholder')}</p>
      <button type="button" onClick={onSignOut}>
        {t('home.logout')}
      </button>
    </main>
  );
}
