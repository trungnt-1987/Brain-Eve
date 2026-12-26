// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// An address the owner pastes at Meta, with a copy button.
import { Check, Copy } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { useCopy } from '../../ui/copy';

export function CopyLine({ label, value }: { label: string; value: string }) {
  const { t } = useTranslation();
  const [copied, copy] = useCopy();

  const action = t(copied ? 'meta.copied' : 'meta.copy', { what: label });
  return (
    <div>
      <span>{label}</span>
      <p className="conn-where">
        <code>{value}</code>
        <button type="button" className="btn-icon" onClick={() => copy(value)} aria-label={action} title={action}>
          {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        </button>
      </p>
    </div>
  );
}
