// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Gửi biên bản" (v0.1.30, EVE-175): by Zalo, by e-mail or both. The person sees the message and who gets
// it, confirms, and then sees what became of each message; one that failed is sent again alone.
import { Check, CircleCheck, FileText, type LucideIcon, Mail, MessageCircle, RotateCcw, Send, TriangleAlert } from 'lucide-react';
import { type ReactNode, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ApiError } from '../../api';
import { confirm } from '../../ui/confirm';
import { formatDate } from '../../ui/datetime';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { type Channel, CHANNELS, type Delivery, getMinutes, getSend, listMembers, type Meeting, type Member, nameAmong, newKey, type Recipient, sendAgain, sendMinutes, type SendState } from './api';
import { meetingError, type Place } from './common';
import { forgetDraft, useDraft } from './drafts';
import { MemberBox } from './MemberBox';
import { Frame, type Head } from './MeetingParts';

const ICONS: Record<Channel, LucideIcon> = { zalo: MessageCircle, email: Mail };
const REFRESH_MS = 2000;
const MESSAGE_MAX = 2000;

const onItsWay = (d: Delivery) => d.state === 'waiting' || d.state === 'sending';
const bad = (d: Delivery) => d.state === 'failed' || d.state === 'unknown';

export function SendView({ head, meeting, projects, onPaper }: { head: Head; meeting: Meeting; projects: readonly Place[]; onPaper: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const key = `meetings.send.${meeting.id}`;
  const [state, setState] = useState<SendState | null>(null);
  const [file, setFile] = useState('');
  /** Tasks that changed on the board since the approval: the paper has them as they were. */
  const [board, setBoard] = useState(0);
  const [error, setError] = useKeptNote<string | null>(`${key}.error`, null);
  /** null: what can be used is chosen. */
  const [picked, setPicked] = useDraft<readonly Channel[] | null>(`${key}.text.channels`, null);
  /** null: everybody who can be reached and has nothing yet. */
  const [chosen, setChosen] = useDraft<readonly string[] | null>(`${key}.text.people`, null);
  const [subject, setSubject] = useDraft(`${key}.text.subject`, () => t('meetings.send.subjectText', { title: meeting.title }).slice(0, 200));
  const [message, setMessage] = useDraft(`${key}.text.message`, () => t('meetings.send.messageText', { title: meeting.title, when: formatDate(meeting.started_at) }));
  const [from, setFrom] = useDraft(`${key}.text.from`, '');
  /** One press of the button, however often the request has to be repeated. */
  const [press, setPress] = useKept<{ key: string; body: string } | null>(`${key}.press`, null, false);
  const [adding, setAdding] = useKept<string | null>(`${key}.adding`, null);
  const [members, setMembers] = useState<readonly Member[]>([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(
    () =>
      getSend(meeting.id).then((next) => {
        setState(next);
        return next;
      }),
    [meeting.id],
  );
  useEffect(() => {
    let active = true;
    const failed = (err: unknown) => {
      if (active) setError(meetingError(err, t));
    };
    load().catch(failed);
    getMinutes(meeting.id)
      .then((minutes) => {
        if (!active) return;
        setFile(minutes.file_name);
        setBoard(minutes.board);
      })
      .catch(failed);
    listMembers()
      .then((rows) => {
        if (active) setMembers(rows);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [load, meeting.id, setError, t]);
  const moving = state?.sent.some(onItsWay) ?? false;
  useEffect(() => {
    if (!moving) return;
    const timer = window.setInterval(() => void load().catch(() => undefined), REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [moving, load]);

  const frame = { ...head, title: t('meetings.send.title'), badge: undefined, menu: undefined, buttons: undefined, back: { label: t('meetings.send.back'), onClick: onPaper } };
  const problem = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );
  if (!state) return <Frame {...frame}>{problem || <p className="muted">{t('common.loading')}</p>}</Frame>;

  const { recipients, mail, sent } = state;
  const usable: Record<Channel, boolean> = { zalo: state.zalo.some((a) => a.ready), email: mail.length > 0 };
  const channels = CHANNELS.filter((c) => usable[c] && (picked === null || picked.includes(c)));
  const ways = (who: Recipient) => channels.filter((c) => who[c]);
  const got = (who: Recipient, c: Channel) => sent.some((d) => d.member_id === who.member_id && d.channel === c && d.state === 'sent');
  /** It has it, or may have it, or is about to. */
  const had = (who: Recipient, c: Channel) => sent.some((d) => d.member_id === who.member_id && d.channel === c && d.state !== 'failed');
  const wanted = (who: Recipient) => ways(who).length > 0 && (chosen === null ? !ways(who).every((c) => had(who, c)) : chosen.includes(who.member_id));
  const to = recipients.filter(wanted);
  const sender = mail.includes(from) ? from : (mail[0] ?? '');
  const mailing = channels.includes('email');
  const ready = to.length > 0 && !busy && (!mailing || subject.trim() !== '') && message.length <= MESSAGE_MAX;
  const label = channels.length === 0 ? t('meetings.send.noChannel') : to.length === 0 ? t('meetings.send.nobody') : t('meetings.send.to', { count: to.length });
  const person = members.find((m) => m.id === adding);

  /** Do it, then read what became of it; null when that failed. */
  async function run(work: () => Promise<unknown>): Promise<SendState | null> {
    setBusy(true);
    setError(null);
    try {
      await work();
      return await load();
    } catch (err) {
      setError(meetingError(err, t));
      if (err instanceof ApiError && err.details.reason === 'sent_meanwhile') await load().catch(() => undefined);
      return null;
    } finally {
      setBusy(false);
    }
  }

  /** What goes out, by what is sent already: a person gets what is still missing; only someone who has
   * everything and was chosen all the same gets it again. */
  function plan(now: SendState) {
    const has = (who: Recipient, c: Channel) => now.sent.some((d) => d.member_id === who.member_id && d.channel === c && d.state !== 'failed');
    return to.flatMap((who) => {
      const open = ways(who).filter((c) => !has(who, c));
      if (open.length === 0 && chosen === null) return [];
      return [{ who, channels: open.length > 0 ? open : ways(who), twice: open.length === 0 }];
    });
  }

  interface Letters {
    letters: ReturnType<typeof plan>;
    last: number;
  }

  /** What is still to be sent right now: another page may have sent some since this one was opened. */
  async function due(): Promise<Letters> {
    const now = await run(() => Promise.resolve());
    return { letters: now ? plan(now) : [], last: Math.max(0, ...(now?.sent ?? []).map((d) => d.id)) };
  }

  function ask({ letters }: Letters): Promise<boolean> {
    const names = channels.map(
      (c) =>
        `${t(`meetings.send.channels.${c}`)}: ${
          letters
            .filter((one) => one.channels.includes(c))
            .map((one) => nameAmong(one.who, recipients))
            .join(', ') || t('meetings.send.none')
        }`,
    );
    const twice = letters.filter((one) => one.twice).map((one) => nameAmong(one.who, recipients));
    return confirm({
      title: t('meetings.send.askTitle'),
      body: [...names, ...(twice.length > 0 ? [t('meetings.send.twice', { names: twice.join(', ') })] : []), t('meetings.send.askText')].join('\n\n'),
      confirmLabel: t('meetings.send.go'),
    });
  }

  async function submit() {
    let now = await due();
    // While the question was open too: what was agreed to is what goes out.
    for (let agreed = ''; agreed !== JSON.stringify(now); now = await due()) {
      if (now.letters.length === 0 || !(await ask(now))) return;
      agreed = JSON.stringify(now);
    }
    const { letters, last } = now;
    const what = {
      to: letters.map((one) => ({ member_id: one.who.member_id, channels: one.channels })),
      subject: subject.trim(),
      message: message.trim(),
      sender: letters.some((one) => one.channels.includes('email')) ? sender : '',
    };
    const body = JSON.stringify(what);
    // The answer to the same press may have been lost: with its key the server sends nothing twice.
    const mine = press?.body === body ? press : { key: newKey(), body };
    setPress(mine);
    if (!(await run(() => sendMinutes(meeting.id, { key: mine.key, ...what, last })))) return;
    forgetDraft(`${key}.text`);
    setPress(null);
    setPicked(null);
    setChosen(null);
  }

  async function again(asked: readonly Delivery[]) {
    // Another page may have sent them since this one was opened: only what still failed goes again.
    const now = await run(() => Promise.resolve());
    const some = asked.flatMap((d) => {
      const last = now?.sent.filter((one) => (one.member_id === null ? one.id === d.id : one.member_id === d.member_id && one.channel === d.channel)).at(-1);
      return last && bad(last) ? [last] : [];
    });
    if (some.length === 0) return;
    const unsure = some.filter((d) => d.state === 'unknown').map((d) => d.name);
    if (unsure.length > 0) {
      const agreed = await confirm({
        title: t('meetings.send.unsureTitle'),
        body: t('meetings.send.unsureText', { names: [...new Set(unsure)].join(', ') }),
        confirmLabel: t('meetings.send.again'),
      });
      if (!agreed) return;
    }
    await run(() => sendAgain(meeting.id, some.map((d) => d.id)));
  }

  const button = (
    <button type="button" disabled={!ready} onClick={() => void submit()}>
      <Send aria-hidden="true" />
      {label}
    </button>
  );
  return (
    <Frame
      {...frame}
      foot={
        phone ? (
          <>
            {problem}
            <div className="mt-two">{button}</div>
          </>
        ) : undefined
      }
    >
      {!phone && problem}
      {sent.length > 0 && <Sent sent={sent} recipients={recipients} busy={busy} onAgain={(some) => void again(some)} />}
      <div className="mt-blocks">
        <div className="mt-card">
          <div className="mt-field" role="group" aria-label={t('meetings.send.by')}>
            <span>{t('meetings.send.by')}</span>
            <div className="chips mt-chips">
              {CHANNELS.map((c) => {
                const on = channels.includes(c);
                const Icon = on ? Check : ICONS[c];
                return (
                  <button key={c} type="button" aria-pressed={on} disabled={!usable[c]} onClick={() => setPicked(CHANNELS.filter((x) => (x === c ? !on : channels.includes(x))))}>
                    <Icon aria-hidden="true" />
                    {t(`meetings.send.channels.${c}`)}
                  </button>
                );
              })}
            </div>
            {!usable.zalo && (
              <p className="muted small mt-lead">
                {t(state.zalo_error ? 'meetings.send.zaloDown' : 'meetings.send.zaloOff')} <Link to="/channels">{t('meetings.send.openZalo')}</Link>
              </p>
            )}
            {!usable.email && (
              <p className="muted small mt-lead">
                {t('meetings.send.mailOff')} <Link to="/connections">{t('meetings.send.openMail')}</Link>
              </p>
            )}
          </div>
          <div className="mt-field" role="group" aria-label={t('meetings.send.people')}>
            <span>{t('meetings.send.people')}</span>
            {recipients.length === 0 && <p className="muted small">{t('meetings.send.noPeople')}</p>}
            <ul className="mt-to">
              {recipients.map((who) => {
                const can = ways(who);
                const lacks = CHANNELS.filter((c) => channels.includes(c) && !who[c]);
                return (
                  <li key={who.member_id}>
                    <label className="mt-tick">
                      <input
                        type="checkbox"
                        checked={wanted(who)}
                        disabled={can.length === 0}
                        onChange={(e) => {
                          const now = to.map((one) => one.member_id);
                          setChosen(e.target.checked ? [...now, who.member_id] : now.filter((id) => id !== who.member_id));
                        }}
                      />
                      <span>
                        {nameAmong(who, recipients)}
                        <small>
                          {can.map((c) => {
                            const Icon = ICONS[c];
                            return (
                              <span key={c}>
                                <Icon aria-hidden="true" />
                                {t(got(who, c) ? `meetings.send.got.${c}` : `meetings.send.channels.${c}`)}
                              </span>
                            );
                          })}
                          {lacks.map((c) => (
                            <em key={c}>{t(`meetings.send.lacks.${c}`)}</em>
                          ))}
                        </small>
                      </span>
                    </label>
                    {lacks.length > 0 && members.some((m) => m.id === who.member_id) && (
                      <button type="button" className="btn-link" aria-label={t('meetings.send.addTo', { name: who.name })} onClick={() => setAdding(who.member_id)}>
                        {t('meetings.send.add')}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
        <div className="mt-card">
          <h2>{t('meetings.send.preview')}</h2>
          {mailing && mail.length > 1 && (
            <label className="mt-field">
              <span>{t('meetings.send.from')}</span>
              <select value={sender} onChange={(e) => setFrom(e.target.value)}>
                {mail.map((address) => (
                  <option key={address}>{address}</option>
                ))}
              </select>
            </label>
          )}
          {mailing && (
            <label className="mt-field">
              <span>{t('meetings.send.subject')}</span>
              <input maxLength={200} autoComplete="off" value={subject} onChange={(e) => setSubject(e.target.value)} />
            </label>
          )}
          <label className="mt-field">
            <span>{t('meetings.send.message')}</span>
            <textarea rows={5} maxLength={MESSAGE_MAX} value={message} onChange={(e) => setMessage(e.target.value)} />
          </label>
          {board > 0 && <p className="note-warn">{t('meetings.paper.board', { count: board })}</p>}
          <div className="mt-file">
            <FileText aria-hidden="true" />
            <span>
              <b>{file}</b>
              <small>{t('meetings.send.file')}</small>
            </span>
            <button type="button" className="btn-link" onClick={onPaper}>
              {t('meetings.send.open')}
            </button>
          </div>
          {!phone && button}
        </div>
      </div>
      {person && (
        <MemberBox
          member={person}
          projects={projects}
          onClose={() => setAdding(null)}
          onSaved={(next) => {
            setAdding(null);
            setMembers((all) => all.flatMap((m) => (m.id === person.id ? (next ? [next] : []) : [m])));
            void load().catch(() => undefined);
          }}
        />
      )}
    </Frame>
  );
}

/** What became of the messages: the last one to each person by each channel. */
function Sent({ sent, recipients, busy, onAgain }: { sent: readonly Delivery[]; recipients: readonly Recipient[]; busy: boolean; onAgain: (some: readonly Delivery[]) => void }) {
  const { t } = useTranslation();
  const last = new Map<string, Delivery>();
  for (const one of sent) last.set(`${one.member_id ?? `#${one.id}`} ${one.channel}`, one);
  const rows = [...last.values()];
  const failed = rows.filter(bad);
  const arrived = new Set(rows.filter((d) => d.state === 'sent').map((d) => d.member_id ?? `#${d.id}`)).size;
  const called = (d: Delivery) => nameAmong({ name: d.name, role: recipients.find((who) => who.member_id === d.member_id)?.role ?? '' }, recipients);
  const moving = rows.some(onItsWay);
  let title: ReactNode;
  if (moving) title = t('meetings.send.moving', { done: rows.filter((d) => !onItsWay(d)).length, total: rows.length });
  else if (arrived > 0) title = t('meetings.send.done', { count: arrived });
  else title = t('meetings.send.failed');
  const Icon = failed.length > 0 && !moving ? TriangleAlert : CircleCheck;
  return (
    <section className={`mt-card mt-sent${failed.length > 0 ? ' bad' : ''}`} aria-label={t('meetings.send.result')}>
      <div role="status">
        <h2>
          <Icon aria-hidden="true" />
          {title}
        </h2>
      </div>
      <ul>
        {rows.map((d) => {
          const By = ICONS[d.channel];
          return (
            <li key={d.id}>
              <By aria-hidden="true" />
              <span>
                <b>{called(d)}</b>
                <small className={bad(d) ? 'mt-late' : undefined}>
                  {t(`meetings.send.channels.${d.channel}`)}: {t(`meetings.send.states.${d.state}`)}
                  {bad(d) && `. ${t([`meetings.send.reasons.${d.error ?? 'error'}`, 'meetings.send.reasons.error'])}`}
                </small>
              </span>
              {bad(d) && !moving && (
                <button type="button" className="btn-link" disabled={busy} aria-label={t('meetings.send.againTo', { name: called(d), channel: t(`meetings.send.channels.${d.channel}`) })} onClick={() => onAgain([d])}>
                  {t('meetings.send.again')}
                </button>
              )}
            </li>
          );
        })}
      </ul>
      {failed.length > 1 && !moving && (
        <button type="button" className="secondary" disabled={busy} onClick={() => onAgain(failed)}>
          <RotateCcw aria-hidden="true" />
          {t('meetings.send.againAll', { count: failed.length })}
        </button>
      )}
    </section>
  );
}
