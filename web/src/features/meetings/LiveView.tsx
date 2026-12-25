// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The meeting while it is recorded in this tab (v0.1.30): the time, how loud it is, three marks, pause
// and end. The recording itself lives in ``live.ts`` and goes on when this page is left.
import { ArrowLeft, Mic, Pause, Square, TriangleAlert, WifiOff, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';

import { PhoneHead } from '../../shell/phone/PhoneBar';
import { confirm } from '../../ui/confirm';
import { usePhone } from '../../ui/usePhone';
import { MARKS, type Meeting } from './api';
import { clock, MARK_ICONS, meetingError, type Place, PlaceTag } from './common';
import { addMark, drop, finishLive, goOn, type Live, loudness, pauseLive, removeMark, resumeLive } from './live';
import { forgetAll } from './pieces';
import { askToDrop, UnsentCard } from './Unsent';

const BARS = 38;
const BEAT_MS = 110;

/** The last seconds of sound as bars, newest at the right. */
function Wave({ on }: { on: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!on) return;
    const levels = Array.from({ length: BARS }, () => 0);
    const timer = window.setInterval(() => {
      levels.shift();
      levels.push(loudness());
      const bars = box.current?.children ?? [];
      for (let i = 0; i < bars.length; i++) (bars[i] as HTMLElement).style.setProperty('--h', (levels[i] ?? 0).toFixed(2));
    }, BEAT_MS);
    return () => window.clearInterval(timer);
  }, [on]);
  return (
    <div className={`mt-wave${on ? '' : ' off'}`} ref={box} aria-hidden="true">
      {Array.from({ length: BARS }, (_, i) => (
        <i key={i} />
      ))}
    </div>
  );
}

