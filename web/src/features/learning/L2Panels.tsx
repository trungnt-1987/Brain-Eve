// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Self-learning level 2 on the Hoạt động tab (v0.0.3 Đợt 5, 5G): the owner's advice on what to
// learn (H9), the Curator (H13) and learning from mistakes (H8). The "Bài học" tab (K5) is at
// the end of this file.
import { Said } from '../../ui/Sheet';
import { confirm } from '../../ui/confirm';
import { Undo2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import {
  getAuto,
  getCurator,
  listLessons,
  revokeLesson,
  runCurator,
  type AutoInfo,
  type CuratorInfo,
  type LearningSettings,
  type LessonRow,
  type LessonWhere,
  type SettingsChange,
} from '../../learningApi';
import { PageNote } from '../../shell/phone/PhoneBar';
import { formatDateTime } from '../../ui/datetime';
import { PhoneChips, PhoneFold, PhoneItem, PhonePickChip, usePart } from '../../ui/phoneKit';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';

const GUIDANCE_LINES = 12;

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

interface Props {
  settings: LearningSettings;
  saving: boolean;
  onChange: (change: SettingsChange) => void;
}

/** "Hướng dẫn cho Eve khi học" (H9): at most 12 lines, checked against injection. The parent
 * keys it on the saved text, so a save starts it again from what the server kept. */
export function GuidanceCard({ settings, saving, onChange }: Props) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [text, setText] = useKept(`learn.guidance:${settings.guidance ?? ''}`, settings.guidance ?? '');
  const count = (from: string) => from.split('\n').filter((l) => l.trim()).length;
  const lines = count(text);
  const saved = count(settings.guidance ?? '');
  const tooMany = lines > GUIDANCE_LINES;
  const card = (
    <section className="lrn-card" aria-labelledby="lrn-guide-title">
      <div className="lrn-card-head">
        <h3 id="lrn-guide-title">{t('learn.l2.guidance')}</h3>
      </div>
      <p className="lrn-meta">{t('learn.l2.guidanceHint', { count: GUIDANCE_LINES })}</p>
      <textarea
        className="lrn-guidance"
        rows={5}
        maxLength={1500}
        value={text}
        aria-labelledby="lrn-guide-title"
        placeholder={t('learn.l2.guidancePlaceholder')}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="lrn-loop-actions">
        <small className={tooMany ? 'lrn-meta lrn-log-error' : 'lrn-meta'}>
          {t('learn.l2.guidanceLines', { count: lines, max: GUIDANCE_LINES })}
        </small>
        <button
          type="button"
          className="btn"
          disabled={saving || tooMany || text === (settings.guidance ?? '')}
          onClick={() => onChange({ guidance: text })}
        >
          {t('learn.l2.save')}
        </button>
      </div>
    </section>
  );
  return phone ? (
    <PhoneFold title={t('learn.l2.guidance')} value={saved > 0 ? t('learn.phone.lines', { count: saved }) : t('learn.phone.empty')}>
      {card}
    </PhoneFold>
  ) : (
    card
  );
}

/** Curator (H13): off by default, every 24 hours; "Chạy ngay" runs it once now. */
export function CuratorCard({ settings, saving, onChange }: Props) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [info, setInfo] = useState<CuratorInfo | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    let active = true;
    getCurator()
      .then((i) => active && setInfo(i))
      .catch(() => active && setInfo(null));
    return () => {
      active = false;
    };
  }, [settings.curator_on]);

  async function runNow() {
    setBusy(true);
    setNote(null);
    try {
      await runCurator();
      setInfo(await getCurator());
      setNote({ ok: true, text: t('learn.l2.curatorDone') });
    } catch (err) {
      setNote({ ok: false, text: t('learn.activity.failed', { message: message(err) }) });
    } finally {
      setBusy(false);
    }
  }

  const last = info?.runs[0];
  const card = (
    <section className="lrn-card" aria-labelledby="lrn-curator-title">
      <div className="lrn-card-head">
        <h3 id="lrn-curator-title">{t('learn.l2.curator')}</h3>
        <div className="lrn-loop-actions">
          <button type="button" className="btn" disabled={busy} onClick={() => void runNow()}>
            {busy ? t('learn.l2.curatorRunning') : t('learn.l2.curatorRun')}
          </button>
        </div>
      </div>
      <label className="lrn-kind">
        <input
          type="checkbox"
          checked={Boolean(settings.curator_on)}
          disabled={saving}
          onChange={(e) => onChange({ curator_on: e.target.checked })}
        />
        <span>{t('learn.l2.curatorOn')}</span>
      </label>
      <p className="lrn-meta">{t('learn.l2.curatorHint')}</p>
      {last && (
        <div className="lrn-curator-last">
          <p className="lrn-meta">
            {t('learn.l2.curatorLast', { when: formatDateTime(last.at) })} ·{' '}
            {t(`learn.activity.runStatus.${last.status}`, { defaultValue: last.status })}
          </p>
          {last.memory && <p className="lrn-meta">{last.memory}</p>}
          {last.issues.length > 0 ? (
            <ul className="lrn-issues">
              {last.issues.map((issue) => (
                <li key={issue}>{issue}</li>
              ))}
            </ul>
          ) : (
            <p className="lrn-meta">{t('learn.l2.curatorNoIssues')}</p>
          )}
        </div>
      )}
      {note && (
        <p className={note.ok ? 'lrn-note' : 'lrn-note lrn-note-bad'} role="status">
          {note.text}
        </p>
      )}
    </section>
  );
  return phone ? (
    <PhoneFold title={t('learn.l2.curator')} value={t(settings.curator_on ? 'learn.phone.yes' : 'learn.phone.no')}>
      {card}
    </PhoneFold>
  ) : (
    card
  );
}

