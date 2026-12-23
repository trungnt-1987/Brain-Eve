// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Hệ thống > Cập nhật, PR11b: "Cập nhật ngay" (no TOTP code, Trung 28/11/2026; no confirm box
// either since v0.0.3 A9; "Quay lại bản trước" keeps its TOTP code), the steps of a run while it goes
// (Eve itself stops and starts again in the middle), "Quay lại bản trước" for 7 days, and the
// history of updates. Everything comes from the host's apply step (ADR 0013 section 9); the
// codes it writes are shown with Eve's own words only.
import {
  CircleAlert,
  CircleCheck,
  CircleDashed,
  CircleX,
  CloudDownload,
  History,
  LoaderCircle,
  CircleMinus,
  RotateCcw,
} from 'lucide-react';
import { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { TotpPrompt } from '../../components/TotpPrompt';
import { formatDateTime } from '../../ui/datetime';
import { useKept, useKeptNote } from '../../ui/useKept';
import {
  applyUpdate,
  type ApplyInfo,
  type HistoryEntry,
  type Release,
  rollbackUpdate,
  type RunInfo,
  type StepState,
  type VersionRef,
} from './api';

function v(ref: VersionRef): string {
  return ref.version ? `v${ref.version}` : ref.commit ? ref.commit.slice(0, 7) : '?';
}

/** The words for an error code the server or the updater gave; unknown codes read as internal. */
function useReason() {
  const { t } = useTranslation();
  return (code: string | null | undefined, kind: 'blocked' | 'error') =>
    code
      ? t(`update.apply.${kind}.${code}`, {
          defaultValue: t(`update.apply.${kind}.internal`),
        })
      : '';
}

function submitError(t: (k: string) => string, err: unknown, reason: (c: string, k: 'blocked' | 'error') => string): string {
  if (err instanceof ApiError) {
    if (err.code === 'update_blocked') return reason(String(err.details.reason ?? 'internal'), 'blocked');
    if (err.code === 'wrong_code' || err.code === 'totp_required') return t('totp.wrong');
    if (err.code === 'wrong_secret') return t('totp.wrongSecret');
    if (err.code === 'account_locked' || err.code === 'rate_limited') return t('totp.locked');
    if (err.code === 'updater_not_installed') return reason('no_folder', 'blocked');
    if (err.code === 'updater_busy') return t('update.check.full');
  }
  return t('update.apply.sendFailed');
}

// ---------------------------------------------------------------------------- Cập nhật ngay
/**
 * "Cập nhật ngay": one press starts it, with no confirm box (A9, owner 04/12/2026). What to know
 * first stays on the card above the button (K1). The owner's session, CSRF and the audit entry
 * stay, and the host checks the signed tag again before it does anything. Always beside
 * "Kiểm tra lại" (owner 10/12/2026): off, with the reason as its tooltip, when nothing is newer.
 */
export function UpdateNow({
  latest,
  apply,
  following,
  onAsked,
  onError,
  describedBy,
}: {
  latest: Release | null;
  apply: ApplyInfo;
  following: boolean;
  onAsked: (id: string) => void;
  onError: (text: string) => void;
  /** The id of the line that says why the button is off. */
  describedBy: string;
}) {
  const { t } = useTranslation();
  const reason = useReason();
  const [busy, setBusy] = useState(false);
  const blocked = following ? 'running' : latest ? apply.update_blocked : 'no_update';
  const upToDate = blocked === 'no_update';

  async function start() {
    if (!latest) return;
    setBusy(true);
    try {
      const asked = await applyUpdate(latest.tag, latest.commit);
      onAsked(asked.id);
    } catch (err) {
      onError(submitError(t, err, reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <button
      type="button"
      disabled={busy || blocked !== null}
      aria-busy={busy}
      aria-describedby={blocked && !upToDate ? describedBy : undefined}
      title={upToDate ? reason(blocked, 'blocked') : undefined}
      onClick={() => void start()}
    >
      <CloudDownload aria-hidden="true" />
      {t('update.news.updateNow')}
    </button>
  );
}

/** Why "Cập nhật ngay" is off, in words; nothing when it can be pressed. */
export function UpdateBlocked({ apply, following, id }: { apply: ApplyInfo; following: boolean; id: string }) {
  const { t } = useTranslation();
  const reason = useReason();
  const blocked = following ? null : apply.update_blocked;
  if (!blocked || blocked === 'no_update') return null;
  return (
    <p className="muted upd-blocked" id={id}>
      {reason(blocked, 'blocked')}
      {blocked === 'cooldown' && apply.cooldown_until && ` ${t('update.apply.until', { time: formatDateTime(apply.cooldown_until) })}`}
    </p>
  );
}

// ---------------------------------------------------------------------------- progress
const STEP_ICON: Record<StepState, typeof CircleCheck> = {
  pending: CircleDashed,
  running: LoaderCircle,
  done: CircleCheck,
  failed: CircleX,
  skipped: CircleMinus,
};

/** The run in progress or just finished. ``offline``: Eve does not answer (it restarts). */
export function RunProgress({
  run,
  pending,
  offline,
  runningVersion,
}: {
  run: RunInfo | null;
  pending: boolean;
  offline: boolean;
  runningVersion: string;
}) {
  // Shown inside "Kiểm tra bản mới", right under the button (A9).
  const { t } = useTranslation();
  const id = useId();
  const reason = useReason();
  const going = run?.state === 'running';
  const title = run ? t(`update.run.title.${run.action}`, { to: v(run.target) }) : t('update.run.waitingTitle');
  const done = run?.state === 'done' ? run : null;
  const fresh = done?.result === 'success' && done.target.version !== null && done.target.version !== runningVersion;
  return (
    <section className={`upd-run${done && done.result !== 'success' ? ' bad' : ''}`} aria-labelledby={`${id}-t`}>
      <h4 id={`${id}-t`}>
        {going || !run ? (
          <LoaderCircle aria-hidden="true" className="upd-spin" />
        ) : done?.result === 'success' ? (
          <CircleCheck aria-hidden="true" />
        ) : (
          <CircleAlert aria-hidden="true" />
        )}
        {title}
      </h4>
      <p role="status" aria-live="polite">
        {offline
          ? t('update.run.offline')
          : !run
            ? pending
              ? t('update.run.pending')
              : t('update.run.starting')
            : going
              ? t('update.run.going')
              : t(`update.run.result.${done?.result ?? 'failed'}`)}
      </p>
      {done?.error && done.result !== 'success' && <p className="upd-warn">{reason(done.error, 'error')}</p>}
      {(done?.result === 'revert_failed' || done?.result === 'interrupted') && (
        <p className="upd-warn" role="alert">
          {t('update.run.runbook')}
        </p>
      )}
      {run && (
        <ol className="upd-steps">
          {run.steps.map((step) => {
            const Icon = STEP_ICON[step.state];
            return (
              <li key={step.key} className={`upd-step ${step.state}`}>
                <Icon aria-hidden="true" className={step.state === 'running' ? 'upd-spin' : undefined} />
                <span>{t(`update.run.step.${step.key}`)}</span>
                <span className="visually-hidden">{t(`update.run.state.${step.state}`)}</span>
              </li>
            );
          })}
        </ol>
      )}
      {fresh && (
        <div className="upd-actions">
          <button type="button" onClick={() => window.location.reload()}>
            {t('update.run.reload')}
          </button>
          <p className="muted">{t('update.run.reloadHint')}</p>
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------------------- Quay lại bản trước
export function RollbackPanel({ apply, following, onAsked }: { apply: ApplyInfo; following: boolean; onAsked: (id: string) => void }) {
  const { t } = useTranslation();
  const id = useId();
  const reason = useReason();
  const [open, setOpen] = useKept('update.rollback', false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('update.rollback.error', null);
  const offer = apply.rollback;
  if (!offer) return null;
  const blocked = following ? 'running' : apply.rollback_blocked;

  async function confirm(code: string) {
    if (!offer) return;
    setBusy(true);
    setError(null);
    try {
      const asked = await rollbackUpdate(offer.update_id, code);
      setOpen(false);
      onAsked(asked.id);
    } catch (err) {
      setError(submitError(t, err, reason));
    } finally {
      setBusy(false);
    }
  }

  const dataLine = offer.restores_data
    ? t('update.rollback.restores', {
        time: offer.backup_at ? formatDateTime(offer.backup_at) : '?',
      })
    : t('update.rollback.keeps');
  return (
    <section className="panel upd-rollback" aria-labelledby={`${id}-t`}>
      <h3 id={`${id}-t`}>
        <RotateCcw aria-hidden="true" />
        {t('update.rollback.title')}
      </h3>
      <p>
        {t('update.rollback.lead', {
          to: v(offer.target),
          until: formatDateTime(offer.until),
        })}
      </p>
      <p className={offer.restores_data ? 'upd-warn' : 'muted'}>{dataLine}</p>
      {open ? (
        <TotpPrompt
          title={t('update.rollback.confirmTitle', { to: v(offer.target) })}
          help={dataLine}
          confirmLabel={t('update.rollback.confirm')}
          busy={busy}
          error={error}
          onConfirm={(code) => void confirm(code)}
          onCancel={() => {
            setOpen(false);
            setError(null);
          }}
        />
      ) : (
        <div className="upd-actions">
          <button
            type="button"
            className="secondary"
            disabled={blocked !== null}
            aria-describedby={blocked ? `${id}-why` : undefined}
            onClick={() => setOpen(true)}
          >
            <RotateCcw aria-hidden="true" />
            {t('update.rollback.confirm')}
          </button>
          {blocked && (
            <p className="muted" id={`${id}-why`}>
              {reason(blocked, 'blocked')}
            </p>
          )}
        </div>
      )}
    </section>
  );
}

// ---------------------------------------------------------------------------- history
/** Every run on this server, failed ones too, folded at the foot of the page (K3). */
export function UpdateHistory({ history }: { history: HistoryEntry[] }) {
  const { t } = useTranslation();
  const reason = useReason();
  return (
    <details className="panel upd-history upd-about">
      <summary>
        <History aria-hidden="true" />
        <span>
          {t('update.history.title')} ({history.length})
        </span>
      </summary>
      {history.length === 0 ? (
        <p className="muted">{t('update.history.none')}</p>
      ) : (
        <ul className="upd-hist">
          {history.map((entry) => (
            <li key={entry.id} className={`upd-hist-row ${entry.result}`}>
              <span className="sbadge upd-badge">{t(`update.history.result.${entry.result}`)}</span>
              <span className="upd-hist-what">
                <b>
                  {t(`update.history.action.${entry.action}`)} {v(entry.origin)} → {v(entry.target)}
                </b>
                <span className="muted">
                  {entry.finished_at ? formatDateTime(entry.finished_at) : ''}
                  {entry.by && ` · ${entry.by}`}
                  {entry.count > 1 && ` · ${t('update.history.count', { count: entry.count })}`}
                  {entry.data_restored && ` · ${t('update.history.dataRestored')}`}
                </span>
                {entry.error && entry.result !== 'success' && <span className="upd-sum">{reason(entry.error, 'error')}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}
