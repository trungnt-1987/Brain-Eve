// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Giọng nói (v0.0.3 Đợt 5, 5E): which services turn speech into words, whether the
// background Model tidies them, the reading voice (browser, FPT.AI or Piper) and its speed, and
// reading new answers by themselves. Saved on the server for every device, except the browser
// voice, which belongs to this device's browser.
import { useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ApiError } from '../../api';
import { PageNote } from '../../shell/phone/PhoneBar';
import { PhoneChoice } from '../../ui/phoneKit';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { Row, Rows, Segmented, useRowStatus } from '../settings/parts';
import { readError } from './ReadAloud';
import { browserCanSpeak, speak, stopSpeaking } from './speaker';
import { clearFptKey, EARS, type Ear, getVoice, saveVoice, setFptKey, type VoiceInfo, type VoiceSettings } from './voiceApi';
import './i18n';
import './voice.css';

const KEY_RE = /^[A-Za-z0-9_-]{8,200}$/;

function useBrowserVoices(): SpeechSynthesisVoice[] {
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>(() =>
    browserCanSpeak() ? window.speechSynthesis.getVoices() : [],
  );
  useEffect(() => {
    if (!browserCanSpeak()) return;
    const update = () => setVoices(window.speechSynthesis.getVoices());
    window.speechSynthesis.addEventListener?.('voiceschanged', update);
    return () => window.speechSynthesis.removeEventListener?.('voiceschanged', update);
  }, []);
  return voices;
}

export function VoiceSection() {
  const { t } = useTranslation();
  const [info, setInfo] = useState<VoiceInfo | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    getVoice(true).then(
      (got) => live && setInfo(got),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
      stopSpeaking();
    };
  }, []);

  return (
    <section className="panel set-voice" aria-labelledby="set-voice">
      <h2 className="page-title" id="set-voice">
        {t('voice.section')}
      </h2>
      <PageNote text={t('voice.lead')}>
        <p className="muted">{t('voice.lead')}</p>
      </PageNote>
      {!info && !failed && <p className="muted">{t('voice.loading')}</p>}
      {failed && (
        <p className="error" role="alert">
          {t('voice.loadError')}
        </p>
      )}
      {info && <VoiceForm info={info} onInfo={setInfo} />}
    </section>
  );
}

