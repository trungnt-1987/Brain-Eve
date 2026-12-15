// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The one-time recovery codes, shown once after two-factor sign-in is turned on or the codes
// are renewed (v0.0.3 Đợt 5, 5B). The server keeps only their hashes, so this is the only
// chance to copy them.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import './recovery.css';

interface Props {
  codes: string[];
  onDone: () => void;
}

export function RecoveryCodes({ codes, onDone }: Props) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(codes.join('\n'));
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="recovery-box" role="group" aria-label={t('recovery.title')}>
      <p className="recovery-lead">
        <strong>{t('recovery.title')}</strong>
      </p>
      <p className="muted">{t('recovery.lead')}</p>
      <ol className="recovery-codes">
        {codes.map((code) => (
          <li key={code}>
            <code>{code}</code>
          </li>
        ))}
      </ol>
      <div className="acct-actions">
        <button type="button" className="secondary" onClick={() => void copy()}>
          {copied ? t('recovery.copied') : t('recovery.copy')}
        </button>
        <button type="button" onClick={onDone}>
          {t('recovery.done')}
        </button>
      </div>
    </div>
  );
}
