// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Auto and Cộng hưởng sections of an assistant on the Cộng sự page (v0.0.3 Q4): its own
// rhythm with the check-backs it set, the goals it works on in the background, and the lessons
// on how it presents. Every switch here is the owner's: no chat line reaches them.
import { CalendarClock, Target, X } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { formatDateTime } from '../../ui/datetime';
import {
  type AutoState,
  cancelCheckback,
  createGoal,
  decidePresentationLesson,
  getAuto,
  type Goal,
  type GoalAction,
  goalCommand,
  listGoals,
  listPresentationLessons,
  type PresentationLesson,
  setAuto,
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
    if (on && !window.confirm(t('resonance.auto.confirm', { cap: state.daily_cap }))) return;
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
              <dd>{t(`resonance.auto.tiers.${state.tier}`, { defaultValue: String(state.tier) })}</dd>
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
              <dd className="muted">{t('resonance.auto.today', { n: state.turns_today, cap: state.daily_cap })}</dd>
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

function GoalForm({ slug, onDone, onCancel }: { slug: string; onDone: () => void; onCancel: () => void }) {
  const { t } = useTranslation();
  const [title, setTitle] = useState('');
  const [criteria, setCriteria] = useState('');
  const [target, setTarget] = useState('');
  const [deadline, setDeadline] = useState('');
  const [budget, setBudget] = useState(6);
  const [allow, setAllow] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const lines = criteria
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!title.trim() || lines.length === 0) return;
    try {
      await createGoal({
        agent: slug,
        title: title.trim(),
        criteria: lines.slice(0, 8),
        target_path: target.trim(),
        deadline: toIso(deadline),
        budget,
        allow_write: allow && Boolean(target.trim()),
      });
      onDone();
    } catch (err) {
      setError(errText(err));
    }
  }

  return (
    <form className="rs-form" onSubmit={(e) => void submit(e)}>
      <label>
        {t('resonance.goals.titleField')}
        <input value={title} maxLength={200} required onChange={(e) => setTitle(e.target.value)} />
      </label>
      <label>
        {t('resonance.goals.criteria')}
        <textarea value={criteria} rows={3} maxLength={2000} required onChange={(e) => setCriteria(e.target.value)} />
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
        <button type="submit" className="cx-primary pt-small" disabled={!title.trim() || lines.length === 0}>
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
  out.push('add_budget', 'cancel');
  return out;
}

function GoalItem({ goal, onChanged }: { goal: Goal; onChanged: () => void }) {
  const { t } = useTranslation();
  const [mode, setMode] = useState<'feedback' | 'revise' | null>(null);
  const [note, setNote] = useState('');
  const [title, setTitle] = useState(goal.title);
  const [criteria, setCriteria] = useState(goal.criteria.join('\n'));
  const [error, setError] = useState<string | null>(null);
  const closed = CLOSED.has(goal.status);

  async function run(action: GoalAction, extra: Partial<Parameters<typeof goalCommand>[1]> = {}) {
    if (action === 'cancel' && !window.confirm(t('resonance.goals.cancelConfirm'))) return;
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

  return (
    <li className="rs-goal">
      <div className="rs-row">
        <b>{goal.title}</b>
        <span className={`rs-badge rs-${goal.status}`}>{t(`resonance.goals.status.${goal.status}`, { defaultValue: goal.status })}</span>
      </div>
      <ul className="rs-criteria">
        {goal.criteria.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ul>
      <small className="muted">
        {t('resonance.goals.progress', { used: goal.calls_used, budget: goal.budget, score: goal.last_score.toFixed(2) })}
        {goal.target_path && (
          <>
            {' · '}
            <Link to={`/brain?note=${encodeURIComponent(goal.target_path)}`}>{goal.target_path}</Link>
            {' · '}
            {t(`resonance.goals.scope.${goal.scope}`, { defaultValue: goal.scope })}
          </>
        )}
        {goal.deadline && ` · ${formatDateTime(goal.deadline)}`}
      </small>
      {goal.has_draft && (
        <small>{t(goal.scope === 'granted' ? 'resonance.goals.draftKept' : 'resonance.goals.draft')}</small>
      )}
      {goal.untrusted && <small className="muted">{t('resonance.goals.untrusted')}</small>}
      {!closed && goal.next_wake_at && <small className="muted">{t('resonance.goals.next', { at: formatDateTime(goal.next_wake_at) })}</small>}
      {goal.last_reason && <small className="muted rs-clip">{t('resonance.goals.reason', { text: goal.last_reason })}</small>}
      {!closed && (
        <div className="pt-inline">
          {actionsOf(goal).map((a) => (
            <button key={a} type="button" className="cx-ghost pt-small" onClick={() => void run(a)}>
              {a === 'approve_scope' && goal.scope === 'granted' ? t('resonance.goals.writeDraft') : t(`resonance.goals.actions.${a}`)}
            </button>
          ))}
          <button type="button" className="cx-ghost pt-small" aria-pressed={mode === 'feedback'} onClick={() => setMode(mode === 'feedback' ? null : 'feedback')}>
            {t('resonance.goals.actions.feedback')}
          </button>
          <button type="button" className="cx-ghost pt-small" aria-pressed={mode === 'revise'} onClick={() => setMode(mode === 'revise' ? null : 'revise')}>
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
            const lines = criteria
              .split('\n')
              .map((l) => l.trim())
              .filter(Boolean)
              .slice(0, 8);
            if (title.trim() && lines.length) void run('revise', { title: title.trim(), criteria: lines });
          }}
        >
          <label>
            {t('resonance.goals.titleField')}
            <input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label>
            {t('resonance.goals.criteria')}
            <textarea value={criteria} rows={3} maxLength={2000} onChange={(e) => setCriteria(e.target.value)} />
          </label>
          <p className="muted">{t('resonance.goals.reviseHint')}</p>
          <button type="submit" className="cx-primary pt-small">
            {t('resonance.goals.save')}
          </button>
        </form>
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

/** "Mục tiêu": what the assistant works on in the background, with the owner's buttons. */
export function GoalsSection({ slug, refreshKey }: { slug: string; refreshKey?: string }) {
  const { t } = useTranslation();
  const [goals, setGoals] = useState<Goal[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    listGoals(slug)
      .then((rows) => {
        setGoals(rows);
        setError(null);
      })
      .catch((err: unknown) => setError(errText(err)));
  }, [slug]);

  useEffect(() => {
    let live = true;
    listGoals(slug)
      .then((rows) => live && setGoals(rows))
      .catch((err: unknown) => live && setError(errText(err)));
    return () => {
      live = false;
    };
  }, [slug, refreshKey]);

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
              <b>{t(`resonance.lessons.rule.${l.rule}`, { defaultValue: l.rule })}</b>
              <span className="rs-badge">{t(`resonance.lessons.status.${l.status}`, { defaultValue: l.status })}</span>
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
