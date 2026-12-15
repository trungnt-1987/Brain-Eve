// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Chọn bộ não" in the top bar (EVE-092): the Brains in the owner's order. Choosing another opens
// it on the same screen with a full page load, so no data of the old Brain stays on the page.
//
// M12 (owner, 02/12: "làm theo mã nguồn mẫu"): the panel follows ma_nguon-mau's brain picker:
// - the button shows the open Brain and its note count;
// - "Sắp xếp" in the head turns on reorder mode (up / down on each row, then "Xong");
// - each row: a letter tile in the Brain's colour, the name, "N Node · M Link" on one line, and,
//   on the open row or while pointed at, Tải về (.zip), Đổi tên, the default star and Xoá, done
//   right under the row (export and delete reuse the Brains screen's forms, TOTP included);
// - the foot: "Tạo bộ não", "Tải lên bộ não (.zip)", "Quản lý" and "Mở thư mục ngoài", two
//   equal buttons per row, icon and text on the left (owner 03/12); the chosen form opens under
//   the four.
// Counts come from each Brain's graph, asked one Brain at a time when the panel opens and kept
// for a minute.
import {
  ArrowDown,
  ArrowDownUp,
  ArrowUp,
  Brain,
  Check,
  ChevronDown,
  Download,
  FolderOpen,
  Pencil,
  Plus,
  Settings2,
  Star,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { type FormEvent, type KeyboardEvent, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation } from 'react-router';

import { request } from '../api';
import { type BrainInfo, createBrain, makeDefault, openBrain, renameBrain, reorderBrains } from '../brains/api';
import { BrainDelete } from '../brains/BrainDelete';
import { BrainExport } from '../brains/BrainExport';
import { BrainImport } from '../brains/BrainImport';
import { brainError, LABEL_MAX } from '../brains/errors';
import { useBrains } from '../brains/BrainsContext';
import { OpenFolder } from '../brains/OpenFolder';
import '../brains/brains.css';
import { HOME_PATH, screenForPath } from './nav';

interface Counts {
  nodes: number;
  links: number;
}

/** Counts come from the whole graph, which the server builds by reading every note: keep
 * them 5 minutes, across reloads too (switching Brain reloads the page), so opening the
 * picker does not rebuild every Brain's graph each time (M12 security review). */
const COUNTS_MS = 5 * 60_000;
const COUNTS_KEY = 'eve.brain.counts';
const counts = new Map<string, Counts & { at: number }>();

function loadCounts(): void {
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(COUNTS_KEY) ?? '{}') as Record<
      string,
      Counts & { at: number }
    >;
    for (const [id, value] of Object.entries(saved)) {
      if (typeof value?.nodes === 'number' && typeof value.links === 'number' && typeof value.at === 'number') {
        counts.set(id, value);
      }
    }
  } catch {
    // no saved counts: they are fetched again
  }
}

function saveCounts(): void {
  try {
    window.sessionStorage.setItem(COUNTS_KEY, JSON.stringify(Object.fromEntries(counts)));
  } catch {
    // counts are only a hint
  }
}

/** Notes (real ones, not links to missing notes) and links of one Brain. */
async function countBrain(id: string): Promise<Counts> {
  if (counts.size === 0) loadCounts();
  const hit = counts.get(id);
  if (hit && Date.now() - hit.at < COUNTS_MS) return hit;
  const graph = await request<{ nodes: { missing?: boolean }[]; edges: unknown[] }>(
    'GET',
    `/api/b/${encodeURIComponent(id)}/brain/graph`,
    undefined,
    { background: true },
  );
  const value = { nodes: graph.nodes.filter((n) => !n.missing).length, links: graph.edges.length };
  counts.set(id, { ...value, at: Date.now() });
  saveCounts();
  return value;
}

/** Forget the counts (tests). */
export function forgetBrainCounts(): void {
  counts.clear();
  try {
    window.sessionStorage.removeItem(COUNTS_KEY);
  } catch {
    // nothing saved
  }
}

/** A steady colour per Brain, from its id. */
const TILE_COLOURS = ['#e8590c', '#2567cb', '#0f8a6a', '#7048e8', '#c2255c', '#1c7ed6', '#8f5600', '#0b7285'];
function tileColour(id: string): string {
  let sum = 0;
  for (const ch of id) sum = (sum * 31 + ch.charCodeAt(0)) >>> 0;
  return TILE_COLOURS[sum % TILE_COLOURS.length] ?? '#2567cb';
}

type RowForm = { kind: 'rename' | 'export' | 'delete'; id: string } | null;
type FootForm = 'create' | 'import' | 'folder' | null;

