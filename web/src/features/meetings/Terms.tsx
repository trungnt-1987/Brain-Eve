// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Từ điển" (v0.1.30, EVE-170): names and terms Eve has to hear right, for every meeting or for those of
// one project.
import { BookA, Plus, Trash2 } from 'lucide-react';
import { type FormEvent, useEffect, useReducer, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { fold } from '../../notes/search';
import { confirm } from '../../ui/confirm';
import { EmptyState } from '../../ui/EmptyState';
import { usePart } from '../../ui/phoneKit';
import { useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { createTerm, deleteTerm, listTerms, type Term } from './api';
import { meetingError, type Place, PlaceTag } from './common';
import { forgetDraft, hasDraft, useDraft } from './drafts';
import { FormBox } from './MemberBox';

export function Terms({
  projects,
  query,
  adding,
  setAdding,
}: {
  projects: readonly Place[];
  query: string;
  adding: boolean;
  setAdding: (on: boolean) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [terms, setTerms] = useState<readonly Term[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, reload] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    listTerms()
      .then((rows) => {
        if (!active) return;
        setTerms(rows);
        setError(null);
      })
      .catch((err: unknown) => {
        if (active) setError(meetingError(err, t));
      });
    return () => {
      active = false;
    };
  }, [version, t]);

  const wanted = fold(query.trim());
  const rows = (terms ?? []).filter((term) => !wanted || fold([term.word, ...term.heard].join(' ')).includes(wanted));
  const { part, more } = usePart(rows);

  async function remove(term: Term) {
    const agreed = await confirm({
      title: t('meetings.dict.deleteTitle', { word: term.word }),
      body: t('meetings.dict.deleteText'),
      confirmLabel: t('meetings.delete.confirm'),
      tone: 'danger',
    });
    if (!agreed) return;
    try {
      await deleteTerm(term.id);
      reload();
    } catch (err) {
      setError(meetingError(err, t));
    }
  }

  return (
    <>
      <p className="muted mt-intro">{t('meetings.dict.intro')}</p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {terms !== null &&
        rows.length === 0 &&
        (wanted || phone ? (
          <p className="ph-empty mt-none">{wanted ? t('meetings.noMatch') : t('meetings.dict.empty')}</p>
        ) : (
          <EmptyState
            icon={BookA}
            title={t('meetings.dict.empty')}
            action={
              <button type="button" onClick={() => setAdding(true)}>
                <Plus aria-hidden="true" />
                {t('meetings.dict.add')}
              </button>
            }
          />
        ))}
      {rows.length > 0 && (
        <ul className="mt-list">
          {part.map((term) => {
            const label = t('meetings.dict.delete', { word: term.word });
            return (
              <li key={term.id} className="mt-term">
                <span>
                  <b>{term.word}</b>
                  <small>{term.heard.length > 0 ? t('meetings.dict.wrong', { forms: term.heard.join(', ') }) : t('meetings.dict.noWrong')}</small>
                </span>
                {term.project_id === null ? <span className="sbadge">{t('meetings.dict.shared')}</span> : <PlaceTag projectId={term.project_id} projects={projects} />}
                <button type="button" className="ibtn" aria-label={label} title={label} onClick={() => void remove(term)}>
                  <Trash2 aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {more}
      {adding && (
        <TermBox
          projects={projects}
          onClose={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            reload();
          }}
        />
      )}
    </>
  );
}

const KEY = 'meetings.term';

function TermBox({ projects, onClose: closed, onSaved }: { projects: readonly Place[]; onClose: () => void; onSaved: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [word, setWord] = useDraft(`${KEY}.word`, '');
  const [heard, setHeard] = useDraft(`${KEY}.heard`, '');
  const [place, setPlace] = useDraft(`${KEY}.place`, '');
  const [error, setError] = useKeptNote<string | null>(`${KEY}.error`, null);
  const [busy, setBusy] = useState(false);
  const onClose = () => {
    forgetDraft(KEY);
    closed();
  };

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!word.trim() || busy) return;
    const forms = heard
      .split(/[,;\n]/)
      .map((form) => form.trim())
      .filter(Boolean);
    if (forms.length > 10 || forms.some((form) => form.length < 2 || form.length > 80)) {
      setError(t('meetings.errors.heard'));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await createTerm({ word: word.trim(), heard: forms, project_id: place || null });
      forgetDraft(KEY);
      onSaved();
    } catch (err) {
      setError(meetingError(err, t));
      setBusy(false);
    }
  }

  return (
    <FormBox title={t('meetings.dict.add')} unsaved={hasDraft(KEY)} onClose={onClose}>
      <form className={phone ? 'ph-form' : 'mt-form'} onSubmit={(e) => void submit(e)}>
        <label className="field">
          <span>{t('meetings.dict.word')}</span>
          <input required autoFocus maxLength={80} autoComplete="off" value={word} onChange={(e) => setWord(e.target.value)} />
        </label>
        <label className="field">
          <span>{t('meetings.dict.heard')}</span>
          <input maxLength={900} autoComplete="off" value={heard} onChange={(e) => setHeard(e.target.value)} />
          <small className="muted">{t('meetings.dict.heardHint')}</small>
        </label>
        <label className="field">
          <span>{t('meetings.dict.place')}</span>
          <select value={place} onChange={(e) => setPlace(e.target.value)}>
            <option value="">{t('meetings.dict.everywhere')}</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="mt-form-end">
          <span className="spacer" />
          <button type="button" className="secondary" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="submit" disabled={busy || !word.trim()}>
            {t('meetings.save')}
          </button>
        </div>
      </form>
    </FormBox>
  );
}
