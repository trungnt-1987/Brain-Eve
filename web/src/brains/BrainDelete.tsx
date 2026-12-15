// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Delete box of one Brain (round 8 X1, X2): what stops, then a TOTP code. The Brain goes to the
// trash for 30 days; the default Brain cannot be deleted.
import type { TFunction } from 'i18next';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { TotpPrompt } from '../components/TotpPrompt';
import { type BrainInfo, type BrainTies, brainTies, trashBrain } from './api';
import { brainError } from './errors';

export interface BrainDeleteProps {
  brain: BrainInfo;
  maxBrains: number;
  onDone: (brain: BrainInfo) => void;
  onCancel: () => void;
}

/** One line per thing that stops; empty groups are left out. */
function tieLines(t: TFunction, ties: BrainTies): string[] {
  const lines: string[] = [];
  if (ties.reminders > 0) lines.push(t('brains.del.reminders', { count: ties.reminders }));
  if (ties.webhooks > 0) lines.push(t('brains.del.webhooks', { count: ties.webhooks }));
  if (ties.channels.length > 0) lines.push(t('brains.del.channels', { names: ties.channels.join(', ') }));
  if (ties.mcp_servers > 0) lines.push(t('brains.del.mcp', { count: ties.mcp_servers }));
  if (ties.plugins > 0) lines.push(t('brains.del.plugins', { count: ties.plugins }));
  if (ties.learning) lines.push(t('brains.del.learning'));
  return lines;
}

export function BrainDelete({ brain, maxBrains, onDone, onCancel }: BrainDeleteProps) {
  const { t } = useTranslation();
  const [ties, setTies] = useState<BrainTies | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (brain.is_default) return;
    let live = true;
    brainTies(brain.id)
      .then((found) => live && setTies(found))
      .catch((err: unknown) => live && setError(brainError(t, err, maxBrains)));
    return () => {
      live = false;
    };
  }, [brain.id, brain.is_default, maxBrains, t]);

  if (brain.is_default) {
    return (
      <div className="brains-box" role="note">
        <p>{t('brains.del.isDefault', { name: brain.label })}</p>
        <div className="brains-box-actions">
          <button type="button" className="secondary" onClick={onCancel}>
            {t('brains.close')}
          </button>
        </div>
      </div>
    );
  }

  async function confirm(code: string) {
    setBusy(true);
    setError(null);
    try {
      await trashBrain(brain.id, code);
      onDone(brain);
    } catch (err) {
      setError(brainError(t, err, maxBrains));
    } finally {
      setBusy(false);
    }
  }

  const lines = ties ? tieLines(t, ties) : [];
  return (
    <div className="brains-box">
      <TotpPrompt
        title={t('brains.del.title', { name: brain.label })}
        help={
          ties === null
            ? !error && t('brains.del.loading')
            : lines.length > 0
              ? t('brains.del.stops')
              : t('brains.del.nothing')
        }
        confirmLabel={t('brains.del.confirm')}
        busy={busy}
        ready={ties !== null}
        error={error}
        onConfirm={(code) => void confirm(code)}
        onCancel={onCancel}
      >
        {ties !== null && (
          <div className="brains-ties">
            {lines.length > 0 && (
              <ul>
                {lines.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            )}
            <p>{t('brains.del.keeps', { projects: ties.projects, chats: ties.conversations })}</p>
            {brain.external_folder && <p>{t('brains.del.folder')}</p>}
          </div>
        )}
      </TotpPrompt>
    </div>
  );
}
