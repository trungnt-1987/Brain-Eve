// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Chờ duyệt" (round 11, H4/H5): one card per proposal with why, what changes (coloured
// diff and the full text before/after) and the test result. Chạy thử, then Duyệt (only once
// the test passed) in an Eve One confirm dialog, or Từ chối; an applied one can be undone.
import { CheckCheck, CircleAlert, CircleCheck, FilePen, FileText, Undo2, X } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import {
  actOnProposal,
  createProposal,
  type Proposal,
  type ProposalAction,
} from '../../learningApi';
import { PhoneHead } from '../../shell/phone/PhoneBar';
import { formatDateTime } from '../../ui/datetime';
import { EmptyState } from '../../ui/EmptyState';
import { PhoneItem } from '../../ui/phoneKit';
import { Sheet } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { useDialogKeys } from './dialog';
import { countChanges, parseDiff, type DiffLine } from './diff';

/** The server's one fixed warning of a test report (learning/sandbox.py); shown translated. */
const NO_CASES = 'no evaluation cases in evals/';
export const isPending = (p: Proposal) => p.status === 'draft' || p.status === 'passed' || p.status === 'failed';

function useErrorText() {
  const { t } = useTranslation();
  return (error: unknown) => {
    if (error instanceof ApiError) {
      if (error.status === 409) return t('learning.error.conflict');
      if (error.code === 'invalid_proposal') return t('learning.error.invalid');
      return t('learn.failed', { message: error.message });
    }
    return t('learning.error.generic');
  };
}

function Diff({ lines }: { lines: DiffLine[] }) {
  const { t } = useTranslation();
  if (lines.length === 0) return null;
  return (
    <pre className="lrn-diff">
      {lines.map((line, i) => (
        <span key={i} className={`lrn-diff-${line.kind}`}>
          {line.kind === 'add' && <span className="visually-hidden">{t('learn.review.addLine')}: </span>}
          {line.kind === 'del' && <span className="visually-hidden">{t('learn.review.delLine')}: </span>}
          <span className="lrn-diff-mark" aria-hidden="true">
            {line.kind === 'add' ? '+' : line.kind === 'del' ? '−' : ' '}
          </span>
          {line.text}
          {'\n'}
        </span>
      ))}
    </pre>
  );
}

interface CardProps {
  proposal: Proposal;
  focused: boolean;
  working: ProposalAction | null;
  busy: boolean;
  onAct: (action: ProposalAction) => void;
  onApprove: () => void;
}

