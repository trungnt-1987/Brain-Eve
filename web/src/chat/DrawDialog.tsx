// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Tạo ảnh" in the chat's "+" menu (v0.0.3 Đợt 5, 5D, G5): describe a picture, pick its shape
// and quality, optionally follow pictures attached to the question; Eve draws it with the
// signed-in ChatGPT plan and records it in the chat (the description, then the picture).
import { ImagePlus, X } from 'lucide-react';
import { type FormEvent, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { type TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import { ApiError, type ChatAttachment, drawImage, getImageSettings, type ImagesView } from '../api';
import { useDialogKeys } from '../features/learning/dialog';
import { useLeave } from '../ui/Sheet';

type Aspect = 'square' | 'landscape' | 'portrait';
type Quality = 'low' | 'medium' | 'high';

/** As many reference pictures as one drawing takes (eve.media.image_gen.MAX_REFERENCES). */
const MAX_REFERENCES = 4;
const MAX_PROMPT = 4000;

interface Props {
  /** The open chat; without one the picture starts a new chat. */
  conversationId: string | null;
  /** Pictures attached to the next question, which the drawing may follow. */
  pictures: { att: ChatAttachment; preview: string | null }[];
  /** The text in the chat box, used as the first description. */
  initial: string;
  onClose: () => void;
  /** Drawn and recorded: the chat it went to and the reference pictures it used. */
  onDone: (conversationId: string, used: string[]) => void;
}

/** What the owner reads when drawing fails; ``reason`` comes from the server's error. */
export function drawError(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('chat.draw.errors.failed');
  if (err.code === 'image_needs_chatgpt') return t('chat.draw.errors.needsChatgpt');
  if (err.code === 'image_daily_limit') return t('chat.draw.errors.limit');
  if (err.code === 'invalid_image_request') return t('chat.draw.errors.invalid');
  const detail = typeof err.details.detail === 'string' ? err.details.detail.trim() : '';
  return detail ? t('chat.draw.errors.failedWhy', { reason: detail.slice(0, 300) }) : t('chat.draw.errors.failed');
}

export function DrawDialog({ conversationId, pictures, initial, onClose, onDone }: Props) {
  const { t } = useTranslation();
  const titleId = useId();
  const dialog = useRef<HTMLFormElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const [prompt, setPrompt] = useState(initial.slice(0, MAX_PROMPT));
  const [aspect, setAspect] = useState<Aspect>('square');
  const [quality, setQuality] = useState<Quality | null>(null);
  const [refs, setRefs] = useState<string[]>(() => pictures.slice(0, MAX_REFERENCES).map((p) => p.att.id));
  const [view, setView] = useState<ImagesView | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const leave = useLeave(prompt.trim() !== initial.slice(0, MAX_PROMPT).trim(), onClose);
  useDialogKeys(dialog, input, () => {
    if (!busy) leave();
  });

  useEffect(() => {
    let live = true;
    getImageSettings()
      .then((v) => {
        if (!live) return;
        setView(v);
        setQuality((q) => q ?? v.settings.quality);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  const cap = view?.settings.daily_max ?? null;
  const full = cap !== null && view !== null && (cap === 0 || view.used_today >= cap);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const text = prompt.trim();
    if (!text || busy) return;
    setBusy(true);
    setError(null);
    try {
      const drawn = await drawImage({
        prompt: text,
        aspect,
        quality: quality ?? undefined,
        references: refs,
        conversation_id: conversationId ?? undefined,
      });
      onDone(drawn.conversation_id, refs);
    } catch (err) {
      setError(drawError(err, t));
      setBusy(false);
    }
  }

  function toggle(id: string) {
    setRefs((rows) =>
      rows.includes(id) ? rows.filter((r) => r !== id) : rows.length < MAX_REFERENCES ? [...rows, id] : rows,
    );
  }

  return createPortal(
    <div className="key-scrim pw-scrim" onPointerDown={(e) => e.target === e.currentTarget && !busy && leave()}>
      <form
        className="key-dialog cx-draw-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        ref={dialog}
        tabIndex={-1}
        onSubmit={(e) => void submit(e)}
      >
        <div className="key-dialog-head">
          <h2 id={titleId}>
            <ImagePlus aria-hidden="true" />
            {t('chat.draw.title')}
          </h2>
          <button type="button" className="icon-btn" onClick={onClose} disabled={busy} aria-label={t('chat.plus.close')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body cx-draw-body">
          <label className="cx-draw-field">
            <span>{t('chat.draw.prompt')}</span>
            <textarea
              ref={input}
              value={prompt}
              rows={4}
              maxLength={MAX_PROMPT}
              placeholder={t('chat.draw.promptHint')}
              onChange={(e) => setPrompt(e.target.value)}
              disabled={busy}
            />
          </label>
          <fieldset className="cx-draw-choice" disabled={busy}>
            <legend>{t('chat.draw.aspect')}</legend>
            {(['square', 'landscape', 'portrait'] as const).map((a) => (
              <label key={a}>
                <input type="radio" name="draw-aspect" checked={aspect === a} onChange={() => setAspect(a)} />
                {t(`chat.draw.aspects.${a}`)}
              </label>
            ))}
          </fieldset>
          <fieldset className="cx-draw-choice" disabled={busy}>
            <legend>{t('chat.draw.quality')}</legend>
            {(['low', 'medium', 'high'] as const).map((q) => (
              <label key={q}>
                <input type="radio" name="draw-quality" checked={quality === q} onChange={() => setQuality(q)} />
                {t(`images.qualities.${q}`)}
              </label>
            ))}
          </fieldset>
          {pictures.length > 0 && (
            <fieldset className="cx-draw-refs" disabled={busy}>
              <legend>{t('chat.draw.references', { count: MAX_REFERENCES })}</legend>
              <ul>
                {pictures.map((p) => (
                  <li key={p.att.id}>
                    <label>
                      <input type="checkbox" checked={refs.includes(p.att.id)} onChange={() => toggle(p.att.id)} />
                      {p.preview ? <img src={p.preview} alt="" /> : null}
                      <span>{p.att.name}</span>
                    </label>
                  </li>
                ))}
              </ul>
            </fieldset>
          )}
          {view && !view.available && (
            <p className="muted" role="note">
              {t('chat.draw.errors.needsChatgpt')}
            </p>
          )}
          {view && cap !== null && (
            <p className="muted">{cap === 0 ? t('chat.draw.off') : t('chat.draw.used', { used: view.used_today, max: cap })}</p>
          )}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {busy && (
            <p className="muted" role="status">
              {t('chat.draw.working')}
            </p>
          )}
        </div>
        <div className="key-dialog-foot">
          <button type="button" className="cx-ghost" onClick={onClose} disabled={busy}>
            {t('common.cancel')}
          </button>
          <button type="submit" className="cx-primary" disabled={busy || !prompt.trim() || full}>
            {busy ? t('chat.draw.drawing') : t('chat.draw.submit')}
          </button>
        </div>
      </form>
    </div>,
    document.body,
  );
}