/** "Học từ lỗi" (H8): off by default; what it found goes to Chờ duyệt, never applied alone. */
export function AutoFixCard({ settings, saving, onChange }: Props) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [info, setInfo] = useState<AutoInfo | null>(null);
  useEffect(() => {
    let active = true;
    getAuto()
      .then((i) => active && setInfo(i))
      .catch(() => active && setInfo(null));
    return () => {
      active = false;
    };
  }, [settings.auto_fix]);
  const kinds = (['skill', 'agent', 'workflow'] as const).filter((k) => settings.kinds[k]);
  const card = (
    <section className="lrn-card" aria-labelledby="lrn-auto-title">
      <div className="lrn-card-head">
        <h3 id="lrn-auto-title">{t('learn.l2.auto')}</h3>
      </div>
      <label className="lrn-kind">
        <input
          type="checkbox"
          checked={Boolean(settings.auto_fix)}
          disabled={saving}
          onChange={(e) => onChange({ auto_fix: e.target.checked })}
        />
        <span>{t('learn.l2.autoOn')}</span>
      </label>
      <p className="lrn-meta">{t('learn.l2.autoHint')}</p>
      {settings.auto_fix && kinds.length === 0 && <p className="lrn-meta lrn-log-error">{t('learn.l2.autoNoKinds')}</p>}
      {info && (
        <p className="lrn-meta">
          {t('learn.l2.autoToday', {
            judged: info.judged_today,
            judgedMax: info.caps.judged,
            runs: info.runs_today,
            runsMax: info.caps.runs,
            pending: info.pending,
          })}
        </p>
      )}
      {info && info.runs.length > 0 && (
        <ul className="lrn-issues">
          {info.runs.slice(0, 5).map((run) => (
            <li key={run.id}>
              <strong>{run.target}</strong> · {formatDateTime(run.started_at)} ·{' '}
              {t(`learn.l2.verdicts.${run.verdict || run.state}`, { defaultValue: run.verdict || run.state })}
              {run.proposal_id && (
                <>
                  {' '}
                  · <Link to={`/learning?tab=review&proposal=${run.proposal_id}`}>{t('learn.l2.autoProposal')}</Link>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
  return phone ? (
    <PhoneFold title={t('learn.l2.auto')} value={t(settings.auto_fix ? 'learn.phone.yes' : 'learn.phone.no')}>
      {card}
    </PhoneFold>
  ) : (
    card
  );
}

const WHERES: (LessonWhere | '')[] = ['', 'all', 'dm', 'team', 'project', 'customers'];

/** "Bài học" (K5): every assistant's lessons in chats, teams and with customers. */
export function LessonsTab() {
  const { t } = useTranslation();
  const phone = usePhone();
  const [rows, setRows] = useState<LessonRow[] | null>(null);
  const [where, setWhere] = useState<LessonWhere | ''>('');
  const [agent, setAgent] = useState('');
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    let active = true;
    listLessons({ where: where || undefined })
      .then((r) => active && setRows(r))
      .catch(() => active && setNote({ ok: false, text: t('learn.loadFailed') }));
    return () => {
      active = false;
    };
  }, [where, t]);

  async function revoke(row: LessonRow) {
    if (!(await confirm({ body: t('learn.l2.lessonRevokeConfirm'), tone: 'danger' }))) return;
    try {
      await revokeLesson(row.agent, row.id);
      setRows((all) => (all ?? []).filter((r) => r.id !== row.id));
      setNote({ ok: true, text: t('learn.l2.lessonRevoked') });
    } catch (err) {
      setNote({ ok: false, text: t('learn.activity.failed', { message: message(err) }) });
    }
  }

  const agents = [...new Map((rows ?? []).map((r) => [r.agent, r.agent_name])).entries()];
  const shown = (rows ?? []).filter((r) => !agent || r.agent === agent);
  const { part, more } = usePart(shown);
  if (phone) {
    return (
      <>
        <PageNote text={t('learn.l2.lessonsHint')}>{null}</PageNote>
        {((rows ?? []).length > 0 || where !== '') && (
          <PhoneChips
            label={t('learn.l2.lessonWhere')}
            value={where || 'any'}
            onChange={(w) => setWhere(w === 'any' ? '' : w)}
            chips={WHERES.map((w) => ({ id: w || ('any' as const), label: t(`learn.l2.wheres.${w || 'any'}`) }))}
            lead={
              agents.length > 1 && (
                <PhonePickChip
                  label={t('learn.l2.lessonAgent')}
                  value={agent}
                  plain=""
                  onChange={setAgent}
                  options={[{ value: '', label: t('learn.l2.lessonAll') }, ...agents.map(([value, label]) => ({ value, label }))]}
                />
              )
            }
          />
        )}
        {note && (
          <Said>
            <p className={note.ok ? 'lrn-note' : 'lrn-note lrn-note-bad'} role="status">
              {note.text}
            </p>
          </Said>
        )}
        {rows && shown.length === 0 && <p className="ph-empty">{t('learn.l2.lessonsEmpty')}</p>}
        {part.length > 0 && (
          <ul className="ph-list">
            {part.map((row) => (
              <PhoneItem
                key={row.id}
                className="lrn-lesson"
                title={row.text}
                sub={[
                  row.agent_name,
                  row.team_name || row.project_name || t(`learn.l2.wheres.${row.where}`),
                  t(`learn.l2.sources.${row.source}`, { defaultValue: row.source }),
                ].join(' · ')}
                menu={[
                  { note: `${row.text} (${formatDateTime(row.created_at)})` },
                  { icon: Undo2, label: t('learn.l2.lessonRevoke'), danger: true, onSelect: () => void revoke(row) },
                ]}
                menuName={t('learn.l2.lessons')}
              />
            ))}
          </ul>
        )}
        {more}
      </>
    );
  }
  return (
    <section className="lrn-card" aria-labelledby="lrn-lessons-title">
      <div className="lrn-card-head">
        <h3 id="lrn-lessons-title">{t('learn.l2.lessons')}</h3>
        <span className="lrn-meta">{t('learn.l2.lessonsCount', { count: shown.length })}</span>
      </div>
      <p className="lrn-meta">{t('learn.l2.lessonsHint')}</p>
      <div className="lrn-lesson-filters">
        <label>
          {t('learn.l2.lessonAgent')}{' '}
          <select value={agent} onChange={(e) => setAgent(e.target.value)}>
            <option value="">{t('learn.l2.lessonAll')}</option>
            {agents.map(([slug, name]) => (
              <option key={slug} value={slug}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('learn.l2.lessonWhere')}{' '}
          <select value={where} onChange={(e) => setWhere(e.target.value as LessonWhere | '')}>
            {WHERES.map((w) => (
              <option key={w || 'any'} value={w}>
                {t(`learn.l2.wheres.${w || 'any'}`)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {note && (
        <p className={note.ok ? 'lrn-note' : 'lrn-note lrn-note-bad'} role="status">
          {note.text}
        </p>
      )}
      {rows && shown.length === 0 && <p className="lrn-empty">{t('learn.l2.lessonsEmpty')}</p>}
      {shown.length > 0 && (
        <div className="lrn-log-wrap">
          <table className="lrn-log">
            <thead>
              <tr>
                <th scope="col">{t('learn.l2.lessonAgent')}</th>
                <th scope="col">{t('learn.l2.lessonText')}</th>
                <th scope="col">{t('learn.l2.lessonWhere')}</th>
                <th scope="col">{t('learn.l2.lessonSource')}</th>
                <th scope="col">
                  <span className="visually-hidden">{t('learn.l2.lessonRevoke')}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <tr key={row.id}>
                  <td>
                    <Link to={`/partners?p=${encodeURIComponent(`agent:${row.agent}`)}`}>{row.agent_name}</Link>
                  </td>
                  <td>{row.text}</td>
                  <td>
                    {t(`learn.l2.wheres.${row.where}`)}
                    {(row.team_name || row.project_name) && <small className="lrn-meta"> · {row.team_name || row.project_name}</small>}
                  </td>
                  <td>
                    {t(`learn.l2.sources.${row.source}`, { defaultValue: row.source })}
                    <small className="lrn-meta"> · {formatDateTime(row.created_at)}</small>
                  </td>
                  <td>
                    <button type="button" className="btn" onClick={() => void revoke(row)}>
                      {t('learn.l2.lessonRevoke')}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** "Học về X" straight into wiki/ (v0.1.2): off by default; no review, so the risk is said. */
export function DirectWikiCard({ settings, saving, onChange }: Props) {
  const { t } = useTranslation();
  const phone = usePhone();
  const card = (
    <section className="lrn-card" aria-labelledby="lrn-direct-title">
      <div className="lrn-card-head">
        <h3 id="lrn-direct-title">{t('learn.l2.direct')}</h3>
      </div>
      <label className="lrn-kind">
        <input
          type="checkbox"
          checked={Boolean(settings.wiki_direct)}
          disabled={saving}
          onChange={(e) => onChange({ wiki_direct: e.target.checked })}
        />
        <span>{t('learn.l2.directOn')}</span>
      </label>
      <p className="lrn-meta">{t('learn.l2.directHint')}</p>
      {settings.paused && <p className="lrn-meta">{t('learn.l2.directPaused')}</p>}
    </section>
  );
  return phone ? (
    <PhoneFold title={t('learn.l2.direct')} value={t(settings.wiki_direct ? 'learn.phone.yes' : 'learn.phone.no')}>
      {card}
    </PhoneFold>
  ) : (
    card
  );
}