function ProposalCard({ proposal, focused, working, busy, onAct, onApprove }: CardProps) {
  const { t } = useTranslation();
  const [full, setFull] = useState(false);
  const lines = useMemo(() => parseDiff(proposal.diff), [proposal.diff]);
  const report = proposal.report;
  const pending = isPending(proposal);
  const hint = `lrn-p-${proposal.id}-hint`;
  const by = proposal.created_by === 'eve-learning' ? t('learn.review.by.eve-learning') : t('learn.review.by.other');
  return (
    <article
      id={`lrn-p-${proposal.id}`}
      className={`lrn-card lrn-proposal${focused ? ' lrn-focus' : ''}`}
      aria-labelledby={`lrn-p-${proposal.id}-title`}
    >
      <header className="lrn-card-head">
        <h3 id={`lrn-p-${proposal.id}-title`}>{proposal.title}</h3>
        <span className={`lrn-badge lrn-badge-${proposal.status}`}>{t(`learn.review.status.${proposal.status}`)}</span>
      </header>
      <p className="lrn-meta">
        {by} · {t('learn.review.created', { when: formatDateTime(proposal.created_at) })}
      </p>
      {proposal.rationale && (
        <section className="lrn-part">
          <h4>{t('learn.review.why')}</h4>
          <p className="lrn-text">{proposal.rationale}</p>
        </section>
      )}
      <section className="lrn-part">
        <h4>{t('learn.review.what')}</h4>
        <p className="lrn-meta lrn-file">
          <FileText aria-hidden="true" />
          <code>{proposal.target_path}</code>
          <span>· {t(`learn.review.confirm.action.${proposal.action}`)}</span>
        </p>
        <Diff lines={lines} />
        <button type="button" className="lrn-link" aria-expanded={full} onClick={() => setFull(!full)}>
          {full ? t('learn.review.hideText') : t('learn.review.fullText')}
        </button>
        {full && (
          <div className="lrn-sides">
            <figure>
              <figcaption>{t('learn.review.before')}</figcaption>
              <pre>{proposal.current_text ?? t('learn.review.none')}</pre>
            </figure>
            <figure>
              <figcaption>{t('learn.review.after')}</figcaption>
              <pre>
                {proposal.action === 'delete'
                  ? t('learn.review.removed')
                  : (proposal.proposed_text ?? t('learn.review.none'))}
              </pre>
            </figure>
          </div>
        )}
      </section>
      <section className="lrn-part">
        <h4>{t('learn.review.result')}</h4>
        {report ? (
          <>
            <p className={report.ok ? 'lrn-pass' : 'lrn-fail'}>
              {t('learn.review.cases', {
                after: report.candidate_passed,
                before: report.baseline_passed,
                total: report.cases,
              })}
            </p>
            <ul className="lrn-checks">
              {report.checks.map((check) => (
                <li key={check.name} className={check.ok ? 'lrn-pass' : 'lrn-fail'}>
                  <span aria-hidden="true">{check.ok ? '✓' : '✗'}</span>
                  <span className="visually-hidden">{check.ok ? t('learn.review.pass') : t('learn.review.fail')}: </span>
                  {t(`learning.check.${check.name}`, { defaultValue: check.name })}
                  {check.detail && (
                    <small> ({t(`learning.checkDetail.${check.name}`, { defaultValue: check.detail })})</small>
                  )}
                </li>
              ))}
            </ul>
            {report.warnings.map((w) => (
              <p key={w} className="lrn-meta">
                {w === NO_CASES ? t('learning.warning.no_cases') : w}
              </p>
            ))}
          </>
        ) : (
          <p className="lrn-meta">{t('learn.review.notTested')}</p>
        )}
      </section>
      {pending && (
        <div className="lrn-actions">
          <button type="button" className="tk-btn secondary" disabled={busy} onClick={() => onAct('test')}>
            {working === 'test' ? t('learn.review.testing') : t('learn.review.test')}
          </button>
          <button
            type="button"
            className="tk-btn"
            disabled={busy || proposal.status !== 'passed'}
            aria-describedby={proposal.status !== 'passed' ? hint : undefined}
            onClick={onApprove}
          >
            {t('learn.review.approve')}
          </button>
          <button type="button" className="tk-btn secondary" disabled={busy} onClick={() => onAct('reject')}>
            {t('learn.review.reject')}
          </button>
          {proposal.status !== 'passed' && (
            <p id={hint} className="lrn-meta">
              {t('learn.review.approveHint')}
            </p>
          )}
        </div>
      )}
      {proposal.status === 'applied' && (
        <div className="lrn-actions">
          <button type="button" className="tk-btn secondary" disabled={busy} onClick={() => onAct('rollback')}>
            {t('learn.review.rollback')}
          </button>
        </div>
      )}
    </article>
  );
}

/** H5: the Eve One confirm dialog, naming the file that changes. No TOTP. */
interface ApproveProps {
  proposal: Proposal;
  onCancel: () => void;
  onConfirm: () => void;
}

function ApproveDialog(props: ApproveProps) {
  const { t } = useTranslation();
  const phone = usePhone();
  if (!phone) return <ApproveBox {...props} />;
  return (
    <Sheet title={t('learn.review.confirm.title', { title: props.proposal.title })} className="fold lrn-ask" onClose={props.onCancel}>
      <div className="sheet-text">
        <p>{t('learn.review.confirm.lead')}</p>
        <ApproveFacts proposal={props.proposal} />
        <p className="lrn-meta">{t('learn.review.confirm.undo')}</p>
      </div>
      <div className="ph-row">
        <button type="button" className="secondary grow" onClick={props.onCancel}>
          {t('learn.review.confirm.cancel')}
        </button>
        <button type="button" className="grow" onClick={props.onConfirm}>
          {t('learn.review.confirm.ok')}
        </button>
      </div>
    </Sheet>
  );
}

function ApproveFacts({ proposal }: { proposal: Proposal }) {
  const { t } = useTranslation();
  const counts = useMemo(() => countChanges(parseDiff(proposal.diff)), [proposal.diff]);
  return (
    <dl className="lrn-facts">
      <div>
        <dt>{t('learn.review.confirm.file')}</dt>
        <dd>
          <code>{proposal.target_path}</code>
        </dd>
      </div>
      <div>
        <dt>{t('learn.review.what')}</dt>
        <dd>
          {t(`learn.review.confirm.action.${proposal.action}`)} ·{' '}
          {t('learn.review.confirm.lines', counts)}
        </dd>
      </div>
    </dl>
  );
}

