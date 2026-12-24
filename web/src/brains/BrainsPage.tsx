// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Quản lý bộ não" under System (EVE-092): create, rename, sort, default and pause (PR 2b-1);
// delete to a 30-day trash, export, import and open an existing server folder (PR 2b-2).
// Each Brain keeps its own notes, chats, projects, tasks, channels and key; the account, PIN,
// AI providers and screen settings are shared.
import {
  ArrowDown,
  ArrowUp,
  Brain,
  Download,
  FolderOpen,
  Pause,
  Pencil,
  Play,
  Plus,
  Star,
  Trash2,
  Upload,
} from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { SettingsHead } from '../features/settings/SettingsHead';
import { HOME_PATH } from '../shell/nav';
import { BarButton } from '../shell/phone/PhoneBar';
import { PhoneFold, PhoneItem } from '../ui/phoneKit';
import { ActionSheet, Said, Sheet } from '../ui/Sheet';
import { useKept, useKeptNote } from '../ui/useKept';
import { usePhone } from '../ui/usePhone';
import { type BrainInfo, createBrain, makeDefault, openBrain, pauseBrain, renameBrain, reorderBrains } from './api';
import { BrainDelete } from './BrainDelete';
import { BrainExport } from './BrainExport';
import { BrainImport } from './BrainImport';
import { useBrains } from './BrainsContext';
import { BrainTrash } from './BrainTrash';
import { brainError, LABEL_MAX } from './errors';
import { OpenFolder } from './OpenFolder';
import { PageIntro } from '../ui/PageIntro';
import './brains.css';

type Status = { ok: boolean; text: string } | null;
/** The box open under one row: delete or export. */
type RowBox = { id: string; kind: 'delete' | 'export' } | null;

