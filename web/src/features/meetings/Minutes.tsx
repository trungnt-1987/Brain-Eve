// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Biên bản" (v0.1.30, EVE-173): the paper as it will be written, its template, what the words of the
// meeting do not tell, the files and the note in the Second Brain.
import { FileDown, NotebookText, Pencil, Send } from 'lucide-react';
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ApiError } from '../../api';
import { confirm } from '../../ui/confirm';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import {
  followBoard,
  getMinutes,
  INFO_FIELDS,
  type Meeting,
  type Minutes,
  type MinutesInfo,
  type MinutesPatch,
  minutesUrl,
  type PaperBlock,
  patchMinutes,
  saveNote,
  TEMPLATES,
} from './api';
import { meetingError } from './common';
import { forgetDraft, hasDraft, useDraft } from './drafts';
import { FormBox } from './MemberBox';

const FIELD_MAX = 160;

export interface MinutesDesk {
  minutes: Minutes | null;
  error: string | null;
  busy: boolean;
  /** False when the server refused it. */
  change: (patch: MinutesPatch) => Promise<boolean>;
  /** Write the note, again if there is one. */
  keep: () => Promise<void>;
  /** Take the tasks over from the board. */
  follow: () => Promise<boolean>;
}

/** The minutes, read anew whenever the tab is opened: the draft may have changed since. */
export function useMinutes(meeting: Meeting, open: boolean): MinutesDesk {
  const { t } = useTranslation();
  const { id, status, updated_at: changed } = meeting;
  const wanted = open && (status === 'draft' || status === 'approved');
  const [minutes, setMinutes] = useState<Minutes | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!wanted) return;
    let active = true;
    getMinutes(id)
      .then((next) => {
        if (!active) return;
        setMinutes(next);
        setError(null);
      })
      .catch((err: unknown) => {
        if (active) setError(meetingError(err, t));
      });
    return () => {
      active = false;
    };
  }, [id, wanted, status, changed, t]);

  const run = useCallback(
    async (work: () => Promise<Minutes>) => {
      setBusy(true);
      setError(null);
      try {
        setMinutes(await work());
        return true;
      } catch (err) {
        setError(meetingError(err, t));
        return false;
      } finally {
        setBusy(false);
      }
    },
    [t],
  );
  const change = useCallback((patch: MinutesPatch) => run(() => patchMinutes(id, patch)), [id, run]);
  const keep = useCallback(async () => {
    const ask = () =>
      confirm({
        title: t('meetings.paper.overTitle'),
        body: t('meetings.paper.overText'),
        confirmLabel: t('meetings.paper.over'),
        tone: 'danger',
      });
    await run(async () => {
      try {
        return await saveNote(id);
      } catch (err) {
        if (!(err instanceof ApiError) || err.details.reason !== 'note_changed') throw err;
        return (await ask()) ? await saveNote(id, true) : await getMinutes(id);
      }
    });
  }, [id, run, t]);
  const follow = useCallback(() => run(() => followBoard(id)), [id, run]);
  return { minutes, error, busy, change, keep, follow };
}

