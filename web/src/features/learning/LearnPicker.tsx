// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Học thêm" with ticks (PR8b table, C1): Eve's suggestions from this chat, each with a tick
// box. High and medium confidence start ticked, low starts empty. "Ghi nhớ" writes only what
// is ticked (an unticked item is not learned); "Đóng" or Esc leaves the chat as it was. A long
// suggestion shows two lines with "Xem đủ" to open the rest (PR8c table, L3). A click beside
// the box does not close it: closing leaves the chat to the sweep, so it takes a deliberate
// "Đóng" or Esc (security review F6).
import { useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import type { PreviewItem } from '../../learningApi';
import { confidenceLevel } from './MemoriesTab';
import { useDialogKeys } from './dialog';

/** About two lines of the box: a longer suggestion starts folded (L3). */
const SHORT = 110;

interface Props {
  items: PreviewItem[];
  saving: boolean;
  onKeep: (chosen: number[]) => void;
  onClose: () => void;
}

export function LearnPicker({ items, saving, onKeep, onClose }: Props) {
  const { t } = useTranslation();
  const box = useRef<HTMLDivElement | null>(null);
  const first = useRef<HTMLInputElement | null>(null);
  const [ticked, setTicked] = useState<Set<number>>(
    () => new Set(items.filter((i) => confidenceLevel(i.confidence) !== 'low').map((i) => i.index)),
  );
  const [opened, setOpened] = useState<Set<number>>(() => new Set());
  useDialogKeys(box, first, onClose);
  const chosen = useMemo(() => [...ticked].sort((a, b) => a - b), [ticked]);

  function expand(index: number) {
    setOpened((old) => {
      const next = new Set(old);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  }

  function toggle(index: number) {
    setTicked((old) => {
      const next = new Set(old);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  }

  return createPortal(
    <div className="lrn-modal-wrap">
      <div className="lrn-modal-scrim" aria-hidden="true" />
      <div
        ref={box}
        tabIndex={-1}
        className="lrn-modal lrn-picker panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="lrn-pick-title"
        aria-describedby="lrn-pick-lead"
      >
        <h2 id="lrn-pick-title">{t('learn.chat.pick.title')}</h2>
        <p id="lrn-pick-lead">{t('learn.chat.pick.lead')}</p>
        <ul className="lrn-pick-list">
          {items.map((item, n) => {
            const level = confidenceLevel(item.confidence);
            const id = `lrn-pick-${item.index}`;
            const long = item.content.length > SHORT || item.content.includes('\n');
            return (
              <li key={item.index} className={ticked.has(item.index) ? 'on' : undefined}>
                <input
                  ref={n === 0 ? first : undefined}
                  id={id}
                  type="checkbox"
                  checked={ticked.has(item.index)}
                  disabled={saving}
                  aria-describedby={`${id}-text`}
                  onChange={() => toggle(item.index)}
                />
                <div>
                  <label htmlFor={id}>{item.title}</label>
                  <p
                    id={`${id}-text`}
                    className={`lrn-pick-text${long && !opened.has(item.index) ? ' lrn-clamp' : ''}`}
                  >
                    {item.content}
                  </p>
                  {long && (
                    <button
                      type="button"
                      className="lrn-link"
                      aria-expanded={opened.has(item.index)}
                      aria-controls={`${id}-text`}
                      onClick={() => expand(item.index)}
                    >
                      {opened.has(item.index) ? t('learn.chat.pick.less') : t('learn.chat.pick.more')}
                    </button>
                  )}
                  <p className="lrn-meta">
                    {t(`learning.category.${item.category}`, { defaultValue: item.category })} ·{' '}
                    <span className={`lrn-conf lrn-conf-${level}`}>{t(`learn.memories.confidence.${level}`)}</span>
                    {item.category === 'instruction' && <> · {t('learn.chat.pick.instruction')}</>}
                  </p>
                </div>
              </li>
            );
          })}
        </ul>
        <p className="lrn-meta">{t('learn.chat.pick.expires')}</p>
        <div className="lrn-modal-actions">
          <button type="button" className="secondary" disabled={saving} onClick={onClose}>
            {t('learn.chat.pick.close')}
          </button>
          <button type="button" disabled={saving} onClick={() => onKeep(chosen)}>
            {saving
              ? t('learn.chat.pick.saving')
              : chosen.length > 0
                ? t('learn.chat.pick.keep', { count: chosen.length })
                : t('learn.chat.pick.keepNone')}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
