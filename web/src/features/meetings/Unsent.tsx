// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Sound that only this browser has, because the meeting was ended or deleted elsewhere before it was sent
// (v0.1.30). It can be saved as a file; nothing removes it before the person says so.
import type { TFunction } from 'i18next';
import { Download, Trash2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { confirm } from '../../ui/confirm';
import { clock } from './common';
import { type Unsent, unsentOf } from './live';
import { forgetAll } from './pieces';

/** What this browser still holds of a meeting that is over, and the way to remove it. */
export function useUnsent(meeting: string, over: boolean): [Unsent | null, () => void] {
  const [unsent, setUnsent] = useState<Unsent | null>(null);
  useEffect(() => {
    if (!over) return;
    let active = true;
    void unsentOf(meeting).then((found) => {
      if (active) setUnsent(found);
    });
    return () => {
      active = false;
      setUnsent(null);
    };
  }, [meeting, over]);
  const drop = () => {
    setUnsent(null);
    void forgetAll(meeting);
  };
  return [unsent, drop];
}

/** Never "00:00:00": what is left can be shorter than a second. */
const lengthOf = (ms: number) => clock(Math.max(1000, ms));

function save(file: File): void {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(file);
  link.download = file.name;
  link.click();
  // The browser reads it after the press.
  window.setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}

export function UnsentCard({ unsent, onDrop }: { unsent: Unsent; onDrop: () => void }) {
  const { t } = useTranslation();
  const { files, ms } = unsent;
  async function remove() {
    if (await askToDrop(t, ms)) onDrop();
  }
  return (
    <div className="note-warn mt-offer">
      <span role="status">{t('meetings.rec.unsent', { time: lengthOf(ms) })}</span>
      {files.map((file, k) => (
        <button key={file.name} type="button" className="secondary" onClick={() => save(file)}>
          <Download aria-hidden="true" />
          {files.length > 1 ? t('meetings.rec.unsentGetOne', { number: k + 1, total: files.length }) : t('meetings.rec.unsentGet')}
        </button>
      ))}
      <button type="button" className="secondary" onClick={() => void remove()}>
        <Trash2 aria-hidden="true" />
        {t('meetings.rec.unsentDrop')}
      </button>
    </div>
  );
}

export const askToDrop = (t: TFunction, ms: number) =>
  confirm({
    title: t('meetings.rec.unsentAsk'),
    body: t('meetings.rec.unsentAskText', { time: lengthOf(ms) }),
    confirmLabel: t('meetings.rec.unsentDrop'),
    tone: 'danger',
  });