export function BrainPicker() {
  const { t } = useTranslation();
  const { current, brains, maxBrains, reload } = useBrains();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [row, setRow] = useState<RowForm>(null);
  const [foot, setFoot] = useState<FootForm>(null);
  const [reorder, setReorder] = useState<string[] | null>(null);
  const [label, setLabel] = useState('');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [known, setKnown] = useState<Record<string, Counts>>({});
  const panelId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const full = brains.length >= maxBrains;
  // Another Brain opens on the same screen, but not on a record of this one (a project...).
  // Settings and Kết nối keep their section or tab (M9.2 UI review G2/G3): those addresses
  // name no record of this Brain.
  const screen = screenForPath(location.pathname);
  const screenPath =
    screen?.id === 'settings' || screen?.id === 'connections' ? location.pathname : (screen?.path ?? HOME_PATH);

  // The open Brain's count for the button, once.
  useEffect(() => {
    let live = true;
    countBrain(current.id)
      .then((c) => live && setKnown((k) => ({ ...k, [current.id]: c })))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [current.id]);

  // Opening: focus the first row; ask every Brain's counts, one after another.
  useEffect(() => {
    if (!open) return;
    panelRef.current?.querySelector<HTMLElement>('.bp-open')?.focus();
    let live = true;
    void (async () => {
      for (const b of brains) {
        if (!live) return;
        try {
          const c = await countBrain(b.id);
          if (live) setKnown((k) => ({ ...k, [b.id]: c }));
        } catch {
          // a Brain that cannot be read shows no count
        }
      }
    })();
    const onPointer = (event: PointerEvent) => {
      // Dialogs opened from a form (none today) live outside; only the picker itself counts.
      if (!rootRef.current?.contains(event.target as Node)) close();
    };
    document.addEventListener('pointerdown', onPointer);
    return () => {
      live = false;
      document.removeEventListener('pointerdown', onPointer);
    };
    // brains: a new list (after a change) asks again for the new rows only (cached).
  }, [open, brains]);

  function close() {
    setOpen(false);
    setRow(null);
    setFoot(null);
    setReorder(null);
    setLabel('');
    setStatus(null);
  }

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
      buttonRef.current?.focus();
    }
  }

  async function run(action: () => Promise<unknown>, done: string): Promise<boolean> {
    setBusy(true);
    setStatus(null);
    try {
      await action();
      await reload();
      setStatus({ ok: true, text: done });
      return true;
    } catch (err) {
      setStatus({ ok: false, text: brainError(t, err, maxBrains) });
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setStatus(null);
    try {
      const made = await createBrain(label);
      openBrain(made.id, HOME_PATH);
    } catch (err) {
      setStatus({ ok: false, text: brainError(t, err, maxBrains) });
      setBusy(false);
    }
  }

  async function rename(event: FormEvent, brain: BrainInfo) {
    event.preventDefault();
    if (await run(() => renameBrain(brain.id, label), t('brains.saved'))) {
      setRow(null);
      setLabel('');
    }
  }

  async function trashed(brain: BrainInfo) {
    setRow(null);
    if (brain.id === current.id) {
      const home = brains.find((b) => b.is_default) ?? brains.find((b) => b.id !== brain.id);
      if (home) openBrain(home.id, HOME_PATH);
      return;
    }
    await reload();
    setStatus({ ok: true, text: t('brains.del.done', { name: brain.label }) });
  }

  function toggleRow(kind: 'rename' | 'export' | 'delete', brain: BrainInfo) {
    setStatus(null);
    setFoot(null);
    setLabel(kind === 'rename' ? brain.label : '');
    setRow((now) => (now?.id === brain.id && now.kind === kind ? null : { kind, id: brain.id }));
  }

  function toggleFoot(kind: Exclude<FootForm, null>) {
    setStatus(null);
    setRow(null);
    setLabel('');
    setFoot((now) => (now === kind ? null : kind));
  }

  function moveInOrder(index: number, by: -1 | 1) {
    setReorder((ids) => {
      if (!ids) return ids;
      const next = [...ids];
      const other = next[index + by];
      if (other === undefined) return ids;
      next[index + by] = next[index] ?? other;
      next[index] = other;
      return next;
    });
  }

  async function finishReorder() {
    const ids = reorder;
    if (!ids) return;
    const same = ids.every((id, i) => brains[i]?.id === id);
    if (same || (await run(() => reorderBrains(ids), t('brains.saved')))) setReorder(null);
  }

  const shown = reorder ? reorder.map((id) => brains.find((b) => b.id === id)).filter((b): b is BrainInfo => !!b) : brains;
  const countText = (id: string) => {
    const c = known[id];
    return c ? t('brain.picker.graph', { nodes: c.nodes, links: c.links }) : '…';
  };
  const currentCount = known[current.id];

  return (
    <div className="brain-pick" ref={rootRef} onKeyDown={onKey}>
      <button
        ref={buttonRef}
        type="button"
        className="brain-btn"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => (open ? close() : setOpen(true))}
      >
        <Brain aria-hidden="true" />
        {/* Named by hidden text that contains the visible name (WCAG 2.5.3). */}
        <span className="visually-hidden">{t('brain.picker.current', { name: current.label })}</span>
        <span className="brain-name" aria-hidden="true">
          {current.label}
        </span>
        {currentCount && (
          <span className="brain-btn-count" aria-hidden="true">
            {currentCount.nodes}
          </span>
        )}
        <ChevronDown className="brain-chev" aria-hidden="true" />
      </button>
      {open && (
        <div className="brain-pop bp" id={panelId} role="dialog" aria-labelledby={`${panelId}-t`} ref={panelRef}>
          <div className="bp-head">
            <h2 id={`${panelId}-t`}>{t('brain.picker.title')}</h2>
            {reorder ? (
              <button type="button" className="secondary bp-head-btn" disabled={busy} onClick={() => void finishReorder()}>
                <Check aria-hidden="true" />
                {t('brain.picker.done')}
              </button>
            ) : (
              <button
                type="button"
                className="secondary bp-head-btn"
                disabled={brains.length < 2}
                onClick={() => {
                  setRow(null);
                  setFoot(null);
                  setReorder(brains.map((b) => b.id));
                }}
              >
                <ArrowDownUp aria-hidden="true" />
                {t('brain.picker.sort')}
              </button>
            )}
          </div>
          <ul className="bp-list">
            {shown.map((b, index) => {
              const here = b.id === current.id;
              const form = row?.id === b.id ? row.kind : null;
              const tags = [b.is_default ? t('brain.picker.isDefault') : null, b.paused ? t('brain.picker.paused') : null].filter(
                Boolean,
              );
              return (
                <li key={b.id} className={`bp-item${here ? ' current' : ''}${form ? ' editing' : ''}`}>
                  <div className="bp-row">
                    <button
                      type="button"
                      className="bp-open"
                      aria-current={here ? 'true' : undefined}
                      disabled={reorder !== null}
                      onClick={() => (here ? close() : openBrain(b.id, screenPath))}
                    >
                      <span className="bp-tile" style={{ background: tileColour(b.id) }} aria-hidden="true">
                        {b.label.trim().slice(0, 1).toLocaleUpperCase() || '?'}
                      </span>
                      <span className="bp-name">
                        <b>{b.label}</b>
                        <small>
                          {countText(b.id)}
                          {tags.length > 0 && ` · ${tags.join(' · ')}`}
                        </small>
                      </span>
                      {here && <span className="visually-hidden">{t('brain.picker.inUse')}</span>}
                    </button>
                    {reorder ? (
                      <span className="bp-acts bp-move">
                        <button
                          type="button"
                          className="bp-act"
                          aria-label={t('brains.up', { name: b.label })}
                          title={t('brains.up', { name: b.label })}
                          disabled={busy || index === 0}
                          onClick={() => moveInOrder(index, -1)}
                        >
                          <ArrowUp aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          className="bp-act"
                          aria-label={t('brains.down', { name: b.label })}
                          title={t('brains.down', { name: b.label })}
                          disabled={busy || index === shown.length - 1}
                          onClick={() => moveInOrder(index, 1)}
                        >
                          <ArrowDown aria-hidden="true" />
                        </button>
                      </span>
                    ) : (
                      <span className="bp-acts">
                        <button
                          type="button"
                          className="bp-act"
                          aria-label={t('brain.picker.export', { name: b.label })}
                          title={t('brain.picker.export', { name: b.label })}
                          aria-expanded={form === 'export'}
                          onClick={() => toggleRow('export', b)}
                        >
                          <Download aria-hidden="true" />
                        </button>
                        <button
                          type="button"
                          className="bp-act"
                          aria-label={t('brain.picker.rename', { name: b.label })}
                          title={t('brain.picker.rename', { name: b.label })}
                          aria-expanded={form === 'rename'}
                          onClick={() => toggleRow('rename', b)}
                        >
                          <Pencil aria-hidden="true" />
                        </button>
                        {b.is_default ? (
                          <span className="bp-act bp-star on" role="img" aria-label={t('brain.picker.isDefault')} title={t('brain.picker.isDefault')}>
                            <Star aria-hidden="true" />
                          </span>
                        ) : (
                          <button
                            type="button"
                            className="bp-act bp-star"
                            aria-label={t('brain.picker.makeDefault', { name: b.label })}
                            title={t('brain.picker.makeDefault', { name: b.label })}
                            disabled={busy}
                            onClick={() => void run(() => makeDefault(b.id), t('brains.defaultDone', { name: b.label }))}
                          >
                            <Star aria-hidden="true" />
                          </button>
                        )}
                        <button
                          type="button"
                          className="bp-act bp-del"
                          aria-label={b.is_default ? t('brain.picker.noDeleteDefault') : t('brain.picker.delete', { name: b.label })}
                          title={b.is_default ? t('brain.picker.noDeleteDefault') : t('brain.picker.delete', { name: b.label })}
                          aria-expanded={form === 'delete'}
                          disabled={b.is_default}
                          onClick={() => toggleRow('delete', b)}
                        >
                          <Trash2 aria-hidden="true" />
                        </button>
                      </span>
                    )}
                  </div>
                  {form === 'rename' && (
                    <form className="bp-form" onSubmit={(e) => void rename(e, b)} noValidate>
                      <label>
                        <span className="visually-hidden">{t('brains.name')}</span>
                        <input
                          value={label}
                          maxLength={LABEL_MAX}
                          autoComplete="off"
                          autoFocus
                          onChange={(e) => setLabel(e.target.value)}
                        />
                      </label>
                      <div className="acct-actions">
                        <button type="submit" disabled={busy || label.trim() === '' || label.trim() === b.label}>
                          {t('brains.save')}
                        </button>
                        <button type="button" className="secondary" onClick={() => setRow(null)}>
                          {t('brains.cancel')}
                        </button>
                      </div>
                    </form>
                  )}
                  {form === 'export' && (
                    <div className="bp-form">
                      <BrainExport brain={b} maxBrains={maxBrains} onClose={() => setRow(null)} />
                    </div>
                  )}
                  {form === 'delete' && (
                    <div className="bp-form">
                      <BrainDelete
                        brain={b}
                        maxBrains={maxBrains}
                        onDone={(gone) => void trashed(gone)}
                        onCancel={() => setRow(null)}
                      />
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {status && (
            <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok bp-status' : 'error bp-status'}>
              {status.text}
            </p>
          )}
          {!reorder && (
            <div className="bp-foot">
              <div className="bp-foot-grid">
                <button type="button" className="bp-foot-btn" aria-expanded={foot === 'create'} disabled={full} onClick={() => toggleFoot('create')}>
                  <Plus aria-hidden="true" />
                  <span>{t('brain.picker.create')}</span>
                </button>
                <button type="button" className="bp-foot-btn" aria-expanded={foot === 'import'} disabled={full} onClick={() => toggleFoot('import')}>
                  <Upload aria-hidden="true" />
                  <span>{t('brain.picker.upload')}</span>
                </button>
                <Link to="/settings/brains" className="bp-foot-btn bp-manage" onClick={close}>
                  <Settings2 aria-hidden="true" />
                  <span>{t('brain.picker.manage')}</span>
                </Link>
                <button type="button" className="bp-foot-btn" aria-expanded={foot === 'folder'} disabled={full} onClick={() => toggleFoot('folder')}>
                  <FolderOpen aria-hidden="true" />
                  <span>{t('brain.picker.folder')}</span>
                </button>
              </div>
              {foot === 'create' && (
                <form className="bp-form" onSubmit={(e) => void create(e)} noValidate>
                  <label>
                    {t('brain.picker.name')}
                    <input value={label} maxLength={LABEL_MAX} autoComplete="off" onChange={(e) => setLabel(e.target.value)} autoFocus />
                  </label>
                  <div className="acct-actions">
                    <button type="submit" disabled={busy || label.trim() === ''}>
                      {t('brain.picker.createSubmit')}
                    </button>
                    <button type="button" className="secondary" onClick={() => setFoot(null)}>
                      {t('brain.picker.cancel')}
                    </button>
                  </div>
                </form>
              )}
              {foot === 'import' && (
                <div className="bp-form">
                  <BrainImport full={full} maxBrains={maxBrains} onCreated={() => void reload()} />
                </div>
              )}
              {foot === 'folder' && (
                <div className="bp-form">
                  <OpenFolder
                    full={full}
                    maxBrains={maxBrains}
                    onCreated={async (name) => {
                      await reload();
                      setFoot(null);
                      setStatus({ ok: true, text: t('brains.created', { name }) });
                    }}
                  />
                </div>
              )}
              {full && <p className="brain-note">{t('brain.picker.limit', { max: maxBrains })}</p>}
            </div>
          )}
          {reorder && (
            <div className="bp-foot">
              <button type="button" className="secondary" onClick={() => setReorder(null)}>
                <X aria-hidden="true" />
                {t('brain.picker.cancel')}
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
