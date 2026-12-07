// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Team > Phép thử (v0.0.3 Đợt 5, 5H, M7, like ma_nguon-mau's improvement_team): pins of the
// team's setup, and comparisons the owner records between two pins that differ in one change.
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import * as api from './api';
import './i18n';
import './improvement.css';
import { NoteLine, useAct } from './VerifiedDialog';

const RESULTS = ['better', 'same', 'worse', 'unknown'] as const;

export function TeamTrialsPanel({ teamId }: { teamId: string }) {
  const { t } = useTranslation();
  const [data, setData] = useState<{ pins: api.TeamPin[]; trials: api.TeamTrial[] } | null>(null);
  const [job, setJob] = useState('');
  const [baseline, setBaseline] = useState('');
  const [candidate, setCandidate] = useState('');
  const [kind, setKind] = useState<'procedure' | 'skill'>('procedure');
  const [ref, setRef] = useState('');
  const [result, setResult] = useState<string>('unknown');
  const [noteText, setNoteText] = useState('');
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const { busy, note, act } = useAct(reload);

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
  return (
    <div className="imp-pane">
      <p className="muted">{t('imp.team.hint')}</p>
      <div className="imp-row">
        <label>
          {t('imp.team.job')}
          <input inputMode="numeric" value={job} onChange={(e) => setJob(e.target.value.replace(/\D/g, '').slice(0, 12))} />
        </label>
        <button type="button" className="btn" disabled={busy} onClick={() => void act(() => api.pinTeam(teamId, job), t('imp.done'))}>
          {t('imp.team.pin')}
        </button>
      </div>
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
        </div>
      )}
      {(data?.trials ?? []).length > 0 && (
        <>
          <h4>{t('imp.team.trials')}</h4>
          <ul className="imp-list">
            {(data?.trials ?? []).map((tr) => (
              <li key={tr.trial_id}>
                {tr.change.kind}:{tr.change.ref} · {t(`imp.team.result.${String(tr.report.result ?? 'unknown')}`, { defaultValue: String(tr.report.result ?? '') })}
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