function VoiceForm({ info, onInfo }: { info: VoiceInfo; onInfo: (info: VoiceInfo) => void }) {
  const { t } = useTranslation();
  const s = info.settings;
  const [status, setStatus] = useRowStatus();
  const [busyRow, setBusyRow] = useState<string | null>(null);
  const [rowStatus, setRowStatus] = useState<Record<string, { ok: boolean; text: string } | null>>({});

  async function change(row: string, patch: Partial<VoiceSettings>) {
    setBusyRow(row);
    try {
      onInfo(await saveVoice({ ...s, ...patch }));
      setRowStatus({ [row]: { ok: true, text: t('voice.saved') } });
      window.setTimeout(() => setRowStatus((r) => (r[row]?.ok ? { ...r, [row]: null } : r)), 2000);
    } catch {
      setRowStatus({ [row]: { ok: false, text: t('voice.saveError') } });
    } finally {
      setBusyRow(null);
    }
  }
  const st = (row: string) => rowStatus[row] ?? null;
  const ids = {
    ears: useId(),
    lang: useId(),
    tidy: useId(),
    reader: useId(),
    bvoice: useId(),
    fpt: useId(),
    fvoice: useId(),
    speed: useId(),
    pvoice: useId(),
    auto: useId(),
  };

  return (
    <>
      <h3 className="set-group">{t('voice.groups.ears')}</h3>
      <Rows>
        <Row label={t('voice.ears.label')} hint={t('voice.ears.hint')} where="server" status={st('ears')} labelId={ids.ears} fold={info.ears.length ? t('voice.ears.count', { count: s.ears.filter((x) => info.ears.includes(x)).length }) : t('voice.ears.missing')}>
          <ul className="voice-ears" aria-labelledby={ids.ears}>
            {EARS.map((ear: Ear) => {
              const ready = info.ears.includes(ear);
              return (
                <li key={ear}>
                  <label>
                    <input
                      type="checkbox"
                      checked={s.ears.includes(ear)}
                      disabled={busyRow !== null}
                      onChange={(e) =>
                        void change('ears', {
                          ears: e.target.checked ? [...s.ears, ear] : s.ears.filter((x) => x !== ear),
                        })
                      }
                    />
                    <span>{t(`voice.ears.${ear}`)}</span>
                  </label>
                  <span className={ready ? 'voice-ready' : 'voice-missing'}>
                    {ready ? t('voice.ears.ready') : t('voice.ears.missing')}
                  </span>
                </li>
              );
            })}
          </ul>
          {info.ears.length === 0 && (
            <p className="muted voice-none">
              {t('voice.ears.none')} <Link to="/settings/models">{t('voice.ears.toModels')}</Link>
            </p>
          )}
        </Row>
        <Row label={t('voice.language.label')} where="server" status={st('lang')} labelId={ids.lang}>
          <Segmented<'vi' | 'en' | 'auto'>
            name="voice-language"
            labelId={ids.lang}
            value={s.language === '' ? 'auto' : s.language}
            disabled={busyRow !== null}
            options={[
              { value: 'vi', label: t('voice.language.vi') },
              { value: 'en', label: t('voice.language.en') },
              { value: 'auto', label: t('voice.language.auto') },
            ]}
            onChange={(v) => void change('lang', { language: v === 'auto' ? '' : v })}
          />
        </Row>
        <Row label={t('voice.tidy.label')} hint={t('voice.tidy.hint')} where="server" status={st('tidy')} labelId={ids.tidy}>
          <Segmented<'on' | 'off'>
            name="voice-tidy"
            labelId={ids.tidy}
            value={s.tidy ? 'on' : 'off'}
            disabled={busyRow !== null}
            options={[
              { value: 'on', label: t('voice.tidy.on') },
              { value: 'off', label: t('voice.tidy.off') },
            ]}
            onChange={(v) => void change('tidy', { tidy: v === 'on' })}
          />
        </Row>
      </Rows>

      <h3 className="set-group">{t('voice.groups.mouth')}</h3>
      <Rows>
        <Row
          label={t('voice.reader.label')}
          hint={
            s.reader === 'fpt'
              ? t('voice.reader.hintFpt')
              : s.reader === 'piper'
                ? t('voice.reader.hintPiper')
                : t('voice.reader.hintBrowser')
          }
          where="server"
          status={st('reader')}
          labelId={ids.reader}
        >
          <Segmented<'browser' | 'fpt' | 'piper'>
            name="voice-reader"
            labelId={ids.reader}
            value={s.reader}
            disabled={busyRow !== null}
            options={[
              { value: 'browser', label: t('voice.reader.browser') },
              { value: 'fpt', label: t('voice.reader.fpt') },
              ...(info.piper_voices.length ? [{ value: 'piper' as const, label: t('voice.reader.piper') }] : []),
            ]}
            onChange={(v) => {
              if (v === 'fpt' && !info.fpt_key) {
                setRowStatus({ reader: { ok: false, text: t('voice.fptKey.needed') } });
                return;
              }
              void change('reader', { reader: v });
            }}
          />
          {!info.piper_voices.length && (
            <PageNote text={t('voice.reader.piperMissing')}>
              <p className="muted">{t('voice.reader.piperMissing')}</p>
            </PageNote>
          )}
        </Row>
        {s.reader === 'browser' && <BrowserVoiceRow settings={s} onChange={(v) => void change('bvoice', { browser_voice: v })} status={st('bvoice')} labelId={ids.bvoice} />}
        <FptKeyRow info={info} onInfo={onInfo} labelId={ids.fpt} />
        {s.reader === 'fpt' && (
          <Row label={t('voice.fptVoice.label')} where="server" status={st('fvoice')} labelId={ids.fvoice}>
            <VoiceList
              labelId={ids.fvoice}
              value={s.fpt_voice}
              options={info.fpt_voices.map((v) => ({ value: v, label: t(`voice.fptVoice.${v}`, { defaultValue: v }) }))}
              disabled={busyRow !== null}
              onChange={(v) => void change('fvoice', { fpt_voice: v })}
            />
          </Row>
        )}
        {s.reader === 'piper' && (
          <Row label={t('voice.piperVoice.label')} where="server" status={st('pvoice')} labelId={ids.pvoice}>
            <VoiceList
              labelId={ids.pvoice}
              value={s.piper_voice || (info.piper_voices[0] ?? '')}
              options={info.piper_voices.map((v) => ({ value: v, label: v }))}
              disabled={busyRow !== null}
              onChange={(v) => void change('pvoice', { piper_voice: v })}
            />
          </Row>
        )}
        <Row label={t('voice.speed.label')} where="server" status={st('speed')} labelId={ids.speed}>
          {s.reader === 'fpt' ? (
            <select
              aria-labelledby={ids.speed}
              value={s.fpt_speed}
              disabled={busyRow !== null}
              onChange={(e) => void change('speed', { fpt_speed: Number(e.target.value) })}
            >
              {[-3, -2, -1, 0, 1, 2, 3].map((n) => (
                <option key={n} value={n}>
                  {n > 0 ? `+${n}` : n}
                </option>
              ))}
            </select>
          ) : (
            <select
              aria-labelledby={ids.speed}
              value={s.rate}
              disabled={busyRow !== null}
              onChange={(e) => void change('speed', { rate: Number(e.target.value) })}
            >
              {[0.75, 0.9, 1, 1.15, 1.3, 1.5].map((n) => (
                <option key={n} value={n}>
                  {`${n}x`}
                </option>
              ))}
            </select>
          )}
        </Row>
        <Row label={t('voice.auto.label')} hint={t('voice.auto.hint')} where="server" status={st('auto')} labelId={ids.auto}>
          <Segmented<'on' | 'off'>
            name="voice-auto"
            labelId={ids.auto}
            value={s.auto_read ? 'on' : 'off'}
            disabled={busyRow !== null}
            options={[
              { value: 'on', label: t('voice.tidy.on') },
              { value: 'off', label: t('voice.tidy.off') },
            ]}
            onChange={(v) => void change('auto', { auto_read: v === 'on' })}
          />
        </Row>
      </Rows>
      <div className="voice-test">
        <button
          type="button"
          className="secondary"
          onClick={() => {
            setStatus(null);
            speak('voice-test', t('voice.test.text')).catch((e: unknown) => setStatus({ ok: false, text: readError(e, t) }));
          }}
        >
          {t('voice.test.label')}
        </button>
        <span className={status && !status.ok ? 'set-status bad' : 'set-status'} role="status">
          {status?.text ?? ''}
        </span>
      </div>
    </>
  );
}

