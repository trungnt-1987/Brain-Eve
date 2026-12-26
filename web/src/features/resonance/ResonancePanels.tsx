// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Auto and Cộng hưởng sections of an assistant on the Trợ lý page (v0.0.3 Q4): its own
// rhythm with the check-backs it set, the goals it works on in the background, and the lessons
// on how it presents. Every switch here is the owner's: no chat line reaches them.
import { confirm } from '../../ui/confirm';
import { CalendarClock, Target, X } from 'lucide-react';
import { type FormEvent, Fragment, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { formatDateTime } from '../../ui/datetime';
import { useKept, useKeptNote } from '../../ui/useKept';
import {
  type AutoState,
  cancelCheckback,
  type CheckParams,
  createGoal,
  type Criterion,
  type CriterionInput,
  decidePresentationLesson,
  type Evaluator,
  type FrameInput,
  getAuto,
  getDraft,
  getReviewer,
  GOALS_CHANGED,
  type Goal,
  type GoalAction,
  goalCommand,
  listGoals,
  listMethodLessons,
  listPresentationLessons,
  type MethodTrial,
  type PresentationLesson,
  setAuto,
  setReviewer,
} from './api';
import './i18n';
import './resonance.css';

function errText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

const CLOSED = new Set(['succeeded', 'cancelled']);

/** "Nhịp chủ động": the Auto switch, the rhythm, today's wakes and the check-backs. */
export function AutoSection({ slug }: { slug: string }) {
  const { t } = useTranslation();
  const [state, setState] = useState<AutoState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    getAuto(slug)
      .then((s) => live && setState(s))
      .catch((err: unknown) => live && setError(errText(err)));
    return () => {
      live = false;
    };
  }, [slug]);

  async function toggle(on: boolean) {
    if (!state) return;
    // Asked every time Auto goes on (v0.0.3 V3): it hands the assistant full tools.
    if (on && !(await confirm({ body: t('resonance.auto.confirm', { cap: state.daily_cap }) }))) return;
    setBusy(true);
    try {
      setState(await setAuto(slug, on, on));
      setError(null);
    } catch (err) {
      setError(errText(err));
    } finally {
      setBusy(false);
    }
  }

  async function dropCheckback(id: number) {
    try {
      await cancelCheckback(slug, id);
      setState(await getAuto(slug));
    } catch (err) {
      setError(errText(err));
    }
  }

  return (
    <section aria-labelledby="rs-auto">
      <h3 id="rs-auto">
        <CalendarClock aria-hidden="true" />
        {t('resonance.auto.title')}
      </h3>
      <p className="muted">{t('resonance.auto.help')}</p>
      {state && (
        <>
          <label className="rs-switch">
            <input type="checkbox" checked={state.auto} disabled={busy} onChange={(e) => void toggle(e.target.checked)} />
            {t('resonance.auto.switch')}
          </label>
          {state.auto ? (
            <dl className="rs-facts">
              <dt>{t('resonance.auto.tier')}</dt>
              <dd>
                {t(`resonance.auto.tiers.${state.tier}`, {
                  defaultValue: String(state.tier),
                })}
              </dd>
              <dt>{t('resonance.auto.next')}</dt>
              <dd>{state.next_wake_at ? formatDateTime(state.next_wake_at) : '—'}</dd>
              <dt>{t('resonance.auto.last')}</dt>
              <dd>{state.last_wake_at ? formatDateTime(state.last_wake_at) : '—'}</dd>
              {state.last_result && (
                <>
                  <dt>{t('resonance.auto.lastResult')}</dt>
                  <dd className="rs-clip">{state.last_result}</dd>
                </>
              )}
              <dt />
              <dd className="muted">
                {t('resonance.auto.today', {
                  n: state.turns_today,
                  cap: state.daily_cap,
                })}
              </dd>
            </dl>
          ) : (
            <p className="muted">{t('resonance.auto.off')}</p>
          )}
          <h4 className="rs-sub">{t('resonance.auto.checkbacks')}</h4>
          {state.checkbacks.length === 0 ? (
            <p className="muted">{t('resonance.auto.noCheckbacks')}</p>
          ) : (
            <ul className="pt-lessons">
              {state.checkbacks.map((c) => (
                <li key={c.id} className="rs-row">
                  <span>
                    <b>{formatDateTime(c.due_at)}</b> {c.note}
                  </span>
                  <button
                    type="button"
                    className="cx-icon"
                    aria-label={t('resonance.auto.cancel')}
                    title={t('resonance.auto.cancel')}
                    onClick={() => void dropCheckback(c.id)}
                  >
                    <X aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

function toIso(local: string): string | null {
  if (!local) return null;
  const at = new Date(local);
  return Number.isNaN(at.getTime()) ? null : at.toISOString();
}

interface CritRow {
  description: string;
  evaluator: Evaluator;
  minChars: string;
  mustContain: string;
}

interface GuardRow {
  description: string;
  path: string;
  mustContain: string;
}

const EVALUATOR_LIST: Evaluator[] = ['human_confirmation', 'artifact_contract'];

function splitWords(text: string): string[] {
  return text
    .split(/[,;\n]/)
    .map((w) => w.trim())
    .filter(Boolean)
    .slice(0, 10);
}

function linesOf(text: string, max: number): string[] {
  return text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean)
    .slice(0, max);
}

/** The rows of the form as the server takes them (code checks, or the owner confirms). */
function criteriaOf(rows: CritRow[]): (string | CriterionInput)[] {
  const out: (string | CriterionInput)[] = [];
  for (const r of rows) {
    const description = r.description.trim();
    if (!description) continue;
    if (r.evaluator === 'human_confirmation') out.push({ description, evaluator: r.evaluator });
    else {
      const params: CheckParams = {};
      const min = Number(r.minChars);
      if (min > 0) params.min_chars = Math.min(200000, Math.floor(min));
      const words = splitWords(r.mustContain);
      if (words.length) params.must_contain = words;
      out.push({ description, evaluator: r.evaluator, params });
    }
  }
  return out.slice(0, 8);
}

function rowsOf(criteria: Criterion[]): CritRow[] {
  return criteria.map((c) => ({
    description: c.description,
    evaluator: c.evaluator,
    minChars: c.params.min_chars ? String(c.params.min_chars) : '',
    mustContain: (c.params.must_contain ?? []).join(', '),
  }));
}

const EMPTY_ROW: CritRow = {
  description: '',
  evaluator: 'human_confirmation',
  minChars: '',
  mustContain: '',
};

/** One row per criterion: what is checked and who checks it. */
function CriteriaEditor({ rows, onChange }: { rows: CritRow[]; onChange: (rows: CritRow[]) => void }) {
  const { t } = useTranslation();
  const set = (i: number, patch: Partial<CritRow>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <fieldset className="rs-fieldset">
      <legend>{t('resonance.goals.criteria')}</legend>
      {rows.map((r, i) => (
        <div key={i} className="rs-crit">
          <input
            value={r.description}
            maxLength={300}
            aria-label={t('resonance.goals.criterionText', { n: i + 1 })}
            placeholder={t('resonance.goals.criterionText', { n: i + 1 })}
            onChange={(e) => set(i, { description: e.target.value })}
          />
          <select
            value={r.evaluator}
            aria-label={t('resonance.goals.evaluator')}
            onChange={(e) => set(i, { evaluator: e.target.value as Evaluator })}
          >
            {EVALUATOR_LIST.map((ev) => (
              <option key={ev} value={ev}>
                {t(`resonance.goals.evaluators.${ev}`)}
              </option>
            ))}
          </select>
          {r.evaluator === 'artifact_contract' && (
            <div className="rs-pair">
              <input
                type="number"
                min={0}
                value={r.minChars}
                aria-label={t('resonance.goals.minChars')}
                placeholder={t('resonance.goals.minChars')}
                onChange={(e) => set(i, { minChars: e.target.value })}
              />
              <input
                value={r.mustContain}
                maxLength={500}
                aria-label={t('resonance.goals.mustContain')}
                placeholder={t('resonance.goals.mustContain')}
                onChange={(e) => set(i, { mustContain: e.target.value })}
              />
            </div>
          )}
          {rows.length > 1 && (
            <button
              type="button"
              className="cx-icon"
              aria-label={t('resonance.goals.removeCriterion')}
              title={t('resonance.goals.removeCriterion')}
              onClick={() => onChange(rows.filter((_, j) => j !== i))}
            >
              <X aria-hidden="true" />
            </button>
          )}
        </div>
      ))}
      {rows.length < 8 && (
        <button type="button" className="cx-ghost pt-small" onClick={() => onChange([...rows, { ...EMPTY_ROW }])}>
          {t('resonance.goals.addCriterion')}
        </button>
      )}
      <p className="muted">{t('resonance.goals.evaluatorHint')}</p>
    </fieldset>
  );
}

function GoalForm({ slug, onDone, onCancel }: { slug: string; onDone: () => void; onCancel: () => void }) {
  const { t } = useTranslation();
  const kept = `goal.new.${slug}`;
  const [title, setTitle] = useKept(`${kept}.title`, '');
  const [understanding, setUnderstanding] = useKept(`${kept}.understanding`, '');
  const [rows, setRows] = useKept<CritRow[]>(`${kept}.rows`, [{ ...EMPTY_ROW }]);
  const [mode, setMode] = useKept<'achieve' | 'maintain'>(`${kept}.mode`, 'achieve');
  const [constraints, setConstraints] = useKept(`${kept}.constraints`, '');
  const [guards, setGuards] = useKept<GuardRow[]>(`${kept}.guards`, []);
  const [target, setTarget] = useKept(`${kept}.target`, '');
  const [deadline, setDeadline] = useKept(`${kept}.deadline`, '');
  const [budget, setBudget] = useKept(`${kept}.budget`, 6);
  const [allow, setAllow] = useKept(`${kept}.allow`, false);
  const [error, setError] = useKeptNote<string | null>(`${kept}.error`, null);
  /** The form is on its way: a second press of "Giao" sends nothing (QA5-004). */
  const [sending, setSending] = useState(false);
  const busy = useRef(false);

  const criteria = criteriaOf(rows);
  const setGuard = (i: number, patch: Partial<GuardRow>) => setGuards(guards.map((g, j) => (j === i ? { ...g, ...patch } : g)));

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!title.trim() || criteria.length === 0 || busy.current) return;
    if (deadline && new Date(deadline).getTime() <= Date.now()) {
      setError(t('resonance.goals.deadlinePast'));
      return;
    }
    busy.current = true;
    setSending(true);
    const frame: FrameInput = {};
    if (understanding.trim()) frame.understanding = understanding.trim();
    if (mode === 'maintain') {
      frame.mode = 'maintain';
      if (!deadline) frame.horizon = { kind: 'maintain' };
    }
    const kept = linesOf(constraints, 20);
    if (kept.length) frame.constraints = kept;
    const g = guards
      .filter((x) => x.description.trim() && x.path.trim())
      .slice(0, 5)
      .map((x) => {
        const params: CheckParams = { path: x.path.trim() };
        const words = splitWords(x.mustContain);
        if (words.length) params.must_contain = words;
        return { description: x.description.trim(), params };
      });
    if (g.length) frame.guards = g;
    try {
      await createGoal({
        agent: slug,
        title: title.trim(),
        criteria,
        target_path: target.trim(),
        deadline: toIso(deadline),
        budget,
        allow_write: allow && Boolean(target.trim()),
        ...(Object.keys(frame).length ? { frame } : {}),
      });
      onDone();
    } catch (err) {
      setError(errText(err));
      busy.current = false;
      setSending(false);
    }
  }

  return (
    <form className="rs-form" onSubmit={(e) => void submit(e)}>
      <label>
        {t('resonance.goals.titleField')}
        <input value={title} maxLength={200} required onChange={(e) => setTitle(e.target.value)} />
      </label>
      <label>
        {t('resonance.goals.understandingField')}
        <textarea value={understanding} rows={2} maxLength={500} onChange={(e) => setUnderstanding(e.target.value)} />
      </label>
      <CriteriaEditor rows={rows} onChange={setRows} />
      <label>
        {t('resonance.goals.modeField')}
        <select value={mode} onChange={(e) => setMode(e.target.value as 'achieve' | 'maintain')}>
          <option value="achieve">{t('resonance.goals.modes.achieve')}</option>
          <option value="maintain">{t('resonance.goals.modes.maintain')}</option>
        </select>
      </label>
      <label>
        {t('resonance.goals.constraintsField')}
        <textarea value={constraints} rows={2} maxLength={2000} onChange={(e) => setConstraints(e.target.value)} />
      </label>
      <label>
        {t('resonance.goals.target')}
        <input value={target} maxLength={300} placeholder="notes/ket-qua.md" onChange={(e) => setTarget(e.target.value)} />
      </label>
      <div className="rs-pair">
        <label>
          {t('resonance.goals.deadline')}
          <input type="datetime-local" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
        </label>
        <label>
          {t('resonance.goals.budget')}
          <input
            type="number"
            min={1}
            max={30}
            value={budget}
            onChange={(e) => setBudget(Math.min(30, Math.max(1, Number(e.target.value) || 1)))}
          />
        </label>
      </div>
      <fieldset className="rs-fieldset">
        <legend>{t('resonance.goals.guardsField')}</legend>
        <p className="muted">{t('resonance.goals.guardsHint')}</p>
        {guards.map((g, i) => (
          <div key={i} className="rs-crit">
            <input
              value={g.description}
              maxLength={300}
              aria-label={t('resonance.goals.guardText')}
              placeholder={t('resonance.goals.guardText')}
              onChange={(e) => setGuard(i, { description: e.target.value })}
            />
            <div className="rs-pair">
              <input
                value={g.path}
                maxLength={260}
                aria-label={t('resonance.goals.guardPath')}
                placeholder={t('resonance.goals.guardPath')}
                onChange={(e) => setGuard(i, { path: e.target.value })}
              />
              <input
                value={g.mustContain}
                maxLength={500}
                aria-label={t('resonance.goals.mustContain')}
                placeholder={t('resonance.goals.mustContain')}
                onChange={(e) => setGuard(i, { mustContain: e.target.value })}
              />
            </div>
            <button
              type="button"
              className="cx-icon"
              aria-label={t('resonance.goals.removeGuard')}
              title={t('resonance.goals.removeGuard')}
              onClick={() => setGuards(guards.filter((_, j) => j !== i))}
            >
              <X aria-hidden="true" />
            </button>
          </div>
        ))}
        {guards.length < 5 && (
          <button
            type="button"
            className="cx-ghost pt-small"
            onClick={() => setGuards([...guards, { description: '', path: '', mustContain: '' }])}
          >
            {t('resonance.goals.addGuard')}
          </button>
        )}
      </fieldset>
      <label className="rs-switch">
        <input type="checkbox" checked={allow} disabled={!target.trim()} onChange={(e) => setAllow(e.target.checked)} />
        {t('resonance.goals.allowWrite')}
      </label>
      <p className="muted">{t('resonance.goals.allowWriteHint')}</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="pt-inline">
        <button type="submit" className="cx-primary pt-small" disabled={sending || !title.trim() || criteria.length === 0}>
          {t('resonance.goals.create')}
        </button>
        <button type="button" className="cx-ghost pt-small" onClick={onCancel}>
          {t('resonance.goals.cancelForm')}
        </button>
      </div>
    </form>
  );
}

/** The buttons a goal offers in its current state; the server checks them again. */
function actionsOf(goal: Goal): GoalAction[] {
  if (CLOSED.has(goal.status)) return [];
  const out: GoalAction[] = [];
  if (goal.target_path && goal.scope !== 'granted' && goal.scope !== 'none') out.push('approve_scope');
  // Granted, but the note was not Eve's to overwrite: the owner may write the kept draft.
  if (goal.scope === 'granted' && goal.has_draft) out.push('approve_scope');
  if (goal.scope === 'pending') out.push('deny_scope');
  if (goal.scope === 'granted') out.push('revoke');
  if (goal.status === 'open' || goal.status === 'waiting') out.push('pause');
  if (goal.status === 'paused' || goal.status === 'waiting' || goal.status === 'blocked') out.push('resume');
  if (goal.deadline && goal.frame.horizon?.kind === 'deadline') out.push('drop_deadline');
  if (goal.team === 'active') out.push('detach_review');
  if (goal.method && goal.method !== 'work.v1') out.push('revert_method');
  out.push('add_budget', 'cancel');
  return out;
}

const CONFIRMING = new Set(['cancel', 'drop_deadline', 'detach_review', 'revert_method']);

/** The frame the assistant works from: its understanding, the horizon and what it assumes. */
function FrameFacts({ goal }: { goal: Goal }) {
  const { t } = useTranslation();
  const f = goal.frame;
  const h = f.horizon;
  const lists: [string, string[] | undefined][] = [
    ['assumptions', f.assumptions],
    ['constraints', f.constraints],
    ['targets', f.targets?.map((x) => x.text)],
    ['questions', f.open_questions],
  ];
  return (
    <dl className="rs-facts">
      {f.understanding && f.understanding !== goal.title && (
        <>
          <dt>{t('resonance.goals.frame.understanding')}</dt>
          <dd className="rs-clip">{f.understanding}</dd>
        </>
      )}
      {f.relevant_quote && (
        <>
          <dt>{t('resonance.goals.frame.quote')}</dt>
          <dd className="rs-clip">«{f.relevant_quote}»</dd>
        </>
      )}
      <dt>{t('resonance.goals.frame.stage')}</dt>
      <dd>
        {t(`resonance.goals.stages.${f.stage ?? 'delivery'}`)} · {t(`resonance.goals.modes.${f.mode ?? 'achieve'}`)}
        {goal.health && ` · ${t(`resonance.goals.health.${goal.health}`, { defaultValue: goal.health })}`}
      </dd>
      {h && (
        <>
          <dt>{t('resonance.goals.frame.horizon')}</dt>
          <dd>
            {t(`resonance.goals.horizons.${h.kind}`, { defaultValue: h.kind })}
            {h.at && ` · ${formatDateTime(h.at)}`}
            {h.event && ` · ${h.event}`}
            {h.kind === 'deadline' && h.from_user && h.quote && ` («${h.quote}»)`}
          </dd>
        </>
      )}
      {lists.map(([key, items]) =>
        items && items.length > 0 ? (
          <Fragment key={key}>
            <dt>{t(`resonance.goals.frame.${key}`)}</dt>
            <dd>
              <ul className="rs-criteria">
                {items.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            </dd>
          </Fragment>
        ) : null,
      )}
    </dl>
  );
}

function GoalItem({ goal, onChanged }: { goal: Goal; onChanged: () => void }) {
  const { t } = useTranslation();
  const kept = `goal.${goal.id}`;
  const [mode, setMode] = useKept<'feedback' | 'revise' | null>(`${kept}.mode`, null);
  const [note, setNote] = useKept(`${kept}.note`, '');
  const [title, setTitle] = useKept(`${kept}.title`, goal.title);
  const [rows, setRows] = useKept<CritRow[]>(`${kept}.rows`, rowsOf(goal.criteria));
  const [draft, setDraft] = useKept<{ id: string; text: string } | null>(`${kept}.draft`, null);
  const [error, setError] = useKeptNote<string | null>(`${kept}.error`, null);
  const closed = CLOSED.has(goal.status);
  const awaitingConfirm = goal.block_reason === 'confirm';

  async function run(action: GoalAction, extra: Partial<Parameters<typeof goalCommand>[1]> = {}) {
    if (CONFIRMING.has(action) && !(await confirm({ body: t(`resonance.goals.confirmAsk.${action}`), tone: 'danger' }))) return;
    try {
      await goalCommand(goal.id, { action, ...extra });
      setError(null);
      setMode(null);
      setNote('');
      onChanged();
    } catch (err) {
      setError(errText(err));
    }
  }

  async function preview(id: string) {
    if (draft?.id === id) {
      setDraft(null);
      return;
    }
    try {
      const row = await getDraft(goal.id, id);
      setDraft({ id, text: row.text });
    } catch (err) {
      setError(errText(err));
    }
  }

  return (
    <li className="rs-goal">
      <div className="rs-row">
        <b>{goal.title}</b>
        <span className={`rs-badge rs-${goal.status}`}>
          {t(`resonance.goals.status.${goal.status}`, {
            defaultValue: goal.status,
          })}
        </span>
      </div>
      {goal.block_reason && !closed && (
        <small className="rs-why">
          {t(`resonance.goals.why.${goal.block_reason}`, {
            defaultValue: goal.block_reason,
          })}
        </small>
      )}
      <FrameFacts goal={goal} />
      <ul className="rs-criteria">
        {goal.criteria.map((c) => {
          const given = goal.confirmations[c.id];
          return (
            <li key={c.id}>
              <span className="rs-badge">
                {t(`resonance.goals.evaluators.${c.evaluator}`, {
                  defaultValue: c.evaluator,
                })}
              </span>{' '}
              {c.description}
              {c.params.min_chars ? ` · ≥ ${c.params.min_chars}` : ''}
              {c.params.must_contain?.length ? ` · «${c.params.must_contain.join('», «')}»` : ''}
              {given && ` · ${t(`resonance.goals.verdicts.${given.verdict}`, { defaultValue: given.verdict })}`}
              {c.evaluator === 'human_confirmation' && awaitingConfirm && !given && (
                <span className="pt-inline">
                  <button
                    type="button"
                    className="cx-ghost pt-small"
                    onClick={() => void run('confirm', { criterion: c.id, verdict: 'met' })}
                  >
                    {t('resonance.goals.verdicts.met')}
                  </button>
                  <button
                    type="button"
                    className="cx-ghost pt-small"
                    onClick={() => setMode('feedback')}
                    title={t('resonance.goals.notMetHint')}
                  >
                    {t('resonance.goals.verdicts.not_met')}
                  </button>
                </span>
              )}
            </li>
          );
        })}
      </ul>
      {goal.guards.length > 0 && (
        <div>
          <h4 className="rs-sub">{t('resonance.goals.guardsField')}</h4>
          <ul className="rs-criteria">
            {goal.guards.map((g) => (
              <li key={g.id} className="rs-row">
                <span>
                  {g.description} · <code>{g.params.path}</code>
                </span>
                {!closed && (
                  <button
                    type="button"
                    className="cx-ghost pt-small"
                    onClick={() => {
                      void confirm({ body: t('resonance.goals.confirmAsk.drop_guard'), confirmLabel: t('resonance.goals.actions.drop_guard'), tone: 'danger' }).then((ok) => {
                        if (ok) void run('drop_guard', { guard_id: g.id });
                      });
                    }}
                  >
                    {t('resonance.goals.actions.drop_guard')}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      <small className="muted">
        {t('resonance.goals.progress', {
          used: goal.calls_used,
          budget: goal.budget,
          score: goal.last_score.toFixed(2),
        })}
        {goal.target_path && (
          <>
            {' · '}
            <Link to={`/brain?note=${encodeURIComponent(goal.target_path)}`}>{goal.target_path}</Link>
            {' · '}
            {t(`resonance.goals.scope.${goal.scope}`, {
              defaultValue: goal.scope,
            })}
          </>
        )}
        {goal.deadline && ` · ${formatDateTime(goal.deadline)}`}
      </small>
      {goal.reviewer && (
        <small className="muted">
          {t(goal.team === 'active' ? 'resonance.goals.reviewerActive' : 'resonance.goals.reviewerDetached', {
            name: goal.reviewer,
            maker: goal.maker_used,
            reviewer: goal.reviewer_used,
            rounds: goal.review_rounds,
          })}
        </small>
      )}
      {goal.review_fixes && <small className="muted rs-clip">{t('resonance.goals.reviewFixes', { text: goal.review_fixes })}</small>}
      <small className="muted">
        {t('resonance.goals.method', { label: goal.method_label })}
        {goal.trial &&
          ` · ${t('resonance.goals.trial', { label: goal.trial.to_label, status: t(`resonance.goals.trialStatus.${goal.trial.status}`, { defaultValue: goal.trial.status }) })}`}
      </small>
      {goal.has_draft && <small>{t(goal.scope === 'granted' ? 'resonance.goals.draftKept' : 'resonance.goals.draft')}</small>}
      {goal.untrusted && <small className="muted">{t('resonance.goals.untrusted')}</small>}
      {!closed && goal.next_wake_at && (
        <small className="muted">{t('resonance.goals.next', { at: formatDateTime(goal.next_wake_at) })}</small>
      )}
      {goal.last_reason && <small className="muted rs-clip">{t('resonance.goals.reason', { text: goal.last_reason })}</small>}
      {!closed && (
        <div className="pt-inline">
          {actionsOf(goal).map((a) => (
            <button key={a} type="button" className="cx-ghost pt-small" onClick={() => void run(a)}>
              {a === 'approve_scope' && goal.scope === 'granted' ? t('resonance.goals.writeDraft') : t(`resonance.goals.actions.${a}`)}
            </button>
          ))}
          <button
            type="button"
            className="cx-ghost pt-small"
            aria-pressed={mode === 'feedback'}
            onClick={() => setMode(mode === 'feedback' ? null : 'feedback')}
          >
            {t('resonance.goals.actions.feedback')}
          </button>
          <button
            type="button"
            className="cx-ghost pt-small"
            aria-pressed={mode === 'revise'}
            onClick={() => setMode(mode === 'revise' ? null : 'revise')}
          >
            {t('resonance.goals.actions.revise')}
          </button>
        </div>
      )}
      {mode === 'feedback' && (
        <form
          className="pt-inline"
          onSubmit={(e) => {
            e.preventDefault();
            if (note.trim()) void run('feedback', { note: note.trim() });
          }}
        >
          <input
            value={note}
            maxLength={2000}
            placeholder={t('resonance.goals.feedbackPlaceholder')}
            aria-label={t('resonance.goals.feedbackPlaceholder')}
            onChange={(e) => setNote(e.target.value)}
          />
          <button type="submit" className="cx-ghost pt-small" disabled={!note.trim()}>
            {t('resonance.goals.send')}
          </button>
        </form>
      )}
      {mode === 'revise' && (
        <form
          className="rs-form"
          onSubmit={(e) => {
            e.preventDefault();
            const list = criteriaOf(rows);
            if (title.trim() && list.length) void run('revise', { title: title.trim(), criteria: list });
          }}
        >
          <label>
            {t('resonance.goals.titleField')}
            <input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <CriteriaEditor rows={rows} onChange={setRows} />
          <p className="muted">{t('resonance.goals.reviseHint')}</p>
          <button type="submit" className="cx-primary pt-small">
            {t('resonance.goals.save')}
          </button>
        </form>
      )}
      {goal.submissions.length > 0 && (
        <details>
          <summary>{t('resonance.goals.submissions', { n: goal.submissions.length })}</summary>
          <ol className="rs-events">
            {goal.submissions.map((sub) => (
              <li key={sub.id}>
                <time dateTime={sub.created_at}>{formatDateTime(sub.created_at)}</time>{' '}
                {t(`resonance.goals.sources.${sub.source}`, {
                  defaultValue: sub.source,
                })}{' '}
                ·{' '}
                {t(`resonance.goals.subStatus.${sub.status}`, {
                  defaultValue: sub.status,
                })}{' '}
                · #{sub.revision}{' '}
                <button
                  type="button"
                  className="cx-ghost pt-small"
                  aria-pressed={draft?.id === sub.id}
                  onClick={() => void preview(sub.id)}
                >
                  {t('resonance.goals.preview')}
                </button>
                {draft?.id === sub.id && <pre className="rs-draft">{draft.text}</pre>}
              </li>
            ))}
          </ol>
        </details>
      )}
      {goal.events.length > 0 && (
        <details>
          <summary>{t('resonance.goals.history')}</summary>
          <ol className="rs-events">
            {goal.events.map((ev, i) => (
              <li key={`${ev.created_at}-${i}`}>
                <time dateTime={ev.created_at}>{formatDateTime(ev.created_at)}</time> {ev.kind}
                {ev.detail && `: ${ev.detail}`}
              </li>
            ))}
          </ol>
        </details>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}

/** "Người review": another assistant that checks this one's new goals before they count. */
export function ReviewerSection({ slug, candidates }: { slug: string; candidates: { slug: string; name: string }[] }) {
  const { t } = useTranslation();
  const [reviewer, setReviewerState] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    getReviewer(slug)
      .then((r) => live && setReviewerState(r.reviewer))
      .catch((err: unknown) => live && setError(errText(err)));
    return () => {
      live = false;
    };
  }, [slug]);

  async function change(value: string) {
    try {
      const r = await setReviewer(slug, value);
      setReviewerState(r.reviewer);
      setError(null);
    } catch (err) {
      setError(errText(err));
    }
  }

  const others = candidates.filter((c) => c.slug !== slug);
  return (
    <section aria-labelledby="rs-reviewer">
      <h3 id="rs-reviewer">{t('resonance.reviewer.title')}</h3>
      <p className="muted">{t('resonance.reviewer.help')}</p>
      {reviewer !== null && (
        <label className="rs-form">
          {t('resonance.reviewer.field')}
          <select value={reviewer} onChange={(e) => void change(e.target.value)}>
            <option value="">{t('resonance.reviewer.none')}</option>
            {others.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.name}
              </option>
            ))}
            {reviewer && !others.some((c) => c.slug === reviewer) && <option value={reviewer}>{reviewer}</option>}
          </select>
        </label>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

/** "Cách làm đã thử": the method trials of this assistant and what came of them. */
export function MethodSection({ slug, refreshKey }: { slug: string; refreshKey?: string }) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<MethodTrial[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    listMethodLessons(slug)
      .then((r) => live && setRows(r))
      .catch((err: unknown) => live && setError(errText(err)));
    return () => {
      live = false;
    };
  }, [slug, refreshKey]);

  return (
    <section aria-labelledby="rs-methods">
      <h3 id="rs-methods">{t('resonance.methods.title')}</h3>
      <p className="muted">{t('resonance.methods.help')}</p>
      {rows !== null && rows.length === 0 && <p className="muted">{t('resonance.methods.empty')}</p>}
      <ul className="pt-lessons">
        {(rows ?? []).map((m) => (
          <li key={m.id} className="rs-row">
            <span>
              {m.to_label} · #{m.revision}
            </span>
            <span className="rs-badge">
              {t(`resonance.goals.trialStatus.${m.status}`, {
                defaultValue: m.status,
              })}
            </span>
          </li>
        ))}
      </ul>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

/** "Mục tiêu": what the assistant works on in the background, with the owner's buttons. */
export function GoalsSection({ slug, refreshKey }: { slug: string; refreshKey?: string }) {
  const { t } = useTranslation();
  const [goals, setGoals] = useState<Goal[] | null>(null);
  const [creating, setCreating] = useKept(`goal.creating.${slug}`, false);
  const [error, setError] = useKeptNote<string | null>(`goal.creating.${slug}.error`, null);

  const load = useCallback(() => {
    listGoals(slug)
      .then((rows) => {
        setGoals(rows);
        setError(null);
      })
      .catch((err: unknown) => setError(errText(err)));
  }, [slug, setError]);

  useEffect(() => {
    let live = true;
    listGoals(slug)
      .then((rows) => live && setGoals(rows))
      .catch((err: unknown) => live && setError(errText(err)));
    return () => {
      live = false;
    };
  }, [slug, refreshKey, setError]);

  useEffect(() => {
    window.addEventListener(GOALS_CHANGED, load);
    return () => window.removeEventListener(GOALS_CHANGED, load);
  }, [load]);

  return (
    <section aria-labelledby="rs-goals">
      <h3 id="rs-goals">
        <Target aria-hidden="true" />
        {t('resonance.goals.title')}
      </h3>
      <p className="muted">{t('resonance.goals.help')}</p>
      {goals !== null && goals.length === 0 && !creating && <p className="muted">{t('resonance.goals.empty')}</p>}
      <ul className="pt-lessons">
        {(goals ?? []).map((g) => (
          <GoalItem key={`${g.id}-${g.revision}-${g.status}-${g.scope}`} goal={g} onChanged={load} />
        ))}
      </ul>
      {creating ? (
        <GoalForm
          slug={slug}
          onCancel={() => setCreating(false)}
          onDone={() => {
            setCreating(false);
            load();
          }}
        />
      ) : (
        <button type="button" className="cx-ghost pt-small" onClick={() => setCreating(true)}>
          {t('resonance.goals.new')}
        </button>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

/** "Bài học trình bày": proposals made from "Chưa ổn" twice, applied only by the owner. */
export function PresentationSection({ slug, refreshKey }: { slug: string; refreshKey?: string }) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<PresentationLesson[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    listPresentationLessons(slug)
      .then((r) => live && setRows(r))
      .catch((err: unknown) => live && setError(errText(err)));
    return () => {
      live = false;
    };
  }, [slug, refreshKey]);

  async function decide(id: number, action: 'apply' | 'dismiss' | 'revoke') {
    try {
      await decidePresentationLesson(id, action);
      setRows(await listPresentationLessons(slug));
      setError(null);
    } catch (err) {
      setError(errText(err));
    }
  }

  return (
    <section aria-labelledby="rs-lessons">
      <h3 id="rs-lessons">{t('resonance.lessons.title')}</h3>
      <p className="muted">{t('resonance.lessons.help')}</p>
      {rows !== null && rows.length === 0 && <p className="muted">{t('resonance.lessons.empty')}</p>}
      <ul className="pt-lessons">
        {(rows ?? []).map((l) => (
          <li key={l.id}>
            <div className="rs-row">
              <b>
                {t(`resonance.lessons.rule.${l.rule}`, {
                  defaultValue: l.rule,
                })}
              </b>
              <span className="rs-badge">
                {t(`resonance.lessons.status.${l.status}`, {
                  defaultValue: l.status,
                })}
              </span>
            </div>
            {l.text && <p>{l.text}</p>}
            {l.status === 'proposed' && l.evidence.old && (
              <details>
                <summary>
                  {t('resonance.lessons.before')} / {t('resonance.lessons.after')}
                </summary>
                <p className="rs-clip">
                  <b>{t('resonance.lessons.before')}:</b> {l.evidence.old}
                </p>
                {l.evidence.new && l.evidence.new !== l.evidence.old && (
                  <p className="rs-clip">
                    <b>{t('resonance.lessons.after')}:</b> {l.evidence.new}
                  </p>
                )}
              </details>
            )}
            <small className="muted">{formatDateTime(l.created_at)}</small>
            <span className="pt-inline">
              {l.status === 'proposed' && (
                <>
                  <button type="button" className="cx-ghost pt-small" onClick={() => void decide(l.id, 'apply')}>
                    {t('resonance.lessons.apply')}
                  </button>
                  <button type="button" className="cx-ghost pt-small" onClick={() => void decide(l.id, 'dismiss')}>
                    {t('resonance.lessons.dismiss')}
                  </button>
                </>
              )}
              {l.status === 'applied' && (
                <button type="button" className="cx-ghost pt-small" onClick={() => void decide(l.id, 'revoke')}>
                  {t('resonance.lessons.revoke')}
                </button>
              )}
            </span>
          </li>
        ))}
      </ul>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
