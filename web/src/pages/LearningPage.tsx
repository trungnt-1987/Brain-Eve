// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../api';
import {
  actOnProposal,
  createProposal,
  deleteMemory,
  editMemory,
  getStatus,
  listMemories,
  listProposals,
  undoMemory,
  type LearnedMemory,
  type LearningStatus,
  type Proposal,
  type ProposalAction,
} from '../learningApi';

type Tab = 'memories' | 'proposals' | 'status';

const ACTIONS: Record<Proposal['status'], ProposalAction[]> = {
  draft: ['test', 'reject'],
  failed: ['test', 'reject'],
  passed: ['approve', 'test', 'reject'],
  applied: ['rollback'],
  rejected: [],
  rolled_back: [],
};

function errorKey(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 409) return 'learning.error.conflict';
    if (error.code === 'invalid_proposal') return 'learning.error.invalid';
  }
  return 'learning.error.generic';
}

function MemoryCard({ memory, onChanged }: { memory: LearnedMemory; onChanged: (key: string) => void }) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(memory.body ?? '');

  async function run(action: () => Promise<unknown>, done: string) {
    try {
      await action();
      setEditing(false);
      onChanged(done);
    } catch (error) {
      onChanged(errorKey(error));
    }
  }

  return (
    <li className="learn-card">
      <header>
        <strong>{memory.title}</strong>
        <span className={`badge badge-${memory.status}`}>{t(`learning.memoryStatus.${memory.status}`)}</span>
      </header>
      <small>
        {t(`learning.category.${memory.category}`, { defaultValue: memory.category })} ·{' '}
        {t('learning.confidence', { value: Math.round(memory.confidence * 100) })} · {memory.path}
      </small>
      {editing ? (
        <textarea
          aria-label={t('learning.body')}
          value={draft}
          rows={4}
          onChange={(e) => setDraft(e.target.value)}
        />
      ) : (
        <p>{memory.body ?? t('learning.missing')}</p>
      )}
      <div className="actions">
        {editing ? (
          <button
            type="button"
            disabled={!draft.trim()}
            onClick={() =>
              void run(() => editMemory(memory.id, draft, memory.content_hash ?? ''), 'learning.saved')
            }
          >
            {t('learning.save')}
          </button>
        ) : (
          memory.exists && (
            <button type="button" className="secondary" onClick={() => setEditing(true)}>
              {t('learning.edit')}
            </button>
          )
        )}
        {memory.status === 'active' && (
          <button
            type="button"
            className="secondary"
            onClick={() => void run(() => undoMemory(memory.id), 'learning.undone')}
          >
            {t('learning.undo')}
          </button>
        )}
        <button
          type="button"
          className="secondary"
          onClick={() => {
            if (window.confirm(t('learning.confirmDelete', { title: memory.title }))) {
              void run(() => deleteMemory(memory.id), 'learning.deleted');
            }
          }}
        >
          {t('learning.delete')}
        </button>
      </div>
    </li>
  );
}

function ProposalCard({ proposal, onAct }: { proposal: Proposal; onAct: (id: string, a: ProposalAction) => void }) {
  const { t } = useTranslation();
  const report = proposal.report;
  return (
    <li className="learn-card">
      <header>
        <strong>{proposal.title}</strong>
        <span className={`badge badge-${proposal.status}`}>{t(`learning.proposalStatus.${proposal.status}`)}</span>
      </header>
      <small>
        {t(`learning.action.${proposal.action}`)} · {proposal.target_path}
      </small>
      {proposal.rationale && <p>{proposal.rationale}</p>}
      {proposal.diff && <pre className="diff">{proposal.diff}</pre>}
      {report && (
        <div className="report">
          <p>
            {t('learning.report.cases', {
              before: report.baseline_passed,
              after: report.candidate_passed,
              total: report.cases,
            })}
          </p>
          <ul>
            {report.checks.map((check) => (
              <li key={check.name} className={check.ok ? 'ok' : 'fail'}>
                {check.ok ? '✓' : '✗'} {t(`learning.check.${check.name}`, { defaultValue: check.name })}
                {check.detail && <small> ({check.detail})</small>}
              </li>
            ))}
          </ul>
          {report.warnings.map((w) => (
            <p key={w} className="muted">
              {w}
            </p>
          ))}
        </div>
      )}
      <div className="actions">
        {ACTIONS[proposal.status].map((action) => (
          <button
            key={action}
            type="button"
            className={action === 'approve' ? undefined : 'secondary'}
            onClick={() => onAct(proposal.id, action)}
          >
            {t(`learning.do.${action}`)}
          </button>
        ))}
      </div>
    </li>
  );
}

