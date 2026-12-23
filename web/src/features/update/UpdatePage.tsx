// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Hệ thống > Cập nhật (M9 PR11a, round 13 U7): the running version, the new version with what it
// brings and what to know before updating, the last check and "Kiểm tra lại", and the notes of
// earlier versions. All of it comes from the host updater's state file (ADR 0013); every text
// from a release note is shown as text. PR11b: "Cập nhật ngay", its progress while Eve restarts,
// "Quay lại bản trước" for 7 days and the history (ApplyParts.tsx).
// v0.0.3 Đợt 1, laid out like the sample's update page: "Kiểm tra bản mới" holds "Kiểm tra lại"
// and "Cập nhật ngay" side by side (A9, no confirm box) and the progress; "Có gì mới" with what
// to know first (K1) is a card of its own; then one timeline of every version (A10) with the day this server moved
// to the one in use (K2), and the run log folded at the foot (K3).
import {
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  CircleDot,
  CloudDownload,
  History,
  Info,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
  Wrench,
} from 'lucide-react';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { formatDate, formatDateTime } from '../../ui/datetime';
import { useDisplay } from '../../ui/display';
import { PageNote } from '../../shell/phone/PhoneBar';
import { PhoneFold, PhoneItem, PhoneWarn } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import { announceUpdate, checkAgain, getUpdate, type HistoryEntry, type Release, type Running, type UpdateInfo } from './api';
import { RollbackPanel, RunProgress, UpdateBlocked, UpdateHistory, UpdateNow } from './ApplyParts';
import './i18n';
import './update.css';

/** While a check waits, ask every few seconds, for at most three minutes. */
const POLL_MS = 3000;
const POLL_FOR_MS = 3 * 60 * 1000;
/** A daily check older than this is worth a word. */
const STALE_MS = 48 * 60 * 60 * 1000;
const SHOWN_KINDS = ['features', 'fixes', 'security', 'notes', 'other'] as const;
const KIND_ICON = { features: Sparkles, fixes: Wrench, security: ShieldCheck, notes: TriangleAlert, other: CircleDot };
/** Versions on one page of the timeline, as in the sample. */
const PAGE_SIZE = 20;
/** "Có gì mới": the newest versions not installed yet, a few lines each, as in the sample. */
const NEWS_RELEASES = 2;
const NEWS_ITEMS = 3;
/** While an update or rollback runs: ask every few seconds, for as long as the service may run. */
const RUN_POLL_MS = 3000;
const RUN_FOR_MS = (2 * 60 + 15) * 60 * 1000;

/** The apply step is working or about to: the page follows it. */
function busy(next: UpdateInfo): boolean {
  return next.apply.pending || next.apply.run?.state === 'running';
}

function releaseDate(date: string | null): string {
  // A calendar day: read at noon UTC so no time zone moves it to the day before.
  return date ? formatDate(`${date}T12:00:00Z`) : '';
}

function ordered(release: Release) {
  const rank = (kind: string) => SHOWN_KINDS.indexOf(kind as (typeof SHOWN_KINDS)[number]);
  return release.sections.filter((s) => s.items.length > 0).sort((a, b) => rank(a.kind) - rank(b.kind));
}