export function MinutesBody({ meeting, desk, onSend }: { meeting: Meeting; desk: MinutesDesk; onSend: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [filling, setFilling] = useKept(`meetings.paper.${meeting.id}`, false);
  const { minutes, error, busy } = desk;
  const draft = meeting.status === 'draft';
  const problem = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );
  if (!minutes) return problem || <p className="muted">{t('common.loading')}</p>;
  const { note } = minutes;
  const choice = (
    <div className="mt-field" role="group" aria-label={t('meetings.paper.template')}>
      {!phone && <span>{t('meetings.paper.template')}</span>}
      <div className="chips mt-chips">
        {TEMPLATES.map((template) => (
          <button key={template} type="button" aria-pressed={minutes.template === template} disabled={busy} onClick={() => void desk.change({ template })}>
            {t(`meetings.paper.templates.${template}`)}
          </button>
        ))}
      </div>
    </div>
  );
  const fill = (
    <button type="button" className={phone ? 'btn-link' : 'secondary'} aria-haspopup="dialog" onClick={() => setFilling(true)}>
      <Pencil aria-hidden="true" />
      {t(phone ? 'meetings.paper.fillShort' : 'meetings.paper.fill')}
    </button>
  );
  const kept = note && (
    <p className="mt-kept">
      <NotebookText aria-hidden="true" />
      <span>
        {t(note.stale ? 'meetings.paper.keptOld' : 'meetings.paper.kept')} <Link to={`/brain?note=${encodeURIComponent(note.path)}`}>{t('meetings.paper.open')}</Link>
      </span>
    </p>
  );
  const hint = (
    <>
      {draft && <p className="note-warn">{t('meetings.paper.draft')}</p>}
      {minutes.board > 0 && (
        <div className="note-warn mt-offer">
          <span>{t('meetings.paper.board', { count: minutes.board })}</span>
          <button type="button" className="secondary" disabled={busy} onClick={() => void desk.follow()}>
            {t('meetings.paper.follow')}
          </button>
        </div>
      )}
      {minutes.pdf_gaps && <p className="note-warn">{t('meetings.paper.gaps')}</p>}
    </>
  );
  const box = filling && <InfoBox meeting={meeting} minutes={minutes} desk={desk} onClose={() => setFilling(false)} />;
  if (phone)
    return (
      <div className="mt-main">
        {problem}
        {hint}
        <div className="mt-paper-top">
          {choice}
          {fill}
        </div>
        {kept}
        <Paper blocks={minutes.blocks} template={minutes.template} />
        {box}
      </div>
    );
  return (
    <div className="mt-cols">
      <Paper blocks={minutes.blocks} template={minutes.template} />
      <div className="mt-card mt-side">
        {problem}
        {choice}
        {fill}
        <hr />
        {hint}
        <button type="button" disabled={draft} onClick={onSend}>
          <Send aria-hidden="true" />
          {t('meetings.paper.send')}
        </button>
        <div className="mt-two">
          <Files meeting={meeting} />
        </div>
        <KeepButton meeting={meeting} desk={desk} />
        {kept}
      </div>
      {box}
    </div>
  );
}

/** On a phone what can be done with the paper stands under it. */
export function MinutesFoot({ meeting, desk, onSend }: { meeting: Meeting; desk: MinutesDesk; onSend: () => void }) {
  const { t } = useTranslation();
  if (!desk.minutes) return null;
  return (
    <div className="mt-two">
      <Files meeting={meeting} />
      <button type="button" disabled={meeting.status === 'draft'} onClick={onSend}>
        <Send aria-hidden="true" />
        {t('meetings.paper.sendShort')}
      </button>
    </div>
  );
}

function Files({ meeting }: { meeting: Meeting }) {
  const { t } = useTranslation();
  return (
    <>
      {(['docx', 'pdf'] as const).map((format) => (
        <a key={format} className="secondary" href={minutesUrl(meeting.id, format)} download aria-label={t(`meetings.paper.get.${format}`)}>
          <FileDown aria-hidden="true" />
          {t(`meetings.paper.${format}`)}
        </a>
      ))}
    </>
  );
}

/** What the button for the note does now: write it, write it again, or nothing. */
export const keepLabel = ({ note }: Pick<Minutes, 'note'>): string => (note ? 'meetings.paper.keepAgain' : 'meetings.paper.keep');

function KeepButton({ meeting, desk }: { meeting: Meeting; desk: MinutesDesk }) {
  const { t } = useTranslation();
  if (!desk.minutes) return null;
  return (
    <button type="button" className="secondary" disabled={desk.busy || meeting.status === 'draft'} onClick={() => void desk.keep()}>
      <NotebookText aria-hidden="true" />
      {t(keepLabel(desk.minutes))}
    </button>
  );
}

// -- the paper -----------------------------------------------------------------------------------