/** A list of voices. The names are long: on a phone the row shows what fits and a sheet has the whole names. */
function VoiceList({
  labelId,
  value,
  options,
  disabled,
  onChange,
}: {
  labelId: string;
  value: string;
  options: readonly { value: string; label: string }[];
  disabled?: boolean;
  onChange: (value: string) => void;
}) {
  if (usePhone()) return <PhoneChoice labelId={labelId} value={value} options={options} disabled={disabled} onChange={onChange} />;
  return (
    <select aria-labelledby={labelId} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

function BrowserVoiceRow({
  settings,
  onChange,
  status,
  labelId,
}: {
  settings: VoiceSettings;
  onChange: (name: string) => void;
  status: { ok: boolean; text: string } | null;
  labelId: string;
}) {
  const { t } = useTranslation();
  const voices = useBrowserVoices();
  const vietnamese = voices.filter((v) => v.lang.toLowerCase().startsWith('vi'));
  const listed = vietnamese.length ? vietnamese : voices;
  return (
    <Row
      label={t('voice.browserVoice.label')}
      hint={vietnamese.length ? undefined : t('voice.browserVoice.none')}
      where="server"
      status={status}
      labelId={labelId}
    >
      <VoiceList
        labelId={labelId}
        value={settings.browser_voice}
        options={[{ value: '', label: t('voice.browserVoice.auto') }, ...listed.map((v) => ({ value: v.name, label: `${v.name} (${v.lang})` }))]}
        onChange={onChange}
      />
    </Row>
  );
}

function FptKeyRow({ info, onInfo, labelId }: { info: VoiceInfo; onInfo: (info: VoiceInfo) => void; labelId: string }) {
  const { t } = useTranslation();
  const [value, setValue] = useKept('voice.fpt', '');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useRowStatus('voice.fpt.status');
  async function run(fn: () => Promise<VoiceInfo>) {
    setBusy(true);
    try {
      onInfo(await fn());
      setValue('');
      setStatus({ ok: true, text: t('voice.saved') });
    } catch (error) {
      setStatus({ ok: false, text: error instanceof ApiError && error.status === 422 ? t('voice.fptKey.bad') : t('voice.saveError') });
    } finally {
      setBusy(false);
    }
  }
  return (
    <Row
      label={t('voice.fptKey.label')}
      hint={t('voice.fptKey.hint')}
      where="server"
      status={status}
      labelId={labelId}
      fold={t(info.fpt_key ? 'voice.fptKey.have' : 'voice.fptKey.none')}
      unsaved={value.trim() !== ''}
      onLeave={() => {
        setValue('');
        setStatus(null);
      }}
    >
      {info.fpt_key && (
        <p className="muted">
          {info.fpt_hint ? t('voice.fptKey.saved', { hint: info.fpt_hint }) : t('voice.fptKey.savedNoHint')}
        </p>
      )}
      <form
        className="voice-key"
        onSubmit={(e) => {
          e.preventDefault();
          if (!KEY_RE.test(value.trim())) {
            setStatus({ ok: false, text: t('voice.fptKey.bad') });
            return;
          }
          void run(() => setFptKey(value.trim()));
        }}
      >
        <input
          type="password"
          aria-labelledby={labelId}
          autoComplete="off"
          spellCheck={false}
          placeholder={t('voice.fptKey.placeholder')}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
        <button type="submit" className="secondary" disabled={busy || !value.trim()}>
          {t('voice.fptKey.save')}
        </button>
        {info.fpt_key && (
          <button type="button" className="btn-link" disabled={busy} onClick={() => void run(clearFptKey)}>
            {t('voice.fptKey.remove')}
          </button>
        )}
      </form>
    </Row>
  );
}
