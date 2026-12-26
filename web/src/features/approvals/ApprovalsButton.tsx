// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "Phê duyệt" button next to the bell (v0.0.3 Đợt 3, 3A; Q3 of the Đợt 3 questions): the
// number of items waiting, a click opens the Phê duyệt page. Since 15/12/2026 it has the size and
// look of the other top bar tools and lights up like the bell while items wait (shell.css). It fills
// the "approvals" slot that Đợt 2 left in the top bar.
import { ShieldCheck } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

import { type HeaderSlotProps, registerHeaderSlot } from '../../shell/HeaderSlot';
import { usePoll } from '../../ui/usePoll';
import { APPROVALS_CHANGED, approvalsCount, COUNT_POLL_MS } from './api';
import './i18n';
import './approvals.css';

/** How many items wait for the owner; read again on a live notice, on a change and now and then. */
function useApprovalsCount(liveVersion: number, screenId: string | null): number {
  const [count, setCount] = useState(0);

  const load = useCallback(
    () =>
      approvalsCount()
        .then((r) => setCount(r.pending))
        .catch(() => undefined),
    [],
  );

  // A new item rings the bell, so the live stream tells us too. An address without a screen ("/")
  // goes on to one at once, which asks.
  usePoll(load, screenId === null ? null : COUNT_POLL_MS, { again: `${liveVersion} ${screenId}` });

  useEffect(() => {
    const changed = () => void load();
    window.addEventListener(APPROVALS_CHANGED, changed);
    return () => window.removeEventListener(APPROVALS_CHANGED, changed);
  }, [load]);

  return count;
}

export function ApprovalsButton({ liveVersion, screenId }: HeaderSlotProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const count = useApprovalsCount(liveVersion, screenId);
  const label = count > 0 ? t('approvals.buttonCount', { count }) : t('approvals.button');
  return (
    <button
      type="button"
      className={`icon-btn tool-btn ap-button${count > 0 ? ' has-pending' : ''}`}
      aria-label={label}
      title={label}
      aria-current={screenId === 'approvals' ? 'page' : undefined}
      onClick={() => navigate('/approvals')}
    >
      <ShieldCheck aria-hidden="true" />
      {count > 0 && (
        <span className="ap-badge" aria-hidden="true">
          {count > 99 ? '99+' : count}
        </span>
      )}
    </button>
  );
}

registerHeaderSlot('approvals', ApprovalsButton);
