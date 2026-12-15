// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The confirm dialog of the whole app (Cổng 3, v0.1.8, standard 07 part 12): a card over the
// dimmed page, the question as a title, what happens as the text, and two buttons. Focus starts
// on "Huỷ" (the safe answer), Tab stays inside, Esc or a click on the dimmed page cancels, and
// the focus goes back to the button that opened it. Questions that arrive while one is open wait
// their turn.
import { CircleHelp, TriangleAlert } from 'lucide-react';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { useDialogKeys } from '../features/learning/dialog';
import { setConfirmHandler, type ConfirmOptions } from './confirm';
import './confirm.css';

export function ConfirmDialog({
  options,
  onAnswer,
}: {
  options: ConfirmOptions;
  onAnswer: (agreed: boolean) => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const danger = options.tone === 'danger';
  const Icon = danger ? TriangleAlert : CircleHelp;
  const no = useCallback(() => onAnswer(false), [onAnswer]);
  useDialogKeys(box, cancel, no);
  return createPortal(
    <div
      className="cf-scrim"
      onPointerDown={(event) => {
        if (event.target === event.currentTarget) no();
      }}
    >
      <div
        className="cf-dialog"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={`${id}-t`}
        aria-describedby={`${id}-d`}
        ref={box}
        tabIndex={-1}
      >
        <span className={`cf-icon${danger ? ' cf-icon-danger' : ''}`} aria-hidden="true">
          <Icon />
        </span>
        <h2 id={`${id}-t`} className="cf-title">
          {options.title ?? t('common.confirm.title')}
        </h2>
        <p id={`${id}-d`} className="cf-body">
          {options.body}
        </p>
        <div className="cf-actions">
          <button type="button" className="secondary" ref={cancel} onClick={no}>
            {t('common.cancel')}
          </button>
          <button
            type="button"
            className={danger ? 'cf-danger' : undefined}
            onClick={() => onAnswer(true)}
          >
            {options.confirmLabel ?? t('common.confirm.ok')}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

interface Waiting {
  id: number;
  options: ConfirmOptions;
  resolve: (agreed: boolean) => void;
}

/** Mount once, in the shell: answers every `confirm()` call of the app with the dialog above. */
export function ConfirmHost() {
  // The waiting questions live in a ref so a question still open when the host goes away (the
  // person signed out, a screen was closed) is answered "no" instead of hanging for ever.
  const pending = useRef<Waiting[]>([]);
  const count = useRef(0);
  const [, refresh] = useState(0);
  useEffect(() => {
    const waiting = pending.current;
    setConfirmHandler(
      (options) =>
        new Promise<boolean>((resolve) => {
          count.current += 1;
          waiting.push({ id: count.current, options, resolve });
          refresh((n) => n + 1);
        }),
    );
    return () => {
      setConfirmHandler(null);
      waiting.splice(0).forEach((item) => item.resolve(false));
    };
  }, []);
  const answer = useCallback((agreed: boolean) => {
    pending.current.shift()?.resolve(agreed);
    refresh((n) => n + 1);
  }, []);
  const current = pending.current[0];
  if (!current) return null;
  return <ConfirmDialog key={current.id} options={current.options} onAnswer={answer} />;
}
