// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Cải tiến" a skill (v0.0.3 Đợt 5, 5G H7, like ma_nguon-mau's Improve): examples with known
// answers next to the skill (13 to 40), a text-only run that proposes and composes a better
// version, judged on sealed examples. "Áp dụng" only for "Tốt hơn"; "Hoàn tác" reverts it.
import { confirm } from '../../ui/confirm';
import { FlaskConical, X } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import {
  actOnSkillRun,
  getSkillRuns,
  saveSkillExamples,
  startSkillRun,
  type SkillRun,
  type SkillRunStatus,
} from '../../learningApi';
import { formatDateTime } from '../../ui/datetime';
import { useDialogKeys } from '../learning/dialog';

const POLL_MS = 5000;
const SAMPLE = JSON.stringify(
  [
    { prompt: 'Câu hỏi hay việc cần làm, đủ dữ kiện', expected: 'Kết quả mong muốn' },
    { prompt: 'Một trường hợp khác', expected: { truong: 'giá trị' } },
  ],
  null,
  1,
);

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

function when(seconds: number | null): string {
  return seconds ? formatDateTime(new Date(seconds * 1000).toISOString()) : '';
}

export function ImproveDialog({ slug, name, onClose }: { slug: string; name: string; onClose: () => void }) {
  const { t } = useTranslation();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLButtonElement>(null);
  useDialogKeys(box, first, onClose);
  const [info, setInfo] = useState<SkillRunStatus | null>(null);
  const [examples, setExamples] = useState('');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [version, setVersion] = useState(0);
  const running = info?.runs.some((r) => r.state === 'running') ?? false;

  useEffect(() => {
    let active = true;
    getSkillRuns(slug)
      .then((i) => active && setInfo(i))
      .catch((err: unknown) => active && setNote({ ok: false, text: message(err) }));
    return () => {
      active = false;
    };
  }, [slug, version]);

  useEffect(() => {
    if (!running) return undefined;
    const timer = window.setTimeout(() => setVersion((v) => v + 1), POLL_MS);
    return () => window.clearTimeout(timer);
  }, [running, info]);

  async function act(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    setNote(null);
    try {
      await work();
      setNote({ ok: true, text: done });
      setVersion((v) => v + 1);
    } catch (err) {
      setNote({ ok: false, text: message(err) });
    } finally {
      setBusy(false);
    }
  }

  function saveExamples() {
    let items: unknown;
    try {
      items = JSON.parse(examples);
    } catch {
      setNote({ ok: false, text: t('skills.improve.badJson') });
      return;
    }
    if (!Array.isArray(items)) {
      setNote({ ok: false, text: t('skills.improve.badJson') });
      return;
    }
    void act(() => saveSkillExamples(slug, items as unknown[]), t('skills.improve.saved'));
  }

  async function start() {
    const calls = info && info.examples.ok ? info.examples.estimated_calls : 0;
    if (!(await confirm({ body: t('skills.improve.confirm', { count: calls }) }))) return;
    void act(() => startSkillRun(slug), t('skills.improve.started'));
  }

  function verdict(run: SkillRun): string {
    if (run.state !== 'done') return t(`skills.improve.states.${run.state}`, { defaultValue: run.state });
    return t(`skills.improve.verdicts.${run.verdict ?? 'keep_base'}`, { defaultValue: run.verdict ?? '' });
  }

  return createPortal(
    <div className="key-scrim" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="key-dialog sk-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={titleId}>
            <FlaskConical aria-hidden="true" />
            {t('skills.improve.title', { name })}
          </h2>
          <button type="button" className="icon" ref={first} onClick={onClose} aria-label={t('skills.close')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body sk-dialog-body">
          <p className="muted">{t('skills.improve.hint')}</p>
          {info && info.examples.ok && (
            <p>
              {t('skills.improve.ready', {
                tuning: info.examples.tuning,
                sealed: info.examples.qualification,
                calls: info.examples.estimated_calls,
              })}
            </p>
          )}
          {info && !info.examples.ok && <p className="muted">{t('skills.improve.notReady', { reason: info.examples.reason })}</p>}
          <details>
            <summary>{t('skills.improve.examples')}</summary>
            <p className="muted">{t('skills.improve.examplesHint')}</p>
            <textarea
              className="sk-improve-json"
              rows={8}
              value={examples}
              placeholder={SAMPLE}
              aria-label={t('skills.improve.examples')}
              onChange={(e) => setExamples(e.target.value)}
            />
            <button type="button" className="btn" disabled={busy || !examples.trim()} onClick={saveExamples}>
              {t('skills.improve.saveExamples')}
            </button>
          </details>
          {note && (
            <p className={note.ok ? 'sk-note' : 'sk-note sk-note-bad'} role="status">
              {note.text}
            </p>
          )}
          {info && info.runs.length > 0 && (
            <ul className="sk-improve-runs">
              {info.runs.map((run) => (
                <li key={run.run_id}>
                  <div>
                    <strong>{verdict(run)}</strong> · {when(run.created_at)}
                    {run.outcomes && (
                      <small className="muted">
                        {' '}
                        ·{' '}
                        {t('skills.improve.outcomes', {
                          win: run.outcomes.win,
                          tie: run.outcomes.tie,
                          loss: run.outcomes.loss,
                        })}
                      </small>
                    )}
                    {run.error && <small className="muted"> · {run.error}</small>}
                  </div>
                  <div className="sk-improve-actions">
                    {run.state === 'running' && (
                      <button type="button" className="btn" disabled={busy} onClick={() => void act(() => actOnSkillRun(run.run_id, 'cancel'), t('skills.improve.cancelled'))}>
                        {t('skills.improve.cancel')}
                      </button>
                    )}
                    {run.state === 'done' && run.verdict === 'helped' && !run.applied_at && (
                      <button type="button" className="btn primary" disabled={busy} onClick={() => void act(() => actOnSkillRun(run.run_id, 'apply'), t('skills.improve.applied'))}>
                        {t('skills.improve.apply')}
                      </button>
                    )}
                    {run.applied_at && !run.undone_at && (
                      <button type="button" className="btn" disabled={busy} onClick={() => void act(() => actOnSkillRun(run.run_id, 'undo'), t('skills.improve.undone'))}>
                        {t('skills.improve.undo')}
                      </button>
                    )}
                  </div>
                  {run.chosen_text && run.verdict === 'helped' && (
                    <details>
                      <summary>{t('skills.improve.preview')}</summary>
                      <pre className="sk-improve-text">{run.chosen_text}</pre>
                    </details>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="sk-dialog-foot">
          <button type="button" className="btn primary" disabled={busy || running || !info?.examples.ok} onClick={() => void start()}>
            {running ? t('skills.improve.running') : t('skills.improve.start')}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
