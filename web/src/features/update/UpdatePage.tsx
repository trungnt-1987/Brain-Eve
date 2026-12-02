// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Hệ thống > Cập nhật (M9 PR11a, round 13 U7): the running version, the new version with what it
// brings and what to know before updating, the last check and "Kiểm tra lại", and the notes of
// earlier versions. All of it comes from the host updater's state file (ADR 0013); every text
// from a release note is shown as text. PR11b: "Cập nhật ngay", its progress while Eve restarts,
// "Quay lại bản trước" for 7 days and the history (ApplyParts.tsx).
import { CircleAlert, CircleCheck, CloudDownload, History, Info, RefreshCw, TriangleAlert } from 'lucide-react';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { formatDate, formatDateTime } from '../../ui/datetime';
import { useDisplay } from '../../ui/display';
import { announceUpdate, checkAgain, getUpdate, type Release, type UpdateInfo } from './api';
import { AboutSection } from '../settings/AboutSection';
import { RollbackPanel, RunProgress, UpdateHistory, UpdateNow } from './ApplyParts';
import './i18n';
import './update.css';

/** While a check waits, ask every few seconds, for at most three minutes. */
const POLL_MS = 3000;
const POLL_FOR_MS = 3 * 60 * 1000;
/** A daily check older than this is worth a word. */
const STALE_MS = 48 * 60 * 60 * 1000;
const SHOWN_KINDS = ['features', 'fixes', 'security', 'other'] as const;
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

function Changes({ release, headingLevel }: { release: Release; headingLevel: 3 | 4 }) {
  const { t } = useTranslation();
  const sections = release.sections.filter((s) => s.kind !== 'notes' && s.items.length > 0);
  const Heading = headingLevel === 3 ? 'h3' : 'h4';
  if (sections.length === 0) return <p className="muted">{t('update.news.empty')}</p>;
  const ordered = [...sections].sort(
    (a, b) => SHOWN_KINDS.indexOf(a.kind as (typeof SHOWN_KINDS)[number]) - SHOWN_KINDS.indexOf(b.kind as (typeof SHOWN_KINDS)[number]),
  );
  return (
    <div className="upd-changes">
      {ordered.map((section, index) => (
        <section key={`${section.title}-${index}`} className={`upd-group upd-${section.kind}`}>
          <Heading className="upd-group-title">
            <span className="upd-kind">{t(`update.kind.${section.kind}`)}</span>
            {section.kind === 'other' && <span className="muted"> · {section.title}</span>}
            <span className="upd-count">{section.items.length}</span>
          </Heading>
          <ul className="upd-items">
            {section.items.map((item, i) => (
              <li key={i}>
                <b>{item.title}</b>
                {item.summary && <span className="upd-sum">{item.summary}</span>}
              </li>
            ))}
          </ul>
        </section>
      ))}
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

export function UpdatePage() {
  const { t } = useTranslation();
  useDisplay();
  const id = useId();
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
              <button type="button" className="btn-soft" onClick={() => void load()}>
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

  const { running, newer, earlier } = info;
  const latest = newer[0];
  // Counted from the server's checkout to each tag, so the newest one holds them all.
  const migrations = latest ? latest.migrations : null;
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

  return (
    <div className="page upd-page">
      {!info.installed && (
        <section className="panel upd-callout" aria-labelledby={`${id}-m`}>
          <Info aria-hidden="true" />
          <div>
            <h2 id={`${id}-m`}>{t('update.missing.title')}</h2>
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

      {shown && (
        <RunProgress
          run={run !== null && (!following || run.id === shownRun) ? run : null}
          pending={info.apply.pending}
          offline={offline}
          runningVersion={pageVersion ?? running.version}
        />
      )}

      {/* "Bản đang chạy" and "Kiểm tra bản mới" side by side (owner, M12 02/12); one column on
          a narrow screen. */}
      <div className="upd-pair">
      <section className="panel upd-running" aria-labelledby={`${id}-r`}>
        <div className="upd-head">
          <h2 id={`${id}-r`}>{t('update.running.title')}</h2>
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
        <dl className="upd-facts">
          <div>
            <dt>{t('update.running.version')}</dt>
            <dd>
              v{running.version}
              {running.tag && <span className="muted"> · {t('update.running.release', { tag: running.tag })}</span>}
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
        <h2 id={`${id}-c`}>{t('update.check.title')}</h2>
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
        <div className="upd-actions">
          <button
            type="button"
            className="btn-soft"
            onClick={() => void ask()}
            disabled={asking || waiting || !info.can_check}
            aria-busy={waiting}
          >
            <RefreshCw aria-hidden="true" className={waiting ? 'upd-spin' : undefined} />
            {t('update.check.again')}
          </button>
          <p className={note?.bad ? 'error' : 'muted'} role="status" aria-live="polite">
            {waiting ? t('update.check.waiting') : (note?.text ?? '')}
          </p>
        </div>
      </section>
      </div>

      {latest && (
        <section className="panel upd-news" aria-labelledby={`${id}-n`}>
          <div className="upd-head">
            <h2 id={`${id}-n`}>{t('update.news.title', { version: latest.version })}</h2>
            {latest.date && <span className="muted">{t('update.news.released', { date: releaseDate(latest.date) })}</span>}
          </div>
          {newer.length > 1 && <p className="muted">{t('update.news.more', { count: newer.length - 1 })}</p>}

          <div className="upd-before" role="note" aria-labelledby={`${id}-b`}>
            <h3 id={`${id}-b`}>{t('update.news.before')}</h3>
            <ul>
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
          </div>

          <h3 className="upd-sub">{t('update.news.changes')}</h3>
          <Changes release={latest} headingLevel={4} />
          {newer.slice(1).map((release) => (
            <details key={release.tag} className="upd-release">
              <summary>
                v{release.version}
                {release.date && <span className="muted"> · {releaseDate(release.date)}</span>}
              </summary>
              <Changes release={release} headingLevel={4} />
            </details>
          ))}

          <UpdateNow latest={latest} running={running.version} apply={info.apply} following={following} onAsked={followRun} />
        </section>
      )}

      {info.apply.rollback && <RollbackPanel apply={info.apply} following={following} onAsked={followRun} />}

      {info.apply.installed && <UpdateHistory history={info.apply.history} />}

      <section className="panel upd-earlier" aria-labelledby={`${id}-e`}>
        <h2 id={`${id}-e`}>
          <History aria-hidden="true" />
          {t('update.earlier.title')}
        </h2>
        <p className="muted">{t('update.earlier.lead')}</p>
        {earlier.length === 0 ? (
          <p className="muted">{t('update.earlier.none')}</p>
        ) : (
          earlier.map((release) => (
            <details key={release.tag} className="upd-release">
              <summary>
                v{release.version}
                {release.date && <span className="muted"> · {releaseDate(release.date)}</span>}
                {release.tag === running.tag && <span className="upd-current">{t('update.earlier.current')}</span>}
              </summary>
              <Changes release={release} headingLevel={3} />
            </details>
          ))
        )}
      </section>

      {/* What "Cài đặt > Giới thiệu" showed before M12: licenses, credit, server facts. */}
      <AboutSection />
    </div>
  );
}