export function LiveView({
  meeting,
  live,
  projects,
  onFinished,
}: {
  meeting: Meeting;
  live: Live;
  projects: readonly Place[];
  onFinished: (meeting: Meeting) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const { phase, problem, offline, unsent } = live;
  /** What was not sent stays in the browser until the person removed it. */
  const [dropped, setDropped] = useState(false);
  const left = dropped ? null : unsent;
  const gone = problem === 'gone';
  const running = phase === 'recording';

  async function end() {
    const agreed = await confirm({
      title: t('meetings.rec.endTitle'),
      body: t('meetings.rec.endText', { time: clock(live.ms) }),
      confirmLabel: t('meetings.rec.endConfirm'),
    });
    if (!agreed) return;
    const done = await finishLive();
    if (done) onFinished(done);
  }

  function go() {
    if (phase === 'paused') resumeLive();
    else
      goOn()
        .then(() => setError(null))
        .catch((err: unknown) => setError(meetingError(err, t)));
  }

  async function leave() {
    if (left) {
      if (!(await askToDrop(t, left.ms))) return;
      await forgetAll(meeting.id);
    }
    drop();
    void navigate('/meetings', { replace: true });
  }

  const marks = (
    <div className="mt-marks">
      {MARKS.map((kind) => {
        const Icon = MARK_ICONS[kind];
        return (
          <button key={kind} type="button" className="secondary" disabled={!running && phase !== 'paused'} onClick={() => addMark(kind)}>
            <Icon aria-hidden="true" />
            {t(`meetings.marks.${kind}`)}
          </button>
        );
      })}
    </div>
  );
  const actions = gone ? (
    <div className="mt-two">
      <button
        type="button"
        className="mt-big"
        onClick={() => void leave()}
      >
        {t('meetings.back')}
      </button>
    </div>
  ) : (
    <div className="mt-two">
      {running ? (
        <button type="button" className="secondary mt-big" onClick={pauseLive}>
          <Pause aria-hidden="true" />
          {t('meetings.rec.pause')}
        </button>
      ) : (
        <button type="button" className="secondary mt-big" disabled={phase === 'finishing' || phase === 'starting'} onClick={go}>
          <Mic aria-hidden="true" />
          {t('meetings.rec.resume')}
        </button>
      )}
      <button type="button" className="btn-danger mt-big" disabled={phase === 'finishing'} onClick={() => void end()}>
        <Square aria-hidden="true" />
        {t('meetings.rec.end')}
      </button>
    </div>
  );
  const notes = (
    <div className="mt-notes" role="status">
      {gone && <Note text={t('meetings.rec.goneElsewhere')} />}
      {left && (
        <UnsentCard
          unsent={left}
          onDrop={() => {
            setDropped(true);
            void forgetAll(meeting.id);
          }}
        />
      )}
      {problem === 'mic' && <Note text={t(phase === 'interrupted' ? 'meetings.rec.lost' : 'meetings.rec.silent')} />}
      {problem === 'full' && <Note text={t('meetings.rec.full')} />}
      {offline && !gone && (
        <Note icon={WifiOff} text={t(running ? 'meetings.rec.offline' : 'meetings.rec.offlineEnd', { count: live.waiting })} />
      )}
      {error && <Note text={error} />}
    </div>
  );
  const center = (
    <div className="mt-rec">
      {!phone && (
        <div>
          <h2>{meeting.title}</h2>
          <PlaceTag projectId={meeting.project_id} projects={projects} />
        </div>
      )}
      <span className={`mt-live${running ? '' : ' off'}`} role="status">
        <i aria-hidden="true" />
        {t(`meetings.rec.${phase}`)}
      </span>
      <div className="mt-timer" role="timer">
        {clock(live.ms)}
      </div>
      <Wave on={running} />
      {notes}
      {!phone && marks}
      {!phone && actions}
      <p className="muted small">
        {phone ? t('meetings.rec.phone') : live.mic && t('meetings.rec.mic_name', { name: live.mic })} {t('meetings.rec.saved')}
      </p>
    </div>
  );
  const marked = (
    <div className="mt-card">
      <h2>{t('meetings.rec.markTitle')}</h2>
      {live.marks.length > 0 ? (
        <ul className="mt-marked">
          {[...live.marks].reverse().map((mark) => {
            const Icon = MARK_ICONS[mark.kind];
            const kind = t(`meetings.marks.${mark.kind}`);
            return (
              <li key={`${mark.kind}${mark.at_ms}`}>
                <Icon aria-hidden="true" />
                <span>{kind}</span>
                <time>{clock(mark.at_ms)}</time>
                {!gone && phase !== 'finishing' && (
                  <button
                    type="button"
                    className="ibtn"
                    aria-label={t('meetings.rec.unmark', { kind, time: clock(mark.at_ms) })}
                    onClick={() => removeMark(mark)}
                  >
                    <X aria-hidden="true" />
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="muted small">{t('meetings.rec.markHint')}</p>
      )}
    </div>
  );

  if (phone)
    return (
      <section className="mt-ph">
        <PhoneHead
          title={meeting.title}
          sub={<PlaceTag projectId={meeting.project_id} projects={projects} />}
          back={{ label: t('meetings.back'), onClick: () => void navigate('/meetings') }}
          bell={false}
          full
          noHelp
        />
        <div className="mt-scroll mt-pad">
          {center}
          {marked}
        </div>
        <footer className="mt-foot">
          {!gone && marks}
          {actions}
        </footer>
      </section>
    );
  return (
    <section className="page mt-page">
      <header className="mt-head">
        <Link to="/meetings" className="ibtn" aria-label={t('meetings.back')} title={t('meetings.back')}>
          <ArrowLeft aria-hidden="true" />
        </Link>
      </header>
      <div className="mt-cols">
        <div className="mt-card">{center}</div>
        {marked}
      </div>
    </section>
  );
}

function Note({ text, icon: Icon = TriangleAlert }: { text: string; icon?: typeof TriangleAlert }) {
  return (
    <p className="mt-warn">
      <Icon aria-hidden="true" />
      <span>{text}</span>
    </p>
  );
}
