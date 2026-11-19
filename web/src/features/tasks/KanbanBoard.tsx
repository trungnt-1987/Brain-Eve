// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { type DragEvent, type FormEvent, useEffect, useReducer, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { type Board, type Card, COLUMNS, type ColumnId, createCard, deleteCard, getBoard, moveCard } from './api';

const EMPTY: Board = { backlog: [], todo: [], doing: [], done: [] };

/** Four-column board with drag and drop plus arrow buttons for keyboard and touch (EVE-038). */
export function KanbanBoard() {
  const { t } = useTranslation();
  const [board, setBoard] = useState<Board>(EMPTY);
  const [draft, setDraft] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [dragged, setDragged] = useState<string | null>(null);

  const [version, reload] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    getBoard()
      .then((data) => {
        if (active) setBoard({ ...EMPTY, ...data });
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [version]);

  async function run(action: () => Promise<unknown>) {
    try {
      await action();
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError && err.status === 409 ? t('tasks.kanban.conflict') : (err as Error).message);
    }
    reload();
  }

  function find(id: string): Card | undefined {
    return COLUMNS.flatMap((c) => board[c]).find((card) => card.id === id);
  }

  async function add(event: FormEvent) {
    event.preventDefault();
    const title = draft.trim();
    if (!title) return;
    setDraft('');
    await run(() => createCard({ title }));
  }

  function shift(card: Card, delta: number) {
    const target = COLUMNS[COLUMNS.indexOf(card.column) + delta];
    if (target) void run(() => moveCard(card.id, card.version, target, board[target].length));
  }

  function drop(event: DragEvent, column: ColumnId) {
    event.preventDefault();
    const card = dragged ? find(dragged) : undefined;
    setDragged(null);
    if (card) void run(() => moveCard(card.id, card.version, column, board[column].length));
  }

  return (
    <section className="tasks-panel">
      <div className="tasks-toolbar">
        <h2>{t('tasks.kanban.title')}</h2>
        <form onSubmit={(e) => void add(e)} className="inline-form">
          <input
            aria-label={t('tasks.kanban.newCard')}
            placeholder={t('tasks.kanban.newCard')}
            value={draft}
            maxLength={300}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button type="submit">{t('tasks.kanban.add')}</button>
        </form>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="kanban">
        {COLUMNS.map((column) => (
          <div
            key={column}
            className="kanban-col"
            data-testid={`col-${column}`}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => drop(e, column)}
          >
            <h3>
              {t(`tasks.kanban.columns.${column}`)} <span className="muted">{board[column].length}</span>
            </h3>
            <ul>
              {board[column].map((card) => (
                <li
                  key={card.id}
                  className={`kanban-card prio-${card.priority}`}
                  draggable
                  onDragStart={() => setDragged(card.id)}
                >
                  <strong>{card.title}</strong>
                  {card.labels.length > 0 && (
                    <div className="labels">
                      {card.labels.map((label) => (
                        <span key={label} className="tag">
                          {label}
                        </span>
                      ))}
                    </div>
                  )}
                  <div className="kanban-meta">
                    <span className="muted">{t(`tasks.kanban.priority.${card.priority}`)}</span>
                    {card.source === 'webhook' && <span className="muted">{t('tasks.kanban.fromWebhook')}</span>}
                    <span className="spacer" />
                    <button
                      type="button"
                      className="icon"
                      aria-label={t('tasks.kanban.left')}
                      disabled={column === COLUMNS[0]}
                      onClick={() => shift(card, -1)}
                    >
                      ←
                    </button>
                    <button
                      type="button"
                      className="icon"
                      aria-label={t('tasks.kanban.right')}
                      disabled={column === COLUMNS[COLUMNS.length - 1]}
                      onClick={() => shift(card, 1)}
                    >
                      →
                    </button>
                    <button
                      type="button"
                      className="icon"
                      aria-label={t('tasks.kanban.delete')}
                      onClick={() => void run(() => deleteCard(card.id, card.version))}
                    >
                      ✕
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}
