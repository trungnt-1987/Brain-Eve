// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Công việc liên quan" under a note of the Second Brain (round 10, C4): the cards that link to
// it, each opening on Nhiệm vụ.
import '../../notes/notes.css';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { PhoneItem } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import { type Card, linkedCards } from './api';
import './i18n';

export function RelatedTasks({ path }: { path: string }) {
  const { t } = useTranslation();
  const [cards, setCards] = useState<{ path: string; list: Card[] } | null>(null);

  useEffect(() => {
    let active = true;
    linkedCards('note', path)
      .then((list) => {
        if (active) setCards({ path, list });
      })
      .catch(() => {
        if (active) setCards({ path, list: [] });
      });
    return () => {
      active = false;
    };
  }, [path]);

  const phone = usePhone();

  const list = cards?.path === path ? cards.list : null;
  if (phone) {
    if (!list || list.length === 0) return null;
    return (
      <>
        <h2 className="ph-h">{t('tasks.links.related')}</h2>
        <ul className="ph-list">
          {list.map((card) => (
            <PhoneItem
              key={card.id}
              title={card.title}
              sub={t(`tasks.kanban.columns.${card.column}`)}
              to={`/tasks?card=${encodeURIComponent(card.id)}`}
              go
            />
          ))}
        </ul>
      </>
    );
  }
  return (
    <>
      <h3>{t('tasks.links.related')}</h3>
      <div className="sb-backlinks">
        {list === null ? (
          <span className="sb-meta">{t('common.loading')}</span>
        ) : list.length === 0 ? (
          <span className="sb-meta">{t('tasks.links.relatedNone')}</span>
        ) : (
          list.map((card) => (
            <Link key={card.id} to={`/tasks?card=${encodeURIComponent(card.id)}`} className={card.column === 'done' ? 'done' : undefined}>
              {card.title}
              <span className="sb-meta"> · {t(`tasks.kanban.columns.${card.column}`)}</span>
            </Link>
          ))
        )}
      </div>
    </>
  );
}
