// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Plays the recording of a meeting (v0.1.30). One row: play, the time, where it is with the marks on the
// line, how long it takes and the speed.
import { Pause, Play } from 'lucide-react';
import { type Ref, useImperativeHandle, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { Mark } from './api';
import { shortClock } from './common';

const SPEEDS = [1, 1.25, 1.5, 2] as const;

export interface PlayerHandle {
  /** Play from here. */
  playAt: (ms: number) => void;
}

export function Player({
  src,
  length,
  marks,
  onTime,
  ref,
}: {
  src: string;
  length: number;
  marks: readonly Mark[];
  /** Told where the sound is, several times a second. */
  onTime?: (ms: number) => void;
  ref?: Ref<PlayerHandle>;
}) {
  const { t, i18n } = useTranslation();
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [at, setAt] = useState(0);
  const [speed, setSpeed] = useState(0);
  const [broken, setBroken] = useState(false);

  function play() {
    // Refused (no sound yet, page not touched): the button simply stays on "play".
    audio.current?.play().catch(() => undefined);
  }
  function moved(ms: number) {
    setAt(ms);
    onTime?.(ms);
  }
  function seek(ms: number) {
    moved(ms);
    if (audio.current) audio.current.currentTime = ms / 1000;
  }
  useImperativeHandle(ref, () => ({
    playAt: (ms) => {
      seek(ms);
      play();
    },
  }));
  const rate = SPEEDS[speed] ?? 1;
  const shownRate = `${rate.toLocaleString(i18n.language)}×`;

  return (
    <div className="mt-player">
      <audio
        ref={audio}
        src={src}
        preload="metadata"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onTimeUpdate={(e) => moved(e.currentTarget.currentTime * 1000)}
        onLoadedMetadata={() => setBroken(false)}
        onError={() => setBroken(true)}
      />
      <button
        type="button"
        className="mt-play"
        aria-label={t(playing ? 'meetings.saved.pause' : 'meetings.saved.play')}
        onClick={() => (playing ? audio.current?.pause() : play())}
      >
        {playing ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}
      </button>
      <time>{shortClock(at)}</time>
      <div className="mt-track">
        <input
          type="range"
          min={0}
          max={length}
          step={1000}
          value={Math.min(at, length)}
          aria-label={t('meetings.saved.seek')}
          aria-valuetext={shortClock(at)}
          onChange={(e) => seek(Number(e.target.value))}
        />
        {marks.map((m) => (
          <i key={`${m.kind}${m.at_ms}`} aria-hidden="true" style={{ left: `${Math.min(100, (m.at_ms / Math.max(1, length)) * 100)}%` }} />
        ))}
      </div>
      <time>{shortClock(length)}</time>
      <button
        type="button"
        className="secondary mt-speed"
        aria-label={t('meetings.saved.speed', { speed: shownRate })}
        onClick={() => {
          const next = (speed + 1) % SPEEDS.length;
          setSpeed(next);
          if (audio.current) audio.current.playbackRate = SPEEDS[next] ?? 1;
        }}
      >
        {shownRate}
      </button>
      {broken && (
        <p className="error" role="alert">
          {t('meetings.saved.broken')}
        </p>
      )}
    </div>
  );
}