function Changes({ release }: { release: Release }) {
  const { t } = useTranslation();
  const sections = ordered(release);
  if (sections.length === 0) return <p className="muted">{t('update.news.empty')}</p>;
  return (
    <div className="upd-changes">
      {sections.map((section, index) => {
        const Icon = KIND_ICON[section.kind];
        return (
          <section key={`${section.title}-${index}`} className={`upd-group upd-${section.kind}`}>
            <h5 className="upd-group-title">
              <Icon aria-hidden="true" />
              <span className="upd-kind">{t(`update.kind.${section.kind}`)}</span>
              {section.kind === 'other' && <span className="muted"> · {section.title}</span>}
              <span className="sbadge plain">{section.items.length}</span>
            </h5>
            <ul className="upd-items">
              {section.items.map((item, i) => (
                <li key={i}>
                  <b>{item.title}</b>
                  {item.summary && <span className="upd-sum">{item.summary}</span>}
                </li>
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function Notes({ releases }: { releases: Release[] }) {
  const notes = releases.flatMap((r) => r.sections.filter((s) => s.kind === 'notes').flatMap((s) => s.items));
  if (notes.length === 0) return null;
  return (
    <>
      {notes.map((item, i) => (
        <li key={`n-${i}`}>
          <TriangleAlert aria-hidden="true" />
          <span>
            <b>{item.title}</b>
            {item.summary && `${/[.:!?]$/.test(item.title) ? '' : ':'} ${item.summary}`}
          </span>
        </li>
      ))}
    </>
  );
}

/**
 * "Có gì mới": a full width card of its own above "Quay lại bản trước" (owner 12/12/2026), with
 * the first lines of the newest versions not installed yet and what to know before updating
 * (K1). The page shows it only while there is a newer version, so it goes once Eve has updated.
 */
function WhatsNew({ info }: { info: UpdateInfo }) {
  const { t } = useTranslation();
  const id = useId();
  const { newer } = info;
  // Counted from the server's checkout to each tag, so the newest one holds them all.
  const migrations = newer[0]?.migrations ?? null;
  const phone = usePhone();
  const before = (
    <ul>
      <li>
        <Info aria-hidden="true" />
        <span>{t('update.news.safety')}</span>
      </li>
      {migrations !== null && (
        <li>
          <Info aria-hidden="true" />
          <span>
            {migrations > 0 ? t('update.news.migrations', { count: migrations }) : t('update.news.noMigrations')}
          </span>
        </li>
      )}
      <li>
        <Info aria-hidden="true" />
        <span>{t('update.news.downtime')}</span>
      </li>
      {info.more_newer && (
        <li>
          <TriangleAlert aria-hidden="true" />
          <span>{t('update.news.cut', { count: newer.length })}</span>
        </li>
      )}
      <Notes releases={newer} />
    </ul>
  );
  return (
    <section className="panel upd-news" aria-labelledby={`${id}-w`}>
      <h3 id={`${id}-w`}>
        <Sparkles aria-hidden="true" />
        {t('update.news.whatsNew')}
      </h3>
      {newer.slice(0, NEWS_RELEASES).map((release) => {
        const items = ordered(release)
          .filter((s) => s.kind !== 'notes')
          .flatMap((s) => s.items)
          .slice(0, NEWS_ITEMS);
        return (
          <div key={release.tag} className="upd-news-rel">
            <p className="upd-news-ver">
              v{release.version}
              {release.date && <span className="muted"> · {releaseDate(release.date)}</span>}
            </p>
            {items.length > 0 ? (
              <ul className="upd-items">
                {items.map((item, i) => (
                  <li key={i}>{item.title}</li>
                ))}
              </ul>
            ) : (
              <p className="muted">{t('update.news.empty')}</p>
            )}
          </div>
        );
      })}
      {newer.length > NEWS_RELEASES && <p className="muted">{t('update.news.more', { count: newer.length - 1 })}</p>}
      {phone && (
        <PhoneWarn text={t('update.news.before')}>
          <div className="upd-before">{before}</div>
        </PhoneWarn>
      )}
      {!phone && (
        <div className="upd-before" role="note" aria-labelledby={`${id}-b`}>
          <h4 id={`${id}-b`}>{t('update.news.before')}</h4>
          {before}
        </div>
      )}
    </section>
  );
}

/** The release the server runs: by its tag, or by its number when it was built off a tag. */
function inUse(release: Release, running: Running): boolean {
  return running.tag ? release.tag === running.tag : release.version === running.version;
}

/** The last successful run that brought this server to a release (K2). */
function appliedRun(release: Release, history: HistoryEntry[]): HistoryEntry | null {
  const runs = history.filter(
    (h) => h.result === 'success' && (h.target.tag === release.tag || h.target.version === release.version),
  );
  const when = (h: HistoryEntry) => h.finished_at ?? h.requested_at ?? '';
  return runs.reduce<HistoryEntry | null>((best, h) => (best === null || when(h) > when(best) ? h : best), null);
}

/**
 * "Lịch sử phiên bản" (A10): every version on one line, newest first, as in the sample. Since
 * 10/12/2026 (owner) only the line of each version shows; a click on a version opens what it
 * changed, in a box that scrolls when it is long, and the list scrolls too.
 */
function Timeline({ info }: { info: UpdateInfo }) {
  const { t } = useTranslation();
  const id = useId();
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const { running, newer } = info;
  const releases = [...newer, ...info.earlier];
  const newTags = new Set(newer.map((r) => r.tag));
  const pages = Math.max(1, Math.ceil(releases.length / PAGE_SIZE));
  const at = Math.min(page, pages - 1);
  const shown = releases.slice(at * PAGE_SIZE, (at + 1) * PAGE_SIZE);
  return (
    <section className="panel upd-timeline" aria-labelledby={`${id}-t`}>
      <div className="upd-head">
        <h3 id={`${id}-t`}>
          <History aria-hidden="true" />
          {t('update.timeline.title')}
        </h3>
        <span className="upd-tl-head">
          <span>{t('update.timeline.using', { version: running.version })}</span>
          {releases.length > 0 && (
            <span className={`sbadge ${info.available ? 'brand' : 'ok'}`}>
              {info.available ? t('update.timeline.hasNew', { version: newer[0]?.version }) : t('update.timeline.upToDate')}
            </span>
          )}
        </span>
      </div>
      {releases.length === 0 ? (
        <p className="muted">{t('update.timeline.none')}</p>
      ) : (
        <ol className="upd-tl">
          {shown.map((release, index) => {
            const isNew = newTags.has(release.tag);
            const current = !isNew && inUse(release, running);
            const applied = current ? appliedRun(release, info.apply.history) : null;
            const expanded = open === release.tag;
            const detail = `${id}-d${String(at * PAGE_SIZE + index)}`;
            return (
              <li
                key={release.tag}
                className={`upd-tl-item${isNew ? ' new' : ''}${current ? ' cur' : ''}${expanded ? ' open' : ''}`}
              >
                <div className="upd-tl-top">
                  <h4 className="upd-tl-ver">
                    <button
                      type="button"
                      className="upd-tl-toggle"
                      aria-expanded={expanded}
                      aria-controls={detail}
                      onClick={() => setOpen(expanded ? null : release.tag)}
                    >
                      <ChevronRight aria-hidden="true" />v{release.version}
                    </button>
                  </h4>
                  {release.date && <span className="muted">{releaseDate(release.date)}</span>}
                  {isNew && <span className="sbadge brand">{t('update.timeline.new')}</span>}
                  {current && <span className="sbadge ok">{t('update.timeline.current')}</span>}
                </div>
                {applied && (
                  <p className="upd-tl-applied">
                    <CircleCheck aria-hidden="true" />
                    {t(`update.timeline.applied.${applied.action}`, {
                      time: formatDateTime(applied.finished_at ?? applied.requested_at ?? ''),
                    })}
                  </p>
                )}
                {expanded && (
                  <div id={detail} className="upd-tl-detail">
                    <Changes release={release} />
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      )}
      {pages > 1 && (
        <nav className="upd-pager" aria-label={t('update.timeline.pages')}>
          <button type="button" className="secondary" disabled={at === 0} onClick={() => setPage(at - 1)}>
            <ChevronLeft aria-hidden="true" />
            {t('update.timeline.newer')}
          </button>
          <span className="muted">
            {t('update.timeline.range', {
              from: at * PAGE_SIZE + 1,
              to: at * PAGE_SIZE + shown.length,
              total: releases.length,
            })}
          </span>
          <button type="button" className="secondary" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>
            {t('update.timeline.older')}
            <ChevronRight aria-hidden="true" />
          </button>
        </nav>
      )}
    </section>
  );
}

export function UpdatePage() {
  const { t } = useTranslation();
  useDisplay();
  const id = useId();
  const phone = usePhone();
  const [info, setInfo] = useState<UpdateInfo | null>(null);
  /** When ``info`` arrived: the clock a stale check is measured against. */
  const [seenAt, setSeenAt] = useState(0);
  const [failed, setFailed] = useState(false);
  const [asking, setAsking] = useState(false);
  const [note, setNote] = useState<{ text: string; bad?: boolean } | null>(null);
  const [waitingSince, setWaitingSince] = useState<number | null>(null);
  const checkedBefore = useRef<string | null>(null);
  /** An update or rollback is followed: since when, and the id of the run asked for here. */
  const [runSince, setRunSince] = useState<number | null>(null);
  const askedRun = useRef<string | null>(null);
  /** The run this page followed, still shown once it ended. */
  const [shownRun, setShownRun] = useState<string | null>(null);
  /** Eve does not answer while it restarts during an update. */
  const [offline, setOffline] = useState(false);
  /** The version this page was loaded with: after an update, its files are the old ones. */
  const [pageVersion, setPageVersion] = useState<string | null>(null);

  const show = useCallback((next: UpdateInfo) => {
    setPageVersion((first) => first ?? next.running.version);
    setInfo(next);
    setSeenAt(Date.now());
    setFailed(false);
    announceUpdate({
      available: next.available,
      version: next.newer[0]?.version ?? null,
      running: next.running,
    });
  }, []);

  const load = useCallback(
    (background = false): Promise<UpdateInfo | null> =>
      getUpdate(background).then(
        (next) => {
          show(next);
          return next;
        },
        () => {
          setFailed(true);
          return null;
        },
      ),
    [show],
  );

  useEffect(() => {
    let live = true;
    getUpdate().then(
      (first) => {
        if (!live) return;
        show(first);
        // Opened while a check waits (asked from another tab): follow it here too.
        if (first.pending_check) {
          checkedBefore.current = first.checked_at;
          setWaitingSince(Date.now());
        }
        // The same for an update or rollback in progress.
        if (busy(first)) {
          askedRun.current = first.apply.run?.state === 'running' ? first.apply.run.id : null;
          setShownRun(askedRun.current);
          setRunSince(Date.now());
        }
      },
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, [show]);

  // A check was asked for: follow it until the updater writes a newer status.
  useEffect(() => {
    if (waitingSince === null) return;
    const timer = window.setInterval(() => {
      void load(true).then((next) => {
        if (!next) return;
        const moved = next.checked_at !== checkedBefore.current && !next.pending_check;
        if (moved) {
          setWaitingSince(null);
          setNote({ text: t('update.check.done') });
        } else if (Date.now() - waitingSince > POLL_FOR_MS) {
          setWaitingSince(null);
          setNote({ text: t('update.check.slow'), bad: true });
        }
      });
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [waitingSince, load, t]);

  // An update or rollback runs: follow it, also while Eve is down for its restart.
  useEffect(() => {
    if (runSince === null) return;
    const timer = window.setInterval(() => {
      void getUpdate(true).then(
        (next) => {
          show(next);
          setOffline(false);
          const run = next.apply.run;
          if (run && (askedRun.current === null || run.id === askedRun.current)) {
            askedRun.current = run.id;
            setShownRun(run.id);
          }
          const ours = run !== null && run.id === askedRun.current;
          if (!busy(next) && ours && run.state === 'done') {
            setRunSince(null);
          } else if (!busy(next) && !ours && Date.now() - runSince > POLL_FOR_MS) {
            // The request went and no run of it came: the apply step did not take it.
            setRunSince(null);
            setShownRun(null);
            setNote({ text: t('update.run.notTaken'), bad: true });
          } else if (Date.now() - runSince > RUN_FOR_MS) {
            setRunSince(null);
          }
        },
        () => setOffline(true),
      );
    }, RUN_POLL_MS);
    return () => window.clearInterval(timer);
  }, [runSince, show, t]);

  function followRun(ident: string) {
    askedRun.current = ident;
    setShownRun(null);
    setNote(null);
    setRunSince(Date.now());
    void load(true);
  }

  async function ask() {
    setAsking(true);
    setNote(null);
    try {
      checkedBefore.current = info?.checked_at ?? null;
      await checkAgain();
      setWaitingSince(Date.now());
      await load();
    } catch (err) {
      setNote({
        text:
          err instanceof ApiError && err.code === 'rate_limited'
            ? t('update.check.busy')
            : err instanceof ApiError && err.code === 'updater_busy'
              ? t('update.check.full')
              : t('update.check.failed'),
        bad: true,
      });
    } finally {
      setAsking(false);
    }
  }

  if (!info) {
    return (
      <div className="page upd-page">
        <section className="panel">
          {failed ? (
            <>
              <p className="error" role="alert">
                {t('update.loadError')}
              </p>
              <button type="button" className="secondary" onClick={() => void load()}>
                {t('update.retry')}
              </button>
            </>
          ) : (
            <p className="muted" role="status">
              {t('update.loading')}
            </p>
          )}
        </section>
      </div>
    );
  }

  const { running, newer } = info;
  const latest = newer[0];
  const stale = info.checked_at !== null && seenAt - new Date(info.checked_at).getTime() > STALE_MS;
  // Only while this page follows a check: a request the updater never takes must not keep the
  // button off for good (asking again reuses it and follows it once more, review N9).
  const waiting = waitingSince !== null;
  const unknown = t('update.running.unknown');
  const following = runSince !== null;
  const run = info.apply.run;
  // The run followed here, or a last run that needs the owner (it could not put Eve back).
  const shown =
    following ||
    (run !== null && run.id === shownRun) ||
    (run?.state === 'done' && (run.result === 'revert_failed' || run.result === 'interrupted'));

  const progress = shown && (
    <RunProgress
      run={run !== null && (!following || run.id === shownRun) ? run : null}
      pending={info.apply.pending}
      offline={offline}
      runningVersion={pageVersion ?? running.version}
    />
  );
  const checkButton = (
    <button
      type="button"
      className="secondary"
      onClick={() => void ask()}
      disabled={asking || waiting || !info.can_check}
      aria-busy={waiting}
    >
      <RefreshCw aria-hidden="true" className={waiting ? 'upd-spin' : undefined} />
      {t('update.check.again')}
    </button>
  );
  const updateButton = (
    <UpdateNow
      latest={latest ?? null}
      apply={info.apply}
      following={following}
      onAsked={followRun}
      onError={(text) => setNote({ text, bad: true })}
      describedBy={`${id}-why`}
    />
  );
  const said = (
    <p className={`${note?.bad ? 'error' : 'muted'} upd-said`} role="status" aria-live="polite">
      {waiting ? t('update.check.waiting') : (note?.text ?? '')}
    </p>
  );
  if (phone) {
    // Phone (v0.1.29): the state in one row, the two buttons, what is new, then the rest in rows.
    const checked = info.checked_at ? formatDateTime(info.checked_at) : t('update.check.never');
    const fact = (label: string, value: string) => <PhoneItem title={label} right={<span className="ph-val">{value}</span>} />;
    return (
      <div className="page upd-page">
        <PageNote text={t('update.check.lead')}>{null}</PageNote>
        {!info.installed && (
          <PhoneWarn text={t('update.missing.title')}>
            <p>{t('update.missing.body')}</p>
            <p>{t('update.missing.guide')}</p>
          </PhoneWarn>
        )}
        {info.problem && <PhoneWarn text={t('update.missing.unreadable')}>{t('update.missing.unreadable')}</PhoneWarn>}
        {info.check_ok === false && (
          <PhoneWarn text={t('update.phone.checkFailed')}>
            {t(`update.check.error.${info.check_error ?? 'internal'}`, { defaultValue: t('update.check.error.internal') })}
          </PhoneWarn>
        )}
        {stale && !waiting && <PhoneWarn text={t('update.phone.stale')}>{t('update.check.stale')}</PhoneWarn>}
        {info.apply.warnings.map((code) => (
          <PhoneWarn key={code} text={t(`update.apply.warning.${code}`, { defaultValue: '' })}>
            {t(`update.apply.warning.${code}`, { defaultValue: '' })}
          </PhoneWarn>
        ))}
        <ul className="ph-list">
          <PhoneItem
            icon={info.available ? CloudDownload : CircleCheck}
            title={
              info.available
                ? t('update.running.newer', { version: latest?.version })
                : info.latest
                  ? t('update.running.latest')
                  : t('update.running.noInfo')
            }
            sub={`${t('update.timeline.using', { version: running.version })} · ${t('update.phone.checkedAt', { at: checked })}`}
            wrap
          />
        </ul>
        <div className="ph-row upd-buttons">
          {checkButton}
          {updateButton}
        </div>
        {latest && <UpdateBlocked apply={info.apply} following={following} id={`${id}-why`} />}
        {said}
        {progress}
        {latest && <WhatsNew info={info} />}
        <h3 className="ph-h">{t('update.phone.more')}</h3>
        <ul className="ph-list">
          <PhoneFold title={t('update.timeline.title')} value={newer.length + info.earlier.length} tall>
            <Timeline info={info} />
          </PhoneFold>
          {info.apply.installed && (
            <PhoneFold title={t('update.phone.history')} value={info.apply.history.length} tall>
              <UpdateHistory history={info.apply.history} />
            </PhoneFold>
          )}
          {info.apply.rollback && (
            <PhoneFold title={t('update.phone.rollback')}>
              <RollbackPanel apply={info.apply} following={following} onAsked={followRun} />
            </PhoneFold>
          )}
          <PhoneFold title={t('update.phone.details')}>
            <ul className="ph-list">
              {fact(t('update.running.version'), running.tag ?? `v${running.version}`)}
              {fact(t('update.running.commit'), running.commit ?? unknown)}
              {fact(t('update.running.built'), running.built_at ? formatDateTime(running.built_at) : unknown)}
              {fact(t('update.check.last'), checked)}
            </ul>
          </PhoneFold>
        </ul>
      </div>
    );
  }

  return (
    <div className="page upd-page">
      {!info.installed && (
        <section className="panel upd-callout" aria-labelledby={`${id}-m`}>
          <Info aria-hidden="true" />
          <div>
            <h3 id={`${id}-m`}>{t('update.missing.title')}</h3>
            <p>{t('update.missing.body')}</p>
            <p className="muted">{t('update.missing.guide')}</p>
          </div>
        </section>
      )}
      {info.problem && (
        <section className="panel upd-callout bad" role="alert">
          <CircleAlert aria-hidden="true" />
          <p>{t('update.missing.unreadable')}</p>
        </section>
      )}

      {/* "Bản đang chạy" and "Kiểm tra bản mới" side by side (owner, M12 02/12); one column on
          a narrow screen. */}
      <div className="upd-pair">
        <section className="panel upd-running" aria-labelledby={`${id}-r`}>
          <div className="upd-head">
            <h3 id={`${id}-r`}>{t('update.running.title')}</h3>
            {info.installed && !info.problem && (
              <span className={`upd-state${info.available ? ' new' : ''}`}>
                {info.available ? <CloudDownload aria-hidden="true" /> : <CircleCheck aria-hidden="true" />}
                {info.available
                  ? t('update.running.newer', { version: latest?.version })
                  : info.latest
                    ? t('update.running.latest')
                    : t('update.running.noInfo')}
              </span>
            )}
          </div>
          <dl className="upd-facts upd-facts-row">
            <div>
              <dt>{t('update.running.version')}</dt>
              <dd>
                v{running.version}
                {running.tag && <span className="muted upd-tag">{t('update.running.release', { tag: running.tag })}</span>}
              </dd>
            </div>
            <div>
              <dt>{t('update.running.commit')}</dt>
              <dd>{running.commit ? <code>{running.commit}</code> : unknown}</dd>
            </div>
            <div>
              <dt>{t('update.running.built')}</dt>
              <dd>{running.built_at ? formatDateTime(running.built_at) : unknown}</dd>
            </div>
          </dl>
        </section>

        <section className="panel upd-check" aria-labelledby={`${id}-c`}>
          <h3 id={`${id}-c`}>{t('update.check.title')}</h3>
          <p className="muted">{t('update.check.lead')}</p>
          <dl className="upd-facts">
            <div>
              <dt>{t('update.check.last')}</dt>
              <dd>
                {info.checked_at ? formatDateTime(info.checked_at) : t('update.check.never')}
                {info.check_ok === true && (
                  <span className="upd-ok">
                    {' · '}
                    {t('update.check.ok')}
                  </span>
                )}
              </dd>
            </div>
          </dl>
          {info.check_ok === false && (
            <p className="upd-warn" role="alert">
              <TriangleAlert aria-hidden="true" />
              {t(`update.check.error.${info.check_error ?? 'internal'}`, { defaultValue: t('update.check.error.internal') })}
            </p>
          )}
          {stale && !waiting && (
            <p className="upd-warn">
              <TriangleAlert aria-hidden="true" />
              {t('update.check.stale')}
            </p>
          )}
          {info.apply.warnings.map((code) => (
            <p key={code} className="upd-warn">
              <TriangleAlert aria-hidden="true" />
              {t(`update.apply.warning.${code}`, { defaultValue: '' })}
            </p>
          ))}

          <div className="upd-actions upd-buttons">
            {checkButton}
            {updateButton}
          </div>
          {latest && <UpdateBlocked apply={info.apply} following={following} id={`${id}-why`} />}
          {said}

          {progress}
        </section>
      </div>

      {latest && <WhatsNew info={info} />}

      {info.apply.rollback && <RollbackPanel apply={info.apply} following={following} onAsked={followRun} />}

      <Timeline info={info} />

      {info.apply.installed && <UpdateHistory history={info.apply.history} />}
    </div>
  );
}
