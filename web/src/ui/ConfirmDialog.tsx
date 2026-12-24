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
import { usePhone } from './usePhone';

/** Two taps on the same spot within this time are one tap to the person. */
const DOUBLE_MS = 400;
const DOUBLE_PX = 30;

/** The dialog is gone after the first tap; the second one must not press what lies under it (on a phone the
 * bottom bar, which leads to another page). */
function dropSecondTap(event: { clientX: number; clientY: number; detail: number }): void {
  const { clientX: x, clientY: y } = event;
  if (event.detail === 0 || (x === 0 && y === 0)) return; // by the keyboard or a screen reader: no place to tap again
  const end = () => {
    window.clearTimeout(timer);
    document.removeEventListener('click', drop, true);
  };
  const drop = (next: MouseEvent) => {
    if (next.detail === 0 || Math.hypot(next.clientX - x, next.clientY - y) > DOUBLE_PX) return;
    next.preventDefault();
    next.stopPropagation();
    end();
  };
  const timer = window.setTimeout(end, DOUBLE_MS);
  // After this very click has gone all the way up.
  window.setTimeout(() => document.addEventListener('click', drop, true));
}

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
  useDialogKeys(box, cancel, no, true);
  // Turned on its side: the form under the question is drawn anew over it. "No" keeps what was typed.
  const phone = usePhone();
  const [asked] = useState(phone);
  useEffect(() => {
    if (asked && !phone) no();
  }, [asked, phone, no]);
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
          <button type="button" className="secondary" ref={cancel} onClick={(event) => {
            dropSecondTap(event);
            no();
          }}>
            {t('common.cancel')}
          </button>
          <button
            type="button"
            className={danger ? 'btn-danger' : undefined}
            onClick={(event) => {
              dropSecondTap(event);
              onAnswer(true);
            }}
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

let asked = 0;

/** Mount once, in the shell: answers every `confirm()` call of the app with the dialog above. */
export function ConfirmHost() {
  const [queue, setQueue] = useState<Waiting[]>([]);
  // A question still open when the host goes away (the person signed out, a screen was closed)
  // is answered "no" instead of hanging for ever; the cleanup reads the queue from this copy.
  const open = useRef<Waiting[]>([]);
  useEffect(() => {
    open.current = queue;
  }, [queue]);
  useEffect(() => {
    setConfirmHandler(
      (options) =>
        new Promise<boolean>((resolve) => {
          asked += 1;
          setQueue((all) => [...all, { id: asked, options, resolve }]);
        }),
    );
    return () => {
      setConfirmHandler(null);
      open.current.forEach((item) => item.resolve(false));
    };
  }, []);
  const current = queue[0];
  const answer = useCallback(
    (agreed: boolean) => {
      current?.resolve(agreed);
      setQueue((all) => all.slice(1));
    },
    [current],
  );
  if (!current) return null;
  return <ConfirmDialog key={current.id} options={current.options} onAnswer={answer} />;
}