export function BrainsPage() {
  const { t } = useTranslation();
  const { current, brains, maxBrains, reload } = useBrains();
  const [status, setStatus] = useKeptNote<Status>('brains.rename.status', null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [name, setName] = useKept('brains.rename', '');
  const [label, setLabel] = useKept('brains.new', '');
  const [box, setBox] = useState<RowBox>(null);
  const [trashVersion, setTrashVersion] = useState(0);
  /** Each opening is an object of its own: an answer that comes late closes the sheet that asked, not one
   * opened since. */
  const [sheet, setSheet] = useState<{ kind: 'add' | 'create' | 'import' | 'folder' } | null>(null);
  const phone = usePhone();
  const full = brains.length >= maxBrains;

  function toggleBox(id: string, kind: 'delete' | 'export') {
    setStatus(null);
    setBox((open) => (open?.id === id && open.kind === kind ? null : { id, kind }));
  }

  async function trashed(brain: BrainInfo) {
    setBox(null);
    if (brain.id === current.id) {
      // This tab showed the deleted Brain: go to the default one.
      const home = brains.find((b) => b.is_default) ?? brains.find((b) => b.id !== brain.id);
      if (home) openBrain(home.id, HOME_PATH);
      return;
    }
    await reload();
    setTrashVersion((v) => v + 1);
    setStatus({ ok: true, text: t('brains.del.done', { name: brain.label }) });
  }

  async function created(name: string) {
    await reload();
    setSheet((now) => (now === sheet ? null : now));
    setStatus({ ok: true, text: t('brains.created', { name }) });
  }

  async function run(action: () => Promise<unknown>, done: string) {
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

  function move(index: number, by: -1 | 1) {
    const ids = brains.map((b) => b.id);
    const other = ids[index + by];
    if (other === undefined) return;
    ids[index + by] = ids[index] ?? other;
    ids[index] = other;
    void run(() => reorderBrains(ids), t('brains.saved'));
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    if (!(await run(() => createBrain(label), t('brains.created', { name: label.trim() })))) return;
    setLabel((now) => (now === label ? '' : now));
    setSheet((now) => (now === sheet ? null : now));
  }

  async function rename(event: FormEvent, brain: BrainInfo) {
    event.preventDefault();
    if (await run(() => renameBrain(brain.id, name), t('brains.saved'))) setEditing((now) => (now === brain.id ? null : now));
  }

  if (phone) {
    const said = status && (
      <Said>
        <p role={status.ok ? 'status' : 'alert'} className={`brains-said ${status.ok ? 'acct-ok' : 'error'}`}>
          {status.text}
        </p>
      </Said>
    );
    const close = () => {
      setSheet(null);
      setBox(null);
      setEditing(null);
      setLabel('');
      setStatus(null);
    };
    // What the last action said is not about the form opened now.
    const add = () => {
      setStatus(null);
      setSheet({ kind: 'add' });
    };
    const boxed = brains.find((b) => b.id === box?.id);
    const edited = brains.find((b) => b.id === editing);
    return (
      <div className="page">
        <SettingsHead id="brains">
          <BarButton icon={Plus} label={t('brains.phone.add')} main aria-haspopup="dialog" onClick={add} />
        </SettingsHead>
        <PageIntro text={t('brains.lead')} more={`${t('brains.leadMore')} ${t('brains.pauseHelp')}`} />
        <ol className="ph-list" aria-label={t('brains.listTitle')}>
          {brains.map((b, index) => (
            <PhoneItem
              key={b.id}
              icon={Brain}
              title={b.label}
              sub={
                [
                  b.id === current.id && t('brains.current'),
                  b.is_default && t('brains.isDefault'),
                  b.paused && t('brains.paused'),
                ]
                  .filter(Boolean)
                  .join(' · ') || t('brains.phone.ready')
              }
              onOpen={b.id === current.id ? undefined : () => openBrain(b.id, HOME_PATH)}
              openLabel={t('brains.open')}
              menuName={b.label}
              menu={[
                {
                  icon: Pencil,
                  label: t('brains.rename'),
                  disabled: busy,
                  onSelect: () => {
                    setStatus(null);
                    setEditing(b.id);
                    setName(b.label);
                  },
                },
                ...(b.is_default
                  ? []
                  : [
                      {
                        icon: Star,
                        label: t('brains.makeDefault'),
                        disabled: busy,
                        onSelect: () => void run(() => makeDefault(b.id), t('brains.defaultDone', { name: b.label })),
                      },
                    ]),
                {
                  icon: b.paused ? Play : Pause,
                  label: b.paused ? t('brains.resume') : t('brains.pause'),
                  disabled: busy,
                  onSelect: () =>
                    void run(
                      () => pauseBrain(b.id, !b.paused),
                      t(b.paused ? 'brains.resumed' : 'brains.pausedDone', { name: b.label }),
                    ),
                },
                { icon: Download, label: t('brains.export'), onSelect: () => toggleBox(b.id, 'export') },
                ...(brains.length > 1
                  ? [
                      { icon: ArrowUp, label: t('phone.moveUp'), disabled: busy || index === 0, onSelect: () => move(index, -1) },
                      {
                        icon: ArrowDown,
                        label: t('phone.moveDown'),
                        disabled: busy || index === brains.length - 1,
                        onSelect: () => move(index, 1),
                      },
                    ]
                  : []),
                '-',
                { icon: Trash2, label: t('brains.delete'), danger: true, onSelect: () => toggleBox(b.id, 'delete') },
              ]}
            />
          ))}
        </ol>
        {!sheet && !edited && said}
        <ul className="ph-list">
          <PhoneFold icon={Trash2} title={t('brains.trash.title')}>
            <BrainTrash full={full} maxBrains={maxBrains} version={trashVersion} onRestored={reload} />
          </PhoneFold>
        </ul>
        {sheet?.kind === 'add' && (
          <ActionSheet
            title={t('brains.phone.addTitle', { count: brains.length, max: maxBrains })}
            onClose={() => setSheet(null)}
            items={[
              { icon: Plus, label: t('brains.createTitle'), disabled: full, onSelect: () => setSheet({ kind: 'create' }) },
              { icon: Upload, label: t('brains.imp.title'), disabled: full, onSelect: () => setSheet({ kind: 'import' }) },
              { icon: FolderOpen, label: t('brains.fold.title'), disabled: full, onSelect: () => setSheet({ kind: 'folder' }) },
              ...(full ? [{ note: t('brains.error.brain_limit', { max: maxBrains }) }] : []),
            ]}
          />
        )}
        {sheet?.kind === 'create' && (
          <Sheet title={t('brains.createTitle')} onClose={close}>
            <form className="brains-create ph-form" noValidate onSubmit={(event) => void create(event)}>
              <label>
                {t('brains.name')}
                <input value={label} maxLength={LABEL_MAX} autoComplete="off" autoFocus onChange={(e) => setLabel(e.target.value)} />
              </label>
              {said}
              <button type="submit" disabled={busy || label.trim() === ''}>
                {t('brains.create')}
              </button>
            </form>
          </Sheet>
        )}
        {sheet?.kind === 'import' && (
          <Sheet title={t('brains.imp.title')} onClose={close}>
            <div className="ph-form">
              <p className="muted">{t('brains.imp.lead')}</p>
              <BrainImport full={full} maxBrains={maxBrains} onCreated={() => void reload()} />
            </div>
          </Sheet>
        )}
        {sheet?.kind === 'folder' && (
          <Sheet title={t('brains.fold.title')} onClose={close}>
            <div className="ph-form">
              <p className="muted">{t('brains.fold.lead')}</p>
              <OpenFolder full={full} maxBrains={maxBrains} onCreated={created} />
            </div>
          </Sheet>
        )}
        {edited && (
          <Sheet title={`${t('brains.rename')}: ${edited.label}`} onClose={close}>
            <form className="brains-create ph-form" onSubmit={(e) => void rename(e, edited)} noValidate>
              <label>
                {t('brains.name')}
                <input value={name} maxLength={LABEL_MAX} autoComplete="off" autoFocus onChange={(e) => setName(e.target.value)} />
              </label>
              {said}
              <button type="submit" disabled={busy || name.trim() === ''}>
                {t('brains.save')}
              </button>
            </form>
          </Sheet>
        )}
        {boxed && box && (
          <Sheet title={`${t(box.kind === 'delete' ? 'brains.delete' : 'brains.export')}: ${boxed.label}`} onClose={close}>
            <div className="ph-form">
              {box.kind === 'delete' ? (
                <BrainDelete brain={boxed} maxBrains={maxBrains} onDone={(gone) => void trashed(gone)} onCancel={close} />
              ) : (
                <BrainExport brain={boxed} maxBrains={maxBrains} onClose={close} />
              )}
            </div>
          </Sheet>
        )}
      </div>
    );
  }

  return (
    <div className="page">
      <section className="panel acct-sec brains-sec" aria-labelledby="brains-list">
        <h3 id="brains-list">{t('brains.listTitle')}</h3>
        <PageIntro text={t('brains.lead')} more={t('brains.leadMore')} />
        <ol className="brains-rows">
          {brains.map((b, index) => (
            <li key={b.id} className={editing === b.id ? 'brains-row is-editing' : 'brains-row'}>
              <Brain className="brains-icon" aria-hidden="true" />
              {editing === b.id ? (
                <form className="brains-rename" onSubmit={(e) => void rename(e, b)} noValidate>
                  <label>
                    <span className="visually-hidden">{t('brains.name')}</span>
                    <input
                      value={name}
                      maxLength={LABEL_MAX}
                      autoComplete="off"
                      autoFocus
                      onChange={(e) => setName(e.target.value)}
                    />
                  </label>
                  <button type="submit" disabled={busy || name.trim() === ''}>
                    {t('brains.save')}
                  </button>
                  <button type="button" className="secondary" onClick={() => setEditing(null)}>
                    {t('brains.cancel')}
                  </button>
                </form>
              ) : (
                <div className="brains-name">
                  <b>{b.label}</b>
                  <span className="brains-tags">
                    {b.id === current.id && <span className="badge badge-on">{t('brains.current')}</span>}
                    {b.is_default && <span className="badge">{t('brains.isDefault')}</span>}
                    {b.paused && <span className="badge badge-changed">{t('brains.paused')}</span>}
                  </span>
                </div>
              )}
              <div className="brains-move">
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t('brains.up', { name: b.label })}
                  title={t('brains.up', { name: b.label })}
                  disabled={busy || index === 0}
                  onClick={() => move(index, -1)}
                >
                  <ArrowUp aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t('brains.down', { name: b.label })}
                  title={t('brains.down', { name: b.label })}
                  disabled={busy || index === brains.length - 1}
                  onClick={() => move(index, 1)}
                >
                  <ArrowDown aria-hidden="true" />
                </button>
              </div>
              {editing !== b.id && (
                <div className="brains-actions">
                  <button
                    type="button"
                    className="secondary"
                    disabled={busy}
                    onClick={() => {
                      setEditing(b.id);
                      setName(b.label);
                    }}
                  >
                    <Pencil aria-hidden="true" />
                    {t('brains.rename')}
                  </button>
                  {!b.is_default && (
                    <button
                      type="button"
                      className="secondary"
                      disabled={busy}
                      onClick={() => void run(() => makeDefault(b.id), t('brains.defaultDone', { name: b.label }))}
                    >
                      <Star aria-hidden="true" />
                      {t('brains.makeDefault')}
                    </button>
                  )}
                  <button
                    type="button"
                    className="secondary"
                    disabled={busy}
                    onClick={() =>
                      void run(
                        () => pauseBrain(b.id, !b.paused),
                        t(b.paused ? 'brains.resumed' : 'brains.pausedDone', {
                          name: b.label,
                        }),
                      )
                    }
                  >
                    {b.paused ? <Play aria-hidden="true" /> : <Pause aria-hidden="true" />}
                    {b.paused ? t('brains.resume') : t('brains.pause')}
                  </button>
                  {b.id !== current.id && (
                    <button type="button" className="secondary" onClick={() => openBrain(b.id, HOME_PATH)}>
                      {t('brains.open')}
                    </button>
                  )}
                  <button
                    type="button"
                    className="secondary"
                    aria-expanded={box?.id === b.id && box.kind === 'export'}
                    onClick={() => toggleBox(b.id, 'export')}
                  >
                    <Download aria-hidden="true" />
                    {t('brains.export')}
                  </button>
                  <button
                    type="button"
                    className="secondary brains-danger"
                    aria-expanded={box?.id === b.id && box.kind === 'delete'}
                    onClick={() => toggleBox(b.id, 'delete')}
                  >
                    <Trash2 aria-hidden="true" />
                    {t('brains.delete')}
                  </button>
                </div>
              )}
              {box?.id === b.id && (
                <div className="brains-row-box">
                  {box.kind === 'delete' ? (
                    <BrainDelete
                      brain={b}
                      maxBrains={maxBrains}
                      onDone={(gone) => void trashed(gone)}
                      onCancel={() => setBox(null)}
                    />
                  ) : (
                    <BrainExport brain={b} maxBrains={maxBrains} onClose={() => setBox(null)} />
                  )}
                </div>
              )}
            </li>
          ))}
        </ol>
        <p className="muted">{t('brains.pauseHelp')}</p>
        {status && (
          <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok' : 'error'}>
            {status.text}
          </p>
        )}
      </section>
      <section className="panel acct-sec brains-sec" aria-labelledby="brains-new">
        <h3 id="brains-new">{t('brains.createTitle')}</h3>
        <p className="muted">{t('brains.createLead', { count: brains.length, max: maxBrains })}</p>
        <form className="brains-create" onSubmit={(e) => void create(e)} noValidate>
          <label>
            {t('brains.name')}
            <input
              value={label}
              maxLength={LABEL_MAX}
              autoComplete="off"
              disabled={full}
              onChange={(e) => setLabel(e.target.value)}
            />
          </label>
          <button type="submit" disabled={busy || full || label.trim() === ''}>
            <Plus aria-hidden="true" />
            {t('brains.create')}
          </button>
        </form>
        {full && <p className="muted">{t('brains.error.brain_limit', { max: maxBrains })}</p>}
      </section>
      <section className="panel acct-sec brains-sec" aria-labelledby="brains-import">
        <h3 id="brains-import">
          <Upload aria-hidden="true" className="brains-h-icon" />
          {t('brains.imp.title')}
        </h3>
        <p className="muted">{t('brains.imp.lead')}</p>
        <BrainImport full={full} maxBrains={maxBrains} onCreated={() => void reload()} />
      </section>
      <section className="panel acct-sec brains-sec" aria-labelledby="brains-folder">
        <h3 id="brains-folder">
          <FolderOpen aria-hidden="true" className="brains-h-icon" />
          {t('brains.fold.title')}
        </h3>
        <p className="muted">{t('brains.fold.lead')}</p>
        <OpenFolder full={full} maxBrains={maxBrains} onCreated={created} />
      </section>
      <BrainTrash full={full} maxBrains={maxBrains} version={trashVersion} onRestored={reload} />
    </div>
  );
}
