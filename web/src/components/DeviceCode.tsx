// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A short sign-in code the owner types by hand on another site (GitHub, Google, ...): large, bold,
// spaced, easy to read aloud, with a Copy button. One look for every place that shows one.
import { Check, Copy } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import './device-code.css';

export function DeviceCode({ code }: { code: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
    } catch {
      // No clipboard (http on a LAN address): the code is on screen to select and type.
      setCopied(false);
    }
  }

  return (
    <div className="device-code">
      <code className="device-code-text" aria-label={t('deviceCode.label')}>
        {code}
      </code>
      <button type="button" className="secondary device-code-copy" onClick={() => void copy()}>
        {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        {copied ? t('deviceCode.copied') : t('deviceCode.copy')}
      </button>
    </div>
  );
}
