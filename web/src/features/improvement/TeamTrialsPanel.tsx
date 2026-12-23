// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Team > Phép thử (v0.0.3 Đợt 5, 5H, M7, like ma_nguon-mau's improvement_team): pins of the
// team's setup, and comparisons the owner records between two pins that differ in one change.
import { FlaskConical, Users } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { PageNote } from '../../shell/phone/PhoneBar';
import { PhoneFold, PhoneItem } from '../../ui/phoneKit';
import { Said } from '../../ui/Sheet';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import * as api from './api';
import './i18n';
import './improvement.css';
import { NoteLine, useAct } from './VerifiedDialog';

const RESULTS = ['better', 'same', 'worse', 'unknown'] as const;

export function TeamTrialsPanel({ teamId }: { teamId: string }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [data, setData] = useState<{ pins: api.TeamPin[]; trials: api.TeamTrial[] } | null>(null);
  const [job, setJob] = useKept(`imp.team.${teamId}.job`, '');
  const [baseline, setBaseline] = useKept(`imp.team.${teamId}.baseline`, '');
  const [candidate, setCandidate] = useKept(`imp.team.${teamId}.candidate`, '');
  const [kind, setKind] = useKept<'procedure' | 'skill'>(`imp.team.${teamId}.kind`, 'procedure');
  const [ref, setRef] = useKept(`imp.team.${teamId}.ref`, '');
  const [result, setResult] = useKept<string>(`imp.team.${teamId}.result`, 'unknown');
  const [noteText, setNoteText] = useKept(`imp.team.${teamId}.note`, '');
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const { busy, note, act } = useAct(reload, `imp.team.${teamId}.said`);

  useEffect(() => {
    let live = true;
    api
      .getTeamTrials(teamId)
      .then((x) => live && setData(x))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [teamId, version]);

  const pins = data?.pins ?? [];
  const label = (p: api.TeamPin) => `${p.created_at.slice(0, 16).replace('T', ' ')} · ${p.manifest_hash.slice(0, 8)}`;
  const outcome = (tr: api.TeamTrial) =>
    t(`imp.team.result.${String(tr.report.result ?? 'unknown')}`, { defaultValue: String(tr.report.result ?? '') });
  const pinForm = (
    <div className="imp-row">
      <label>
        {t('imp.team.job')}
        <input inputMode="numeric" value={job} onChange={(e) => setJob(e.target.value.replace(/\D/g, '').slice(0, 12))} />
      </label>
      <button type="button" className="btn" disabled={busy} onClick={() => void act(() => api.pinTeam(teamId, job), t('imp.done'))}>
        {t('imp.team.pin')}
      </button>
    </div>
  );
  const recordForm = (
    <>
      <div className="imp-row">
        <label>
          {t('imp.team.baseline')}
          <select value={baseline} onChange={(e) => setBaseline(e.target.value)}>
            <option value="">—</option>
            {pins.map((p) => (
              <option key={p.pin_id} value={p.pin_id}>
                {label(p)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('imp.team.candidate')}
          <select value={candidate} onChange={(e) => setCandidate(e.target.value)}>
            <option value="">—</option>
            {pins.map((p) => (
              <option key={p.pin_id} value={p.pin_id}>
                {label(p)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('imp.team.changeKind')}
          <select value={kind} onChange={(e) => setKind(e.target.value as 'procedure' | 'skill')}>
            <option value="procedure">{t('imp.proc.title')}</option>
            <option value="skill">{t('imp.tabs.experiments')}</option>
          </select>
        </label>
        <label>
          {t('imp.team.changeRef')}
          <input value={ref} maxLength={80} onChange={(e) => setRef(e.target.value.trim())} />
        </label>
        <label>
          {t('imp.team.trials')}
          <select value={result} onChange={(e) => setResult(e.target.value)}>
            {RESULTS.map((r) => (
              <option key={r} value={r}>
                {t(`imp.team.result.${r}`)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label>
        {t('imp.team.note')}
        <input value={noteText} maxLength={1000} onChange={(e) => setNoteText(e.target.value)} />
      </label>
      <button
        type="button"
        className="btn primary"
        disabled={busy || !baseline || !candidate || baseline === candidate || !ref}
        onClick={() => void act(() => api.recordTeamTrial(baseline, candidate, { kind, ref }, result, noteText), t('imp.done'))}
      >
        {t('imp.team.record')}
      </button>
    </>
  );

  if (phone) {
    const trials = data?.trials ?? [];
    return (
      <>
        <PageNote text={t('imp.team.hint')}>{null}</PageNote>
        <ul className="ph-list">
          <PhoneFold title={t('imp.team.pin')}>
            <div className="sheet-text imp-sheet">{pinForm}</div>
          </PhoneFold>
          {pins.length >= 2 ? (
            <PhoneFold title={t('imp.team.record')} tall>
              <div className="sheet-text imp-sheet">{recordForm}</div>
            </PhoneFold>
          ) : null}
        </ul>
        <Said>
          <NoteLine note={note} />
        </Said>
        <h2 className="ph-h">{t('imp.team.pins')}</h2>
        {pins.length === 0 ? <p className="ph-empty">{t('imp.team.empty')}</p> : null}
        <ul className="ph-list">
          {pins.map((p) => (
            <PhoneItem key={p.pin_id} icon={Users} title={label(p)} sub={p.task_id ? `#${p.task_id}` : undefined} />
          ))}
        </ul>
        {trials.length > 0 ? (
          <>
            <h2 className="ph-h">{t('imp.team.trials')}</h2>
            <ul className="ph-list">
              {trials.map((tr) => (
                <PhoneItem
                  key={tr.trial_id}
                  icon={FlaskConical}
                  title={`${tr.change.ref}: ${outcome(tr)}`}
                  sub={tr.report.reason ? String(tr.report.reason) : undefined}
                  wrap
                />
              ))}
            </ul>
          </>
        ) : null}
      </>
    );
  }

  return (
    <div className="imp-pane">
      <p className="muted">{t('imp.team.hint')}</p>
      {pinForm}
      <h4>{t('imp.team.pins')}</h4>
      {pins.length === 0 && <p className="muted">{t('imp.team.empty')}</p>}
      <ul className="imp-list">
        {pins.map((p) => (
          <li key={p.pin_id}>
            {label(p)}
            {p.task_id && <small className="muted"> · #{p.task_id}</small>}
          </li>
        ))}
      </ul>
      {pins.length >= 2 && (
        <div className="imp-form">
          <strong>{t('imp.team.record')}</strong>
          {recordForm}
        </div>
      )}
      {(data?.trials ?? []).length > 0 && (
        <>
          <h4>{t('imp.team.trials')}</h4>
          <ul className="imp-list">
            {(data?.trials ?? []).map((tr) => (
              <li key={tr.trial_id}>
                {tr.change.kind}:{tr.change.ref} · {outcome(tr)}
                {tr.report.reason ? <small className="muted"> · {String(tr.report.reason)}</small> : null}
              </li>
            ))}
          </ul>
        </>
      )}
      <NoteLine note={note} />
    </div>
  );
}