function Paper({ blocks, template }: Pick<Minutes, 'blocks' | 'template'>) {
  const { t } = useTranslation();
  return (
    <article className={`mt-paper ${template}`} aria-label={t('meetings.paper.tab')}>
      {blocks.map((block, k) => (
        <Piece key={k} block={block} />
      ))}
    </article>
  );
}

/** Lines under each other; one that starts with "*" is bold. */
const lines = (some: readonly string[]): ReactNode =>
  some.map((line, k) => <div key={k}>{line.startsWith('*') ? <b>{line.slice(1)}</b> : line || '\u00a0'}</div>);

function Piece({ block }: { block: PaperBlock }) {
  switch (block.kind) {
    case 'pair':
    case 'sign':
      return (
        <div className={`mt-pair ${block.kind}`}>
          <div>{lines(block.left)}</div>
          <div>{lines(block.right)}</div>
        </div>
      );
    case 'title':
      return (
        <h2>
          {block.items.map((line, k) => (
            <span key={k}>{line}</span>
          ))}
        </h2>
      );
    case 'fact':
      return (
        <p>
          <b>{block.label}:</b> {block.text}
        </p>
      );
    case 'head':
      return <h3>{block.text}</h3>;
    case 'items':
      return (
        <ul>
          {block.items.map((line, k) => (
            <li key={k}>{line}</li>
          ))}
        </ul>
      );
    case 'table':
      return (
        <table>
          <thead>
            <tr>
              {block.rows[0]?.map((cell) => (
                <th key={cell} scope="col">
                  {cell}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {block.rows.slice(1).map((row, k) => (
              <tr key={k}>
                {row.map((cell, n) => (
                  <td key={n}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      );
    default:
      return <p>{block.text}</p>;
  }
}

function InfoBox({ meeting, minutes, desk, onClose: closed }: { meeting: Meeting; minutes: Minutes; desk: MinutesDesk; onClose: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const key = `meetings.paper.${meeting.id}.info`;
  /** Only what was typed: the rest follows the minutes, which change when the meeting is moved meanwhile. */
  const [typed, setTyped] = useDraft<Partial<MinutesInfo>>(key, {});
  const info = (name: keyof MinutesInfo) => typed[name] ?? minutes.info[name];
  function type(name: keyof MinutesInfo, value: string) {
    const next = { ...typed, [name]: value };
    if (value === minutes.info[name]) next[name] = undefined;
    setTyped(next);
  }
  const onClose = () => {
    forgetDraft(key);
    closed();
  };
  const [failed, setFailed] = useKeptNote(`${key}.failed`, false);
  const names = [...new Set(meeting.attendees.map((a) => a.name))];
  async function save(event: FormEvent) {
    event.preventDefault();
    if (!hasDraft(key) || (await desk.change(typed))) onClose();
    else setFailed(true);
  }
  return (
    <FormBox title={t('meetings.paper.fill')} unsaved={hasDraft(key)} onClose={onClose}>
      <form className={phone ? 'ph-form' : 'mt-form'} onSubmit={(event) => void save(event)}>
        {INFO_FIELDS.map((name) => (
          <label key={name} className="field">
            <span>{t(`meetings.paper.info.${name}`)}</span>
            <input
              maxLength={FIELD_MAX}
              autoComplete="off"
              list={name === 'chair' || name === 'secretary' ? 'mt-names' : undefined}
              placeholder={name === 'number' && minutes.template === 'business' ? minutes.auto : undefined}
              value={info(name)}
              onChange={(e) => type(name, e.target.value)}
            />
          </label>
        ))}
        <datalist id="mt-names">
          {names.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
        {failed && desk.error && (
          <p className="error" role="alert">
            {desk.error}
          </p>
        )}
        <div className="mt-form-end">
          <span className="spacer" />
          <button type="button" className="secondary" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="submit" disabled={desk.busy}>
            {t('meetings.save')}
          </button>
        </div>
      </form>
    </FormBox>
  );
}
