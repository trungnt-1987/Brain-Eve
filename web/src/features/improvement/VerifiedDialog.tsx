// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Cải tiến có kiểm chứng" of one skill (v0.0.3 Đợt 5, 5H, M0-M4, like ma_nguon-mau's skill
// improvement panel): cases, experiments with at most 2 candidates, comparisons the owner
// starts, approval of an exact change, applying to one assistant (optionally a canary), and a
// routing description for the main chat.
import { BadgeCheck, X } from 'lucide-react';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import { useDialogKeys } from '../learning/dialog';
import { listAgents } from '../partners/api';
import * as api from './api';
import './i18n';
import './improvement.css';

type Tab = 'cases' | 'experiments' | 'live' | 'routing';
const TABS: Tab[] = ['cases', 'experiments', 'live', 'routing'];
const POLL_MS = 4000;

export function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

export interface Note {
  ok: boolean;
  text: string;
}

/** Run one owner action: busy flag, a note, then reload. */
export function useAct(reload: () => void) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note | null>(null);
  const act = useCallback(
    async (work: () => Promise<unknown>, done: string) => {
      setBusy(true);
      setNote(null);
      try {
        await work();
        setNote({ ok: true, text: done });
        reload();
      } catch (err) {
        setNote({ ok: false, text: message(err) });
      } finally {
        setBusy(false);
      }
    },
    [reload],
  );
  return { busy, note, setNote, act };
}

export function NoteLine({ note }: { note: Note | null }) {
  if (!note) return null;
  return (
    <p className={note.ok ? 'imp-note' : 'imp-note imp-note-bad'} role="status">
      {note.text}
    </p>
  );
}

