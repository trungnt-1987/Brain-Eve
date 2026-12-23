// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Share a team as one file and take one in (v0.1.0, F9). The owner reads what the file holds
// (each assistant's instructions, the pinned decisions) before anything is written.
import { Download, Upload } from 'lucide-react';
import { type RefObject, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { Sheet } from '../../ui/Sheet';
import { usePhone } from '../../ui/usePhone';
import { useDialogKeys } from '../learning/dialog';
import { importTeamShare, previewTeamShare, type Team, teamExportUrl, type TeamSharePlan } from './api';

/** "Xuất team": a plain download link, so the browser saves the file. */
export function ExportTeam({ teamId, withDecisions }: { teamId: string; withDecisions: boolean }) {
  const { t } = useTranslation();
  return (
    <a
      className="secondary sk-btn"
      href={teamExportUrl(teamId, withDecisions)}
      download
      title={t('teams.share.exportTitle')}
    >
      <Download aria-hidden="true" /> {t('teams.share.export')}
    </a>
  );
}

/** "Nhập team": pick a file, read its preview, then confirm. ``onImported`` gets the new team. */
export function ImportTeam({
  onImported,
  onError,
  inputId,
}: {
  onImported: (team: Team) => void;
  onError: (text: string) => void;
  /** Set on a phone: no button here, a row of "⋯" presses the file field. */
  inputId?: string;
}) {
  const { t } = useTranslation();
  const input = useRef<HTMLInputElement>(null);
  const [plan, setPlan] = useState<{ file: File; plan: TeamSharePlan } | null>(null);

  async function pick(file: File) {
    try {
      setPlan({ file, plan: await previewTeamShare(file) });
    } catch (error) {
      onError(t('teams.share.failed', { message: error instanceof Error ? error.message : String(error) }));
    }
  }

  return (
    <>
      {inputId === undefined && (
        <button type="button" className="secondary sk-btn" onClick={() => input.current?.click()}>
          <Upload aria-hidden="true" /> {t('teams.share.import')}
        </button>
      )}
      <input
        ref={input}
        id={inputId}
        type="file"
        hidden
        accept=".zip,application/zip"
        data-testid="team-share-input"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = '';
          if (file) void pick(file);
        }}
      />
      {plan && (
        <ShareDialog
          plan={plan.plan}
          onClose={() => setPlan(null)}
          onConfirm={async (decisions) => {
            try {
              const done = await importTeamShare(plan.file, decisions);
              setPlan(null);
              onImported(done.team);
            } catch (error) {
              setPlan(null);
              onError(
                t('teams.share.failed', {
                  message: error instanceof ApiError || error instanceof Error ? error.message : String(error),
                }),
              );
            }
          }}
        />
      )}
    </>
  );
}

interface ShareProps {
  plan: TeamSharePlan;
  onClose: () => void;
  onConfirm: (decisions: boolean) => Promise<void>;
}

function ShareDialog(props: ShareProps) {
  const { t } = useTranslation();
  const phone = usePhone();
  const first = useRef<HTMLButtonElement>(null);
  if (!phone) return <ShareBox {...props} first={first} />;
  return (
    <Sheet title={t('teams.share.title')} tall className="fold tm-form" onClose={props.onClose}>
      <div className="sheet-text ph-one tm-one">
        <ShareBody {...props} first={first} />
      </div>
    </Sheet>
  );
}

function ShareBox(props: ShareProps & { first: RefObject<HTMLButtonElement | null> }) {
  const { t } = useTranslation();
  const titleId = useId();
  const dialog = useRef<HTMLDivElement>(null);
  const { first, onClose } = props;
  useDialogKeys(dialog, first, onClose);
  return createPortal(
    <div className="key-scrim pw-scrim" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="key-dialog tm-share" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={dialog} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={titleId}>{t('teams.share.title')}</h2>
        </div>
        <div className="key-dialog-body">
          <ShareBody {...props} />
        </div>
      </div>
    </div>,
    document.body,
  );
}

function ShareBody({ plan, first, onClose, onConfirm }: ShareProps & { first: RefObject<HTMLButtonElement | null> }) {
  const { t } = useTranslation();
  const [pins, setPins] = useState(false);
  const [busy, setBusy] = useState(false);
  const found = plan.team.decisions;
  return (
    <>
      <p className="muted">{t('teams.share.lead')}</p>
      <h3>{plan.team.name}</h3>
      {plan.team.purpose && (
        <p>
          <b>{t('teams.share.purpose')}: </b>
          {plan.team.purpose}
        </p>
      )}
      <h4>{t('teams.share.members')}</h4>
      <ul className="tm-share-list">
        {plan.agents.map((a) => (
          <li key={a.slug}>
            <b>{a.name}</b>
            {a.slug === plan.team.leader ? ` (${t('teams.share.leader')})` : ''}
            {a.role ? <span className="muted"> · {a.role}</span> : null}
            <small className={a.missing ? 'error' : 'muted'}>
              {a.missing ? t('teams.share.missing') : a.exists ? t('teams.share.existsKept') : t('teams.share.isNew')}
            </small>
            {!a.missing && !a.exists && a.text ? <pre className="tm-share-text">{a.text}</pre> : null}
          </li>
        ))}
      </ul>
      {plan.skills.length > 0 && (
        <>
          <h4>{t('teams.share.skills')}</h4>
          <ul className="tm-share-list">
            {plan.skills.map((s) => (
              <li key={s.slug}>
                <b>{s.slug}</b>
                {s.role ? <span className="muted"> · {s.role}</span> : null}
                <small className="muted">{s.exists ? t('teams.share.existsKept') : t('teams.share.isNew')}</small>
              </li>
            ))}
          </ul>
        </>
      )}
      {found.length > 0 && (
        <>
          <h4>{t('teams.share.decisions')}</h4>
          <ul className="tm-share-list">
            {found.map((text, i) => (
              <li key={`${i}-${text}`}>{text}</li>
            ))}
          </ul>
          <label className="tm-share-pins">
            <input type="checkbox" checked={pins} onChange={(e) => setPins(e.target.checked)} />
            <span>{t('teams.share.includePins')}</span>
          </label>
          <p className="muted">{t('teams.share.pinsWarn')}</p>
        </>
      )}
      <p className="muted">{t('teams.share.excluded')}</p>
      <div className="tm-share-actions">
        <button type="button" className="secondary" ref={first} onClick={onClose}>
          {t('teams.share.cancel')}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setBusy(true);
            void onConfirm(pins).finally(() => setBusy(false));
          }}
        >
          {t('teams.share.confirm')}
        </button>
      </div>
    </>
  );
}
