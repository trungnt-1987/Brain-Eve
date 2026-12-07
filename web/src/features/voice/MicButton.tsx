// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The microphone of the chat box (v0.0.3 Đợt 5, 5E): press to record, press again to turn the
// recording into words in the box (they are not sent by themselves: they can be read and fixed
// first). At most five minutes; the recording stays in this tab's memory until the words are
// back, then it is dropped. Browsers allow the microphone only on HTTPS pages and localhost.
import { Loader2, Mic, Square, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { getVoice, transcribe } from './voiceApi';
import './i18n';
import './voice.css';

const TYPES = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/webm', 'audio/mp4'];
const ERRORS = new Set(['voice_unavailable', 'audio_rejected', 'rate_limited', 'payload_too_large']);

type Phase = 'idle' | 'recording' | 'working';

function clock(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${s.toString().padStart(2, '0')}`;
}

export function micAvailable(): boolean {
  return (
    typeof navigator !== 'undefined' &&
    Boolean(navigator.mediaDevices?.getUserMedia) &&
    typeof window !== 'undefined' &&
    typeof window.MediaRecorder !== 'undefined'
  );
}

export function MicButton({ disabled, onText }: { disabled?: boolean; onText: (text: string) => void }) {
  const { t } = useTranslation();
  const [phase, setPhase] = useState<Phase>('idle');
  const [seconds, setSeconds] = useState(0);
  const [max, setMax] = useState(300);
  const [message, setMessage] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);
  const cancelled = useRef(false);
  const timer = useRef<number | undefined>(undefined);
  const aborter = useRef<AbortController | null>(null);

  function release() {
    window.clearInterval(timer.current);
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
    recorder.current = null;
  }

  useEffect(
    () => () => {
      cancelled.current = true;
      if (recorder.current && recorder.current.state !== 'inactive') recorder.current.stop();
      aborter.current?.abort();
      release();
    },
    [],
  );

  async function finish(blob: Blob) {
    chunks.current = [];
    if (cancelled.current || blob.size === 0) {
      setPhase('idle');
      return;
    }
    setPhase('working');
    aborter.current = new AbortController();
    try {
      const heard = await transcribe(blob, aborter.current.signal);
      if (heard.text.trim()) onText(heard.text.trim());
      else setMessage(t('voice.mic.nothing'));
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return;
      const code = error instanceof ApiError && ERRORS.has(error.code) ? error.code : 'generic';
      setMessage(t(`voice.mic.error.${code}`));
    } finally {
      aborter.current = null;
      setPhase('idle');
    }
  }

  async function start() {
    setMessage(null);
    if (!micAvailable()) {
      setMessage(t('voice.mic.noMic'));
      return;
    }
    let limit = 300;
    try {
      limit = (await getVoice()).max_seconds;
    } catch {
      // the server default
    }
    setMax(limit);
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setMessage(t('voice.mic.denied'));
      return;
    }
    const type = TYPES.find((candidate) => MediaRecorder.isTypeSupported?.(candidate));
    const rec = new MediaRecorder(stream.current, type ? { mimeType: type } : undefined);
    recorder.current = rec;
    chunks.current = [];
    cancelled.current = false;
    rec.ondataavailable = (event) => {
      if (event.data.size) chunks.current.push(event.data);
    };
    rec.onstop = () => {
      const blob = new Blob(chunks.current, { type: (rec.mimeType || type || 'audio/webm').split(';')[0] });
      release();
      void finish(blob);
    };
    rec.start(1000);
    const began = Date.now();
    setSeconds(0);
    setPhase('recording');
    timer.current = window.setInterval(() => {
      const passed = (Date.now() - began) / 1000;
      setSeconds(passed);
      if (passed >= limit && rec.state === 'recording') rec.stop();
    }, 250);
  }

  function stop(cancel: boolean) {
    cancelled.current = cancel;
    if (recorder.current && recorder.current.state !== 'inactive') recorder.current.stop();
    else release();
  }

  return (
    <div className="voice-mic">
      {phase === 'recording' && (
        <>
          <span className="voice-mic-time" role="status">
            {t('voice.mic.recording', { time: clock(seconds), max: clock(max) })}
          </span>
          <button type="button" className="icon-btn" onClick={() => stop(true)} aria-label={t('voice.mic.cancel')} title={t('voice.mic.cancel')}>
            <X aria-hidden="true" />
          </button>
        </>
      )}
      {phase === 'working' && (
        <span className="voice-mic-time" role="status">
          {t('voice.mic.working')}
        </span>
      )}
      {message && phase === 'idle' && (
        <span className="voice-mic-note" role="alert">
          {message}
        </span>
      )}
      <button
        type="button"
        className={phase === 'recording' ? 'cx-mic on' : 'cx-mic'}
        disabled={disabled || phase === 'working'}
        aria-pressed={phase === 'recording'}
        aria-label={phase === 'recording' ? t('voice.mic.stop') : t('voice.mic.start')}
        title={phase === 'recording' ? t('voice.mic.stop') : t('voice.mic.start')}
        onClick={() => (phase === 'recording' ? stop(false) : void start())}
      >
        {phase === 'working' ? (
          <Loader2 aria-hidden="true" className="spin" />
        ) : phase === 'recording' ? (
          <Square aria-hidden="true" />
        ) : (
          <Mic aria-hidden="true" />
        )}
      </button>
    </div>
  );
}