export function LearningPage() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>('memories');
  const [memories, setMemories] = useState<LearnedMemory[]>([]);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [status, setStatus] = useState<LearningStatus | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [form, setForm] = useState({ title: '', target_path: 'skills/', body: '', rationale: '', action: 'write' as 'write' | 'delete' });

  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;
    Promise.all([listMemories(), listProposals(), getStatus()])
      .then(([m, p, s]) => {
        if (!active) return;
        setMemories(m);
        setProposals(p);
        setStatus(s);
      })
      .catch(() => {
        if (active) setMessage(t('learning.error.load'));
      });
    return () => {
      active = false;
    };
  }, [t, version]);

  function changed(key: string) {
    setMessage(t(key));
    setVersion((v) => v + 1);
  }

  async function act(id: string, action: ProposalAction) {
    if (action === 'approve' && !window.confirm(t('learning.confirmApprove'))) return;
    try {
      const result = await actOnProposal(id, action);
      changed(`learning.proposalStatus.${result.status}`);
    } catch (error) {
      changed(errorKey(error));
    }
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    try {
      await createProposal({
        title: form.title.trim(),
        rationale: form.rationale.trim(),
        target_path: form.target_path.trim(),
        action: form.action,
        body: form.action === 'write' ? form.body : null,
      });
      setForm({ ...form, title: '', body: '', rationale: '' });
      changed('learning.created');
    } catch (error) {
      changed(errorKey(error));
    }
  }

  return (
    <section className="learning">
      <nav className="tabs">
        {(['memories', 'proposals', 'status'] as Tab[]).map((name) => (
          <button key={name} type="button" aria-pressed={tab === name} onClick={() => setTab(name)}>
            {t(`learning.tab.${name}`)}
          </button>
        ))}
      </nav>
      {message && <p role="status">{message}</p>}

      {tab === 'memories' && (
        <>
          <p className="muted">{t('learning.memoriesHelp')}</p>
          <ul className="learn-list">
            {memories.map((m) => (
              <MemoryCard key={`${m.id}-${m.content_hash ?? ''}`} memory={m} onChanged={changed} />
            ))}
            {memories.length === 0 && <li>{t('learning.noMemories')}</li>}
          </ul>
        </>
      )}

      {tab === 'proposals' && (
        <>
          <form className="learn-form" onSubmit={(e) => void submit(e)}>
            <input
              aria-label={t('learning.form.title')}
              placeholder={t('learning.form.title')}
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              required
            />
            <input
              aria-label={t('learning.form.path')}
              placeholder="skills/sao-luu.md"
              value={form.target_path}
              onChange={(e) => setForm({ ...form, target_path: e.target.value })}
              required
            />
            <select
              aria-label={t('learning.form.action')}
              value={form.action}
              onChange={(e) => setForm({ ...form, action: e.target.value as 'write' | 'delete' })}
            >
              <option value="write">{t('learning.action.write')}</option>
              <option value="delete">{t('learning.action.delete')}</option>
            </select>
            {form.action === 'write' && (
              <textarea
                aria-label={t('learning.form.body')}
                placeholder={t('learning.form.body')}
                rows={6}
                value={form.body}
                onChange={(e) => setForm({ ...form, body: e.target.value })}
              />
            )}
            <input
              aria-label={t('learning.form.rationale')}
              placeholder={t('learning.form.rationale')}
              value={form.rationale}
              onChange={(e) => setForm({ ...form, rationale: e.target.value })}
            />
            <button type="submit">{t('learning.form.submit')}</button>
          </form>
          <ul className="learn-list">
            {proposals.map((p) => (
              <ProposalCard key={`${p.id}-${p.status}`} proposal={p} onAct={(id, a) => void act(id, a)} />
            ))}
            {proposals.length === 0 && <li>{t('learning.noProposals')}</li>}
          </ul>
        </>
      )}

      {tab === 'status' && status && (
        <dl className="learn-status">
          <dt>{t('learning.status.enabled')}</dt>
          <dd>{status.enabled ? t('learning.yes') : t('learning.no')}</dd>
          <dt>{t('learning.status.level')}</dt>
          <dd>{status.level}</dd>
          <dt>{t('learning.status.vault')}</dt>
          <dd>{status.vault_is_git ? t('learning.yes') : t('learning.status.noGit')}</dd>
          <dt>{t('learning.status.engine')}</dt>
          <dd>{status.engine ?? t('learning.status.sameEngine')}</dd>
          <dt>{t('learning.status.idle')}</dt>
          <dd>{status.idle_minutes}</dd>
          <dt>{t('learning.status.counts')}</dt>
          <dd>
            {t('learning.status.countsValue', { memories: status.memories, runs: status.runs })}
          </dd>
          <dt>harness2</dt>
          <dd>{status.harness2.note}</dd>
        </dl>
      )}
    </section>
  );
}
