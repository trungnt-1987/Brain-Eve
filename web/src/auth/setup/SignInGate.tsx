// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Sign-in, or the first setup while Eve has no owner account (v0.0.3 Đợt 1, D2). If the setup
// status cannot be read, the normal sign-in page is shown: it is never worse than before.
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { SessionInfo } from '../../api';
import { LoginPage } from '../../pages/LoginPage';
import { getSetupStatus, type SetupStatus } from './setupApi';
import { SetupNoCode, SetupPage } from './SetupPage';

interface Props {
  onSignedIn: (session: SessionInfo) => void;
  notice?: string | null;
}

export function SignInGate({ onSignedIn, notice }: Props) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<SetupStatus | 'unknown' | null>(null);

  const load = useCallback(() => {
    getSetupStatus().then(setStatus, () => setStatus('unknown'));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (status === null) {
    return (
      <p className="auth-loading" role="status">
        {t('common.loading')}
      </p>
    );
  }
  if (status !== 'unknown' && !status.has_owner) {
    return status.code_pending ? (
      <SetupPage onDone={load} clouds={status.clouds} />
    ) : (
      <SetupNoCode onReload={load} />
    );
  }
  return <LoginPage notice={notice} onSignedIn={onSignedIn} />;
}