export function VerifiedDialog({ slug, name, onClose }: { slug: string; name: string; onClose: () => void }) {
  const { t } = useTranslation();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLButtonElement>(null);
  useDialogKeys(box, first, onClose);
  const [policy, setPolicy] = useState<api.Policy | null>(null);
  const [target, setTarget] = useState<api.Target | null | undefined>(undefined);
  const [tab, setTab] = useState<Tab>('cases');
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const { busy, note, setNote, act } = useAct(reload);

  useEffect(() => {
    let live = true;
    Promise.all([api.getPolicy(), api.listTargets('skill')])
      .then(([p, targets]) => {
        if (!live) return;
        setPolicy(p);
        setTarget(targets.find((x) => x.slug === slug && x.status === 'live') ?? null);
      })
      .catch((err: unknown) => live && setNote({ ok: false, text: message(err) }));
    return () => {
      live = false;
    };
  }, [slug, version, setNote]);

  return createPortal(
    <div className="key-scrim" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="key-dialog sk-dialog imp-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={titleId}>
            <BadgeCheck aria-hidden="true" />
            {t('imp.title', { name })}
          </h2>
          <button type="button" className="icon" ref={first} onClick={onClose} aria-label={t('imp.close')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body sk-dialog-body">
          <p className="muted">{t('imp.hint')}</p>
          {policy?.mode === 'off' && <p className="imp-warn">{t('imp.off')}</p>}
          <NoteLine note={note} />
          {target === undefined && <p className="muted">{t('imp.loading')}</p>}
          {target === null && (
            <div className="imp-row">
              <span>{t('imp.notTracked')}</span>
              <button type="button" className="btn primary" disabled={busy || policy?.mode === 'off'} onClick={() => void act(() => api.capture('skill', slug), t('imp.done'))}>
                {t('imp.track')}
              </button>
            </div>
          )}
          {target && target.drift === 'changed' && (
            <div className="imp-row imp-warn">
              <span>{t('imp.drift')}</span>
              <button type="button" className="btn" disabled={busy} onClick={() => void act(() => api.capture('skill', slug, target.generation), t('imp.done'))}>
                {t('imp.recapture')}
              </button>
            </div>
          )}
          {target && (
            <>
              <div className="tabs" role="tablist" aria-label={t('imp.open')}>
                {TABS.map((name_) => (
                  <button key={name_} type="button" role="tab" aria-selected={tab === name_} className={tab === name_ ? 'on' : undefined} onClick={() => setTab(name_)}>
                    {t(`imp.tabs.${name_}`)}
                  </button>
                ))}
              </div>
              <div role="tabpanel">
                {tab === 'cases' && <CasesTab target={target} />}
                {tab === 'experiments' && <ExperimentsTab target={target} />}
                {tab === 'live' && <LiveTab target={target} />}
                {tab === 'routing' && <RoutingTab target={target} />}
              </div>
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}

// ------------------------------------------------------------------------- cases
const KINDS: api.Criterion['kind'][] = ['contains', 'not_contains', 'regex', 'equals', 'json_keys', 'max_chars', 'owner_confirm'];

function toCriterion(c: { kind: api.Criterion['kind']; value: string; critical: boolean }): api.Criterion {
  if (c.kind === 'json_keys') return { kind: c.kind, value: c.value.split(',').map((s) => s.trim()).filter(Boolean), critical: c.critical };
  if (c.kind === 'max_chars') return { kind: c.kind, value: Number(c.value) || 0, critical: c.critical };
  return { kind: c.kind, value: c.value, critical: c.critical };
}

function CasesTab({ target }: { target: api.Target }) {
  const { t } = useTranslation();
  const [cases, setCases] = useState<api.Case[]>([]);
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const { busy, note, act } = useAct(reload);
  const [input, setInput] = useState('');
  const [title, setTitle] = useState('');
  const [family, setFamily] = useState('');
  const [split, setSplit] = useState('auto');
  const [criteria, setCriteria] = useState([{ kind: 'contains' as api.Criterion['kind'], value: '', critical: true }]);

  useEffect(() => {
    let live = true;
    api.listCases(target.target_id).then((c) => live && setCases(c)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [target.target_id, version]);

  function add() {
    void act(async () => {
      await api.addCase(target.target_id, { input, title, family, split, contract: criteria.map(toCriterion) });
      setInput('');
      setTitle('');
    }, t('imp.done'));
  }

  return (
    <div className="imp-pane">
      {cases.length === 0 && <p className="muted">{t('imp.cases.empty')}</p>}
      <ul className="imp-list">
        {cases.map((c) => (
          <li key={c.case_id} className={c.active ? undefined : 'imp-dim'}>
            <span className={`imp-badge imp-split-${c.split}`}>{t(`imp.split.${c.split}`)}</span> <strong>{c.title}</strong>
            {c.family && c.family !== c.case_id && <small className="muted"> · {c.family}</small>}
            {c.seal === 'consumed' && <small className="muted"> · {t('imp.cases.consumed')}</small>}
            {c.active && (
              <button type="button" className="btn imp-small" disabled={busy} onClick={() => void act(() => api.retireCase(c.case_id), t('imp.done'))}>
                {t('imp.cases.retire')}
              </button>
            )}
          </li>
        ))}
      </ul>
      <details>
        <summary>{t('imp.cases.add')}</summary>
        <div className="imp-form">
          <label>
            {t('imp.cases.input')}
            <textarea rows={3} maxLength={8000} value={input} onChange={(e) => setInput(e.target.value)} />
          </label>
          <div className="imp-row">
            <label>
              {t('imp.cases.title')}
              <input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
            </label>
            <label>
              {t('imp.cases.family')}
              <input value={family} maxLength={80} onChange={(e) => setFamily(e.target.value)} />
            </label>
            <label>
              {t('imp.split.auto')}
              <select value={split} onChange={(e) => setSplit(e.target.value)}>
                {['auto', 'tuning', 'qualification', 'regression'].map((s) => (
                  <option key={s} value={s}>
                    {t(`imp.split.${s}`)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <fieldset>
            <legend>{t('imp.cases.criteria')}</legend>
            {criteria.map((c, i) => (
              <div className="imp-row" key={i}>
                <select
                  aria-label={t('imp.cases.criteria')}
                  value={c.kind}
                  onChange={(e) => setCriteria(criteria.map((x, j) => (j === i ? { ...x, kind: e.target.value as api.Criterion['kind'] } : x)))}
                >
                  {KINDS.map((k) => (
                    <option key={k} value={k}>
                      {t(`imp.cases.kinds.${k}`)}
                    </option>
                  ))}
                </select>
                <input aria-label={t(`imp.cases.kinds.${c.kind}`)} value={c.value} onChange={(e) => setCriteria(criteria.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))} />
                <label className="imp-check">
                  <input type="checkbox" checked={c.critical} onChange={(e) => setCriteria(criteria.map((x, j) => (j === i ? { ...x, critical: e.target.checked } : x)))} />
                  {t('imp.cases.critical')}
                </label>
              </div>
            ))}
            <button type="button" className="btn imp-small" disabled={criteria.length >= 12} onClick={() => setCriteria([...criteria, { kind: 'contains', value: '', critical: true }])}>
              {t('imp.cases.addCriterion')}
            </button>
          </fieldset>
          <button type="button" className="btn primary" disabled={busy || !input.trim()} onClick={add}>
            {t('imp.cases.add')}
          </button>
        </div>
      </details>
      <NoteLine note={note} />
    </div>
  );
}

// ------------------------------------------------------------------- experiments
function ExperimentsTab({ target }: { target: api.Target }) {
  const { t } = useTranslation();
  const [list, setList] = useState<api.Experiment[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [title, setTitle] = useState('');
  const [failure, setFailure] = useState('');
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const { busy, note, act } = useAct(reload);

  useEffect(() => {
    let live = true;
    api.listExperiments(target.target_id).then((x) => live && setList(x)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [target.target_id, version]);

  if (open) return <ExperimentView id={open} target={target} onBack={() => { setOpen(null); reload(); }} />;
  return (
    <div className="imp-pane">
      {list.length === 0 && <p className="muted">{t('imp.exp.empty')}</p>}
      <ul className="imp-list">
        {list.map((e) => (
          <li key={e.experiment_id}>
            <button type="button" className="link" onClick={() => setOpen(e.experiment_id)}>
              {e.title || e.experiment_id}
            </button>{' '}
            <small className="muted">· {t(`imp.exp.status.${e.status}`)}</small>
          </li>
        ))}
      </ul>
      <details>
        <summary>{t('imp.exp.new')}</summary>
        <div className="imp-form">
          <label>
            {t('imp.exp.titleField')}
            <input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label>
            {t('imp.exp.failure')}
            <textarea rows={2} maxLength={4000} value={failure} onChange={(e) => setFailure(e.target.value)} />
          </label>
          <button type="button" className="btn primary" disabled={busy} onClick={() => void act(() => api.createExperiment(target.target_id, title, failure), t('imp.done'))}>
            {t('imp.exp.create')}
          </button>
        </div>
      </details>
      <NoteLine note={note} />
    </div>
  );
}

function Outcome({ summary }: { summary: api.ReportSummary }) {
  const { t } = useTranslation();
  const o = summary.outcomes;
  return (
    <>
      <strong className={`imp-verdict imp-verdict-${summary.mechanical_verdict}`}>{t(`imp.exp.verdict.${summary.mechanical_verdict}`)}</strong>{' '}
      <small className="muted">{t('imp.exp.outcomes', { win: o.win, tie: o.tie, loss: o.loss, unknown: o.unknown, p: summary.p_value })}</small>
      {summary.kind === 'final' && <small className="muted"> · {summary.pilot.numeric_gate ? t('imp.exp.gate') : t('imp.exp.noGate')}</small>}
    </>
  );
}

function ExperimentView({ id, target, onBack }: { id: string; target: api.Target; onBack: () => void }) {
  const { t } = useTranslation();
  const [exp, setExp] = useState<api.Experiment | null>(null);
  const [trials, setTrials] = useState<api.Trial[]>([]);
  const [text, setText] = useState('');
  const [hypothesis, setHypothesis] = useState('');
  const [region, setRegion] = useState({ start: '', end: '' });
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const { busy, note, act } = useAct(reload);
  const running = exp?.running || exp?.status === 'running';

  useEffect(() => {
    let live = true;
    Promise.all([api.getExperiment(id), api.getTrials(id)])
      .then(([e, tr]) => {
        if (!live) return;
        setExp(e);
        setTrials(tr);
        setText((old) => old || e.base_text || '');
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [id, version]);

  useEffect(() => {
    if (!running) return undefined;
    const timer = window.setTimeout(reload, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [running, exp, reload]);

  if (!exp) return <p className="muted">{t('imp.loading')}</p>;
  const cands = exp.candidates ?? [];
  const open = exp.status !== 'closed';

  function run(phase: 'tuning' | 'final') {
    if (!window.confirm(t('imp.exp.runConfirm'))) return;
    void act(() => api.runComparison(id, phase), t('imp.exp.started'));
  }

  return (
    <div className="imp-pane">
      <button type="button" className="link" onClick={onBack}>
        ← {t('imp.exp.back')}
      </button>
      <h3>
        {exp.title || exp.experiment_id} <small className="muted">· {t(`imp.exp.status.${exp.status}`)}</small>
      </h3>
      {exp.failure && <p className="muted">{exp.failure}</p>}
      <details>
        <summary>{t('imp.exp.base')}</summary>
        <pre className="imp-text">{exp.base_text}</pre>
        {open && (
          <div className="imp-row">
            <span>{t('imp.exp.region')}</span>
            <input aria-label="start" inputMode="numeric" value={region.start} onChange={(e) => setRegion({ ...region, start: e.target.value })} />
            <input aria-label="end" inputMode="numeric" value={region.end} onChange={(e) => setRegion({ ...region, end: e.target.value })} />
            <button type="button" className="btn imp-small" disabled={busy} onClick={() => void act(() => api.setRegion(id, Number(region.start), Number(region.end), exp.generation), t('imp.done'))}>
              {t('imp.exp.regionSet')}
            </button>
          </div>
        )}
      </details>
      <h4>{t('imp.exp.candidates', { count: cands.length })}</h4>
      <ul className="imp-list">
        {cands.map((c) => (
          <CandidateItem key={c.candidate_id} exp={exp} cand={c} busy={busy} act={act} target={target} />
        ))}
      </ul>
      {open && cands.length < 2 && (
        <details>
          <summary>{t('imp.exp.addCandidate')}</summary>
          <div className="imp-form">
            <textarea rows={10} value={text} aria-label={t('imp.exp.addCandidate')} onChange={(e) => setText(e.target.value)} />
            <label>
              {t('imp.exp.hypothesis')}
              <input value={hypothesis} maxLength={2000} onChange={(e) => setHypothesis(e.target.value)} />
            </label>
            <div className="imp-row">
              <button type="button" className="btn primary" disabled={busy} onClick={() => void act(() => api.stageCandidate(id, text, hypothesis), t('imp.done'))}>
                {t('imp.exp.addCandidate')}
              </button>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => window.confirm(t('imp.exp.writeConfirm')) && void act(() => api.eveWrites(id), t('imp.done'))}
              >
                {t('imp.exp.write')}
              </button>
            </div>
          </div>
        </details>
      )}
      {open && cands.length > 0 && (
        <div className="imp-row">
          <button type="button" className="btn" disabled={busy || running} onClick={() => run('tuning')}>
            {t('imp.exp.tuning')}
          </button>
          <button type="button" className="btn" disabled={busy || running} onClick={() => run('final')}>
            {t('imp.exp.final')}
          </button>
          {running && (
            <button type="button" className="btn" onClick={() => void act(() => api.stopComparison(), t('imp.done'))}>
              {t('imp.exp.stop')}
            </button>
          )}
        </div>
      )}
      {(exp.reports ?? []).length > 0 && (
        <>
          <h4>{t('imp.exp.reports')}</h4>
          <ul className="imp-list">
            {(exp.reports ?? []).map((r) => (
              <li key={r.report_id}>
                #{cands.find((c) => c.candidate_id === r.candidate_id)?.ordinal ?? '?'} · {t(r.kind === 'final' ? 'imp.exp.final' : 'imp.exp.tuning')}: <Outcome summary={r.summary} />
              </li>
            ))}
          </ul>
        </>
      )}
      {trials.length > 0 && (
        <details>
          <summary>{t('imp.exp.trials')}</summary>
          <ul className="imp-list">
            {trials.map((tr) => (
              <li key={tr.trial_id}>
                <small>
                  {tr.case_title} · {tr.arm === 'base' ? t('imp.exp.base') : `#${cands.find((c) => c.candidate_id === tr.arm)?.ordinal ?? '?'}`} · {tr.verdict}
                </small>
                {tr.output && <pre className="imp-text imp-text-small">{tr.output}</pre>}
                {tr.criteria
                  .filter((c) => c.kind === 'owner_confirm')
                  .map((c) => (
                    <span key={c.id} className="imp-row">
                      <button type="button" className="btn imp-small" disabled={busy} onClick={() => void act(() => api.confirmCriterion(tr, c.id, 'pass'), t('imp.done'))}>
                        {t('imp.exp.confirmPass')}
                      </button>
                      <button type="button" className="btn imp-small" disabled={busy} onClick={() => void act(() => api.confirmCriterion(tr, c.id, 'fail'), t('imp.done'))}>
                        {t('imp.exp.confirmFail')}
                      </button>
                    </span>
                  ))}
              </li>
            ))}
          </ul>
        </details>
      )}
      {open && (
        <button type="button" className="btn" disabled={busy || running} onClick={() => void act(() => api.chooseExperiment(id, 'keep_base', exp.generation), t('imp.done'))}>
          {t('imp.exp.keepBase')}
        </button>
      )}
      <NoteLine note={note} />
    </div>
  );
}

function CandidateItem({
  exp,
  cand,
  busy,
  act,
  target,
}: {
  exp: api.Experiment;
  cand: api.Candidate;
  busy: boolean;
  act: (work: () => Promise<unknown>, done: string) => Promise<void>;
  target: api.Target;
}) {
  const { t } = useTranslation();
  const chosen = exp.choice === cand.candidate_id;
  return (
    <li>
      <strong>#{cand.ordinal}</strong> <small className="muted">· {cand.source}{cand.angle ? ` · ${cand.angle}` : ''}</small>
      {cand.hypothesis && <p className="muted">{cand.hypothesis}</p>}
      <details>
        <summary>{t('imp.exp.base')} → #{cand.ordinal}</summary>
        <pre className="imp-text">{cand.text}</pre>
      </details>
      <div className="imp-row">
        {cand.authority === 'none' && (
          <button type="button" className="btn" disabled={busy} onClick={() => void act(() => api.authorize(cand, true), t('imp.exp.approved'))}>
            {t('imp.exp.approve')}
          </button>
        )}
        {cand.authority === 'active' && (
          <>
            <span className="imp-badge">{t('imp.exp.approved')}</span>
            <button type="button" className="btn imp-small" disabled={busy} onClick={() => void act(() => api.authorize(cand, false), t('imp.done'))}>
              {t('imp.exp.revoke')}
            </button>
          </>
        )}
        {cand.authority === 'revoked' && <span className="imp-badge">{t('imp.exp.revoked')}</span>}
        {exp.status !== 'closed' && (
          <button type="button" className="btn imp-small" disabled={busy} onClick={() => void act(() => api.chooseExperiment(exp.experiment_id, cand.candidate_id, exp.generation), t('imp.done'))}>
            {t('imp.exp.choose')}
          </button>
        )}
      </div>
      {cand.authority === 'active' && (exp.choice === '' || chosen) && <ApplyForm cand={cand} target={target} />}
    </li>
  );
}

function ApplyForm({ cand, target }: { cand: api.Candidate; target: api.Target }) {
  const { t } = useTranslation();
  const [agents, setAgents] = useState<{ slug: string; name: string }[]>([]);
  const [agent, setAgent] = useState('');
  const [pct, setPct] = useState('');
  const [procs, setProcs] = useState<api.Procedure[]>([]);
  const [proc, setProc] = useState('');
  const { busy, note, act } = useAct(() => undefined);

  useEffect(() => {
    let live = true;
    listAgents()
      .then((list) => live && setAgents(list.agents.map((a) => ({ slug: a.slug, name: a.name }))))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    let live = true;
    if (!agent) return undefined;
    api
      .listProcedures(agent)
      .then((x) => live && setProcs(x.procedures))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [agent]);

  function apply() {
    const share = pct.trim() ? Number(pct) : null;
    void act(
      () => (proc ? api.applyBundle(agent, cand.candidate_id, proc) : api.applySkill(cand.candidate_id, agent, share)),
      t('imp.exp.applied'),
    );
  }

  return (
    <div className="imp-form imp-apply" aria-label={t('imp.exp.apply')} data-target={target.target_id}>
      <strong>{t('imp.exp.apply')}</strong>
      <div className="imp-row">
        <label>
          {t('imp.exp.agent')}
          <select
            value={agent}
            onChange={(e) => {
              setAgent(e.target.value);
              setProcs([]);
              setProc('');
            }}
          >
            <option value="">—</option>
            {agents.map((a) => (
              <option key={a.slug} value={a.slug}>
                {a.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('imp.exp.pct')}
          <input inputMode="numeric" value={pct} disabled={!!proc} onChange={(e) => setPct(e.target.value.replace(/\D/g, '').slice(0, 2))} />
        </label>
        {procs.length > 0 && (
          <label>
            {t('imp.exp.withProcedure')}
            <select value={proc} onChange={(e) => setProc(e.target.value)}>
              <option value="">{t('imp.exp.none')}</option>
              {procs.map((p) => (
                <option key={p.procedure_id} value={p.procedure_id}>
                  {p.text.slice(0, 60)}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <button type="button" className="btn primary" disabled={busy || !agent} onClick={apply}>
        {t('imp.exp.applyButton')}
      </button>
      <NoteLine note={note} />
    </div>
  );
}

// -------------------------------------------------------------------------- live
export function PointerLine({ p, onRevert, busy }: { p: api.Pointer; onRevert?: () => void; busy: boolean }) {
  const { t } = useTranslation();
  return (
    <>
      <strong>{t(`imp.live.state.${p.state}`, { defaultValue: p.state })}</strong>
      {p.agent_slug && <> · {p.agent_slug}</>}
      {p.allocation_pct !== null && p.canary_state === 'canary' && <> · {t('imp.live.canary', { pct: p.allocation_pct })}</>}
      {p.reason && p.state !== 'active' && <small className="muted"> · {t(`imp.live.reason.${p.reason}`, { defaultValue: p.reason })}</small>}
      {p.state === 'active' && onRevert && (
        <button type="button" className="btn imp-small" disabled={busy} onClick={onRevert}>
          {t('imp.live.revert')}
        </button>
      )}
    </>
  );
}

function LiveTab({ target }: { target: api.Target }) {
  const { t } = useTranslation();
  const [pointers, setPointers] = useState<api.Pointer[]>([]);
  const [grants, setGrants] = useState<api.Grant[]>([]);
  const [canary, setCanary] = useState<api.Canary | null>(null);
  const [agent, setAgent] = useState('');
  const [pct, setPct] = useState('10');
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const { busy, note, act } = useAct(reload);

  useEffect(() => {
    let live = true;
    Promise.all([api.listSkillPointers(target.target_id), api.listGrants(target.target_id)])
      .then(([p, g]) => {
        if (!live) return;
        setPointers(p);
        setGrants(g);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [target.target_id, version]);

  return (
    <div className="imp-pane">
      {pointers.length === 0 && <p className="muted">{t('imp.live.empty')}</p>}
      <ul className="imp-list">
        {pointers.map((p) => (
          <li key={p.pointer_id}>
            <PointerLine p={p} busy={busy} onRevert={p.bundle_id ? undefined : () => void act(() => api.revertSkill(p), t('imp.done'))} />
            {p.canary_state === 'canary' && p.state === 'active' && (
              <>
                <button type="button" className="btn imp-small" onClick={() => void api.getCanary(p).then(setCanary)}>
                  {t('imp.live.exposures')}
                </button>
                <button type="button" className="btn imp-small" disabled={busy} title={t('imp.live.promoteHint')} onClick={() => void act(() => api.promote(p), t('imp.done'))}>
                  {t('imp.live.promote')}
                </button>
              </>
            )}
          </li>
        ))}
      </ul>
      {canary && (
        <ul className="imp-list">
          {canary.exposures.map((e) => (
            <li key={e.exposure_id}>
              <small>
                {e.created_at.slice(0, 16).replace('T', ' ')} · {t(`imp.live.arm.${e.arm}`)} · {e.verdict || '—'}
              </small>
              {!e.verdict && (
                <>
                  <button type="button" className="btn imp-small" disabled={busy} onClick={() => void act(async () => { await api.setVerdict(e.exposure_id, 'pass'); setCanary(await api.getCanary(canary.pointer)); }, t('imp.done'))}>
                    {t('imp.exp.confirmPass')}
                  </button>
                  <button type="button" className="btn imp-small" disabled={busy} onClick={() => void act(async () => { await api.setVerdict(e.exposure_id, 'fail'); setCanary(await api.getCanary(canary.pointer)); }, t('imp.done'))}>
                    {t('imp.exp.confirmFail')}
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      <h4>{t('imp.live.grants')}</h4>
      <ul className="imp-list">
        {grants.map((g) => (
          <li key={g.grant_id}>
            {g.agent_slug} · {g.allocation_pct}% · {g.status}
            {g.status === 'active' && (
              <button type="button" className="btn imp-small" disabled={busy} onClick={() => void act(() => api.revokeGrant(g), t('imp.done'))}>
                {t('imp.live.revokeGrant')}
              </button>
            )}
          </li>
        ))}
      </ul>
      <div className="imp-row">
        <input aria-label={t('imp.exp.agent')} placeholder={t('imp.exp.agent')} value={agent} onChange={(e) => setAgent(e.target.value.trim())} />
        <input aria-label="%" inputMode="numeric" value={pct} onChange={(e) => setPct(e.target.value.replace(/\D/g, '').slice(0, 2))} />
        <button type="button" className="btn imp-small" disabled={busy || !agent || !pct} onClick={() => void act(() => api.addGrant(target.target_id, agent, Number(pct)), t('imp.done'))}>
          {t('imp.live.grant')}
        </button>
      </div>
      <NoteLine note={note} />
    </div>
  );
}

// ----------------------------------------------------------------------- routing
export function parseRoutingCases(text: string): unknown[] {
  const out: unknown[] = [];
  for (const raw of text.split('\n')) {
    const line = raw.trim();
    if (!line) continue;
    const mark = line[0];
    const rest = line.slice(1).trim();
    if (mark === '+') out.push({ query: rest, kind: 'positive' });
    else if (mark === '-') out.push({ query: rest, kind: 'negative' });
    else if (mark === '~') {
      const [query, expected] = rest.split('=>').map((s) => s.trim());
      out.push({ query, kind: 'competing', expected: expected ?? '' });
    }
  }
  return out;
}

function RoutingTab({ target }: { target: api.Target }) {
  const { t } = useTranslation();
  const [data, setData] = useState<{ candidates: api.RoutingCandidate[]; overlays: api.Pointer[] } | null>(null);
  const [description, setDescription] = useState('');
  const [cases, setCases] = useState('');
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  const { busy, note, act } = useAct(reload);

  useEffect(() => {
    let live = true;
    api.getRouting(target.target_id).then((x) => live && setData(x)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, [target.target_id, version]);

  return (
    <div className="imp-pane">
      <p className="muted">{t('imp.routing.hint')}</p>
      <ul className="imp-list">
        {(data?.overlays ?? []).map((p) => (
          <li key={p.pointer_id}>
            <PointerLine p={p} busy={busy} onRevert={() => void act(() => api.revertRouting(p), t('imp.done'))} />
          </li>
        ))}
      </ul>
      <label>
        {t('imp.routing.description')}
        <textarea rows={2} maxLength={1024} value={description} onChange={(e) => setDescription(e.target.value)} />
      </label>
      <label>
        {t('imp.routing.cases')}
        <textarea rows={5} value={cases} onChange={(e) => setCases(e.target.value)} />
      </label>
      <button
        type="button"
        className="btn primary"
        disabled={busy || !description.trim() || !cases.trim()}
        onClick={() => void act(() => api.evaluateRouting(target.target_id, description, parseRoutingCases(cases)), t('imp.done'))}
      >
        {t('imp.routing.evaluate')}
      </button>
      <ul className="imp-list">
        {(data?.candidates ?? []).map((c) => (
          <li key={c.routing_id}>
            <strong>{t(`imp.exp.verdict.${c.verdict}`, { defaultValue: c.verdict })}</strong> · {c.description}{' '}
            <small className="muted">
              {t('imp.exp.outcomes', { win: c.report.outcomes.win, tie: c.report.outcomes.tie, loss: c.report.outcomes.loss, unknown: 0, p: c.report.p_value })}
            </small>
            {c.verdict === 'eligible' && (
              <button type="button" className="btn imp-small" disabled={busy} onClick={() => void act(() => api.applyRouting(c.routing_id), t('imp.done'))}>
                {t('imp.routing.apply')}
              </button>
            )}
          </li>
        ))}
      </ul>
      <NoteLine note={note} />
    </div>
  );
}