function ApproveBox({ proposal, onCancel, onConfirm }: ApproveProps) {
  const { t } = useTranslation();
  const box = useRef<HTMLDivElement | null>(null);
  const cancel = useRef<HTMLButtonElement | null>(null);

  // Focus starts on Huỷ, so a stray Enter does not approve.
  useDialogKeys(box, cancel, onCancel);

  return (
    <div className="lrn-modal-wrap">
      <div className="lrn-modal-scrim" aria-hidden="true" onClick={onCancel} />
      <div
        ref={box}
        tabIndex={-1}
        className="lrn-modal panel"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="lrn-approve-title"
        aria-describedby="lrn-approve-lead"
      >
        <h2 id="lrn-approve-title">{t('learn.review.confirm.title', { title: proposal.title })}</h2>
        <p id="lrn-approve-lead">{t('learn.review.confirm.lead')}</p>
        <ApproveFacts proposal={proposal} />
        <p className="lrn-meta">{t('learn.review.confirm.undo')}</p>
        <div className="lrn-modal-actions">
          <button ref={cancel} type="button" className="secondary" onClick={onCancel}>
            {t('learn.review.confirm.cancel')}
          </button>
          <button type="button" onClick={onConfirm}>
            {t('learn.review.confirm.ok')}
          </button>
        </div>
      </div>
    </div>
  );
}

/** The owner's own proposal (kept from v0.0.0, folded away under "Tạo đề xuất thủ công"). */
function ManualForm({
  onCreated,
  open = false,
  onOpen,
  onClose,
}: {
  onCreated: (p: Proposal) => void;
  open?: boolean;
  onOpen?: (open: boolean) => void;
  /** Set on a phone, where the form opens in a sheet. */
  onClose?: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const [form, setForm] = useKept('learn.manual', {
    title: '',
    target_path: 'skills/',
    body: '',
    rationale: '',
    action: 'write' as 'write' | 'delete',
  });
  const [note, setNote] = useKeptNote<{ ok: boolean; text: string } | null>('learn.manual.note', null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      const created = await createProposal({
        title: form.title.trim(),
        rationale: form.rationale.trim(),
        target_path: form.target_path.trim(),
        action: form.action,
        body: form.action === 'write' ? form.body : null,
      });
      setForm({ ...form, title: '', body: '', rationale: '' });
      setNote({ ok: true, text: t('learn.review.outcome.draft') });
      onCreated(created);
    } catch (error) {
      setNote({ ok: false, text: errorText(error) });
    }
  }

  const fields = (
    <form className="lrn-form" onSubmit={(e) => void submit(e)}>
      <label className="tk-field">
        <span>{t('learning.form.title')}</span>
        <input value={form.title} maxLength={200} onChange={(e) => setForm({ ...form, title: e.target.value })} required />
      </label>
      <label className="tk-field">
        <span>{t('learning.form.path')}</span>
        <input
          placeholder="skills/sao-luu.md"
          value={form.target_path}
          onChange={(e) => setForm({ ...form, target_path: e.target.value })}
          required
        />
      </label>
      <label className="tk-field">
        <span>{t('learning.form.action')}</span>
        <select value={form.action} onChange={(e) => setForm({ ...form, action: e.target.value as 'write' | 'delete' })}>
          <option value="write">{t('learning.action.write')}</option>
          <option value="delete">{t('learning.action.delete')}</option>
        </select>
      </label>
      {form.action === 'write' && (
        <label className="tk-field">
          <span>{t('learning.form.body')}</span>
          <textarea rows={6} value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} />
        </label>
      )}
      <label className="tk-field">
        <span>{t('learning.form.rationale')}</span>
        <input value={form.rationale} onChange={(e) => setForm({ ...form, rationale: e.target.value })} />
      </label>
      <div className="lrn-actions">
        <button type="submit" className="tk-btn">
          {t('learning.form.submit')}
        </button>
        {note && (
          <p className={onClose && !note.ok ? 'lrn-note lrn-note-bad' : 'lrn-meta'} role={note.ok ? 'status' : 'alert'}>
            {note.text}
          </p>
        )}
      </div>
    </form>
  );
  if (onClose) {
    return (
      <Sheet title={t('learn.review.manual')} className="fold lrn-write" onClose={onClose}>
        {fields}
      </Sheet>
    );
  }
  return (
    <details className="lrn-manual" open={open} onToggle={(event) => onOpen?.(event.currentTarget.open)}>
      <summary>{t('learn.review.manual')}</summary>
      {fields}
    </details>
  );
}

function ProposalIcon({ status }: { status: Proposal['status'] }) {
  if (status === 'passed' || status === 'applied') return <CircleCheck className="ok" aria-hidden="true" />;
  if (status === 'failed') return <CircleAlert className="err" aria-hidden="true" />;
  if (status === 'rejected') return <X className="quiet" aria-hidden="true" />;
  if (status === 'rolled_back') return <Undo2 className="quiet" aria-hidden="true" />;
  return <FileText aria-hidden="true" />;
}

interface Props {
  proposals: Proposal[];
  /** ?proposal=<id>: scroll to it and mark it (a notice opened it). */
  focus: string | null;
  onChange: (proposal: Proposal) => void;
}

export function ReviewTab({ proposals, focus, onChange }: Props) {
  const { t } = useTranslation();
  const errorText = useErrorText();
  const phone = usePhone();
  const [reading, setReading] = useState<string | null>(focus);
  const [writing, setWriting] = useKept('learn.writing', false);
  const [working, setWorking] = useState<{ id: string; action: ProposalAction } | null>(null);
  const [confirming, setConfirming] = useState<Proposal | null>(null);
  const [note, setNote] = useKeptNote<{ ok: boolean; text: string } | null>('learn.writing.note', null);
  const pending = proposals.filter(isPending);
  const done = proposals.filter((p) => !isPending(p));
  const focusDone = focus !== null && done.some((p) => p.id === focus);
  const cancel = useCallback(() => setConfirming(null), []);

  useEffect(() => {
    if (!focus) return;
    document.getElementById(`lrn-p-${focus}`)?.scrollIntoView?.({ block: 'start' });
  }, [focus]);

  async function act(proposal: Proposal, action: ProposalAction) {
    setWorking({ id: proposal.id, action });
    setNote(null);
    try {
      const next = await actOnProposal(proposal.id, action);
      onChange(next);
      setNote({ ok: next.status !== 'failed', text: t(`learn.review.outcome.${next.status}`) });
    } catch (error) {
      setNote({ ok: false, text: errorText(error) });
    } finally {
      setWorking(null);
    }
  }

  const card = (p: Proposal) => (
    <li key={p.id}>
      <ProposalCard
        proposal={p}
        focused={p.id === focus}
        working={working?.id === p.id ? working.action : null}
        busy={working !== null}
        onAct={(action) => void act(p, action)}
        onApprove={() => setConfirming(p)}
      />
    </li>
  );

  const outcome = note && (
    <p className={note.ok ? 'lrn-note' : 'lrn-note lrn-note-bad'} role="status">
      {note.text}
    </p>
  );
  const asking = confirming && (
    <ApproveDialog
      proposal={confirming}
      onCancel={cancel}
      onConfirm={() => {
        const p = confirming;
        setConfirming(null);
        void act(p, 'approve');
      }}
    />
  );

  if (phone) {
    const read = proposals.find((p) => p.id === reading) ?? null;
    const row = (p: Proposal) => (
      <PhoneItem
        key={p.id}
        mark={<ProposalIcon status={p.status} />}
        title={p.title}
        sub={`${t(`learn.review.status.${p.status}`)} · ${formatDateTime(p.created_at)}`}
        onOpen={() => {
          setNote(null);
          setReading(p.id);
        }}
        go
      />
    );
    return (
      <>
        <PhoneHead menu={[{ icon: FilePen, label: t('learn.review.manual'), onSelect: () => setWriting(true) }]} />
        {!read && outcome}
        {pending.length > 0 ? <ul className="ph-list">{pending.map(row)}</ul> : <p className="ph-empty">{t('learn.review.empty')}</p>}
        {done.length > 0 && (
          <>
            <h2 className="ph-h">{t('learn.review.done', { count: done.length })}</h2>
            <ul className="ph-list">{done.map(row)}</ul>
          </>
        )}
        {read && (
          <Sheet title={read.title} tall className="lrn-read" onClose={() => setReading(null)}>
            {outcome}
            <ProposalCard
              proposal={read}
              focused={false}
              working={working?.id === read.id ? working.action : null}
              busy={working !== null}
              onAct={(action) => void act(read, action)}
              onApprove={() => setConfirming(read)}
            />
          </Sheet>
        )}
        {writing && <ManualForm onCreated={onChange} onClose={() => setWriting(false)} />}
        {asking}
      </>
    );
  }

  return (
    <div className="lrn-review">
      {outcome}
      {pending.length > 0 ? (
        <ul className="lrn-list">{pending.map(card)}</ul>
      ) : (
        <EmptyState icon={CheckCheck} title={t('learn.review.empty')} />
      )}
      {done.length > 0 && (
        <details className="lrn-done" open={focusDone || undefined}>
          <summary>{t('learn.review.done', { count: done.length })}</summary>
          <ul className="lrn-list">{done.map(card)}</ul>
        </details>
      )}
      <ManualForm onCreated={onChange} open={writing} onOpen={setWriting} />
      {asking}
    </div>
  );
}
