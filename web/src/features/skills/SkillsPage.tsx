// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Kỹ năng (v0.0.3 A8): the skills Eve can load in a chat, grouped as the router lists them.
// Like ma_nguon-mau's skills page: a column of groups ("Tất cả" first, with counts) beside the
// list, switch a skill on or off, add or change one, import a .zip/.skill/SKILL.md after a
// preview (and write over a skill of the same name if the owner ticks it), export one, and
// "Tạo bằng lời" (ask Eve in the chat; the eve-builder skill writes it). Eve's own system skills are read-only: they can be switched off
// for this Brain or copied to change. Deleting asks first, as in ma_nguon-mau (Trung, K3); it is
// still one commit of the Brain, so the note history can bring it back.
import { confirm } from '../../ui/confirm';
import {
  Download,
  FilePlus2,
  Plus,
  Store,
  MessageSquarePlus,
  Pencil,
  Search,
  ShieldCheck,
  Trash2,
  Upload,
  BadgeCheck,
  Copy,
  FlaskConical,
  Sparkles,
} from 'lucide-react';
import { type ReactNode, type RefObject, useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

import { ApiError } from '../../api';
import { revertCommit } from '../../brainApi';
import { fold } from '../../notes/search';
import { PageNote, PhoneHead, BarButton } from '../../shell/phone/PhoneBar';
import { type Column, DataTable } from '../../ui/DataTable';
import { formatDate } from '../../ui/datetime';
import { PhoneChips, PhoneItem, PhoneSwitch, usePart } from '../../ui/phoneKit';
import { ActionSheet, Said, Sheet, type SheetEntry, SheetRows } from '../../ui/Sheet';
import { FieldError, focusFirstInvalid, invalidProps, RequiredMark } from '../../ui/FieldError';
import { AUDIT_SKILL, AuditPanel } from '../audit/AuditPanel';
import { SheetDialog } from '../learning/SheetDialog';
import '../tasks/i18n';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../tasks/phone';
import { UndoToasts, useUndo } from '../tasks/UndoToasts';
import { VerifiedDialog } from '../improvement/VerifiedDialog';
import { ImproveDialog } from './ImproveDialog';
import {
  confirmImport,
  copySkill,
  createSkill,
  deleteSkill,
  exportUrl,
  getSkill,
  type ImportPreview,
  listSkills,
  previewImport,
  setSkillEnabled,
  type SkillDetail,
  type SkillSummary,
  updateSkill,
} from './api';
import './i18n';
import './skills.css';

/** Same limit as the server and ma_nguon-mau: the router reads the description every turn. */
export const DESC_MAX = 1024;
const IMPORT_TYPES = '.zip,.skill,.md';
/** Files the sandbox can run (server: SCRIPT_SUFFIXES): a skill that carries one arrives OFF. */
const SCRIPT_FILE = /\.(py|js|cjs|mjs|sh)$/i;

type Editing = { mode: 'new' } | { mode: 'edit'; skill: SkillDetail };

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** Why a file could not be imported, in the UI language (QA2-16). */
function importError(err: unknown, t: TFunction): string {
  const reason = err instanceof ApiError ? (err.status === 413 ? 'too_large' : err.details.reason) : undefined;
  const failed = t('skills.import.failed', { message: message(err) });
  return typeof reason === 'string' ? t(`skills.import.reason.${reason}`, { defaultValue: failed }) : failed;
}

/** ``owner``: the security-audit row gets its code panel (the server allows only the owner). */
export function SkillsPage({ owner = false }: { owner?: boolean }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const undo = useUndo();
  const [skills, setSkills] = useState<SkillSummary[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  /** The group picked in the left column; null: every group ("Tất cả"). */
  const [group, setGroup] = useState<string | null>(null);
  const phone = usePhone();
  const [busy, setBusy] = useState<string | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [auditing, setAuditing] = useState(false);
  const [improving, setImproving] = useState<SkillSummary | null>(null);
  const [verifying, setVerifying] = useState<SkillSummary | null>(null);
  /** Phone: the "+" sheet, and the skill whose sheet is open. */
  const [adding, setAdding] = useState(false);
  const [reading, setReading] = useState<string | null>(null);
  const importInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      setSkills(await listSkills());
      setFailed(null);
    } catch (err) {
      setFailed(t('skills.loadFailed', { message: message(err) }));
    }
  }, [t]);

  useEffect(() => {
    let live = true;
    listSkills()
      .then((rows) => live && setSkills(rows))
      .catch((err: unknown) => live && setFailed(t('skills.loadFailed', { message: message(err) })));
    return () => {
      live = false;
    };
  }, [t]);

  /** Every group with its count, in alphabetical order (the left column). */
  const allGroups = useMemo(() => {
    const counts = new Map<string, number>();
    for (const s of skills ?? []) counts.set(s.group, (counts.get(s.group) ?? 0) + 1);
    return [...counts.entries()].sort(([a], [b]) => a.localeCompare(b, 'vi'));
  }, [skills]);

  const groups = useMemo(() => {
    const words = fold(query.trim());
    const shown = (skills ?? []).filter(
      (s) =>
        (group === null || s.group === group) &&
        (!words || fold(`${s.name} ${s.slug} ${s.description}`).includes(words)),
    );
    const byGroup = new Map<string, SkillSummary[]>();
    for (const skill of shown) byGroup.set(skill.group, [...(byGroup.get(skill.group) ?? []), skill]);
    return [...byGroup.entries()].sort(([a], [b]) => a.localeCompare(b, 'vi'));
  }, [skills, query, group]);

  async function run(slug: string, work: () => Promise<unknown>) {
    setBusy(slug);
    setNotice(null);
    try {
      await work();
    } catch (err) {
      setNotice(message(err));
    } finally {
      setBusy(null);
      void load();
    }
  }

  async function remove(skill: SkillSummary) {
    if (!(await confirm({ body: t('skills.confirmDelete', { name: skill.name }), tone: 'danger' }))) return;
    void run(skill.slug, async () => {
      const { commit } = await deleteSkill(skill.slug);
      undo.push({
        text: t('skills.deleted', { name: skill.name }),
        undo: commit ? () => revertCommit(commit).then(() => load()) : undefined,
      });
    });
  }

  function copy(skill: SkillSummary) {
    void run(skill.slug, async () => {
      const made = await copySkill(skill.slug);
      await edit(made.slug);
    });
  }

  async function edit(slug: string) {
    try {
      setEditing({ mode: 'edit', skill: await getSkill(slug) });
    } catch (err) {
      setNotice(message(err));
    }
  }

  async function pickImport(file: File) {
    setNotice(null);
    try {
      setPreview(await previewImport(file));
    } catch (err) {
      setNotice(importError(err, t));
    }
  }

  const total = skills?.length ?? 0;
  const on = skills?.filter((s) => s.enabled).length ?? 0;

  /** The switch and the icon buttons of one skill in the table. */
  function renderActions(skill: SkillSummary) {
    return (
      <div className="sk-actions">
        <label className="sk-switch" title={skill.enabled ? t('skills.turnOff') : t('skills.turnOn')}>
          <span className="switch">
            <input
              type="checkbox"
              role="switch"
              checked={skill.enabled}
              disabled={busy === skill.slug}
              aria-label={t('skills.enabledFor', { name: skill.name })}
              onChange={(e) =>
                void run(skill.slug, () => setSkillEnabled(skill.slug, e.target.checked))
              }
            />
            <span aria-hidden="true" />
          </span>
        </label>
        {owner && skill.slug === AUDIT_SKILL && skill.enabled && (
          <button
            type="button"
            className="ibtn"
            title={t('audit.open')}
            aria-label={t('audit.openNamed', { name: skill.name })}
            onClick={() => setAuditing(true)}
          >
            <ShieldCheck aria-hidden="true" />
          </button>
        )}
        {skill.readonly ? (
          <button
            type="button"
            className="ibtn"
            disabled={busy === skill.slug}
            title={t('skills.copy')}
            aria-label={t('skills.copyNamed', { name: skill.name })}
            onClick={() => copy(skill)}
          >
            <Copy aria-hidden="true" />
          </button>
        ) : (
          <button
            type="button"
            className="ibtn"
            title={t('skills.edit')}
            aria-label={t('skills.editNamed', { name: skill.name })}
            onClick={() => void edit(skill.slug)}
          >
            <Pencil aria-hidden="true" />
          </button>
        )}
        {!skill.readonly && (
          <button
            type="button"
            className="ibtn"
            title={t('skills.improve.open')}
            aria-label={t('skills.improve.openNamed', { name: skill.name })}
            onClick={() => setImproving(skill)}
          >
            <FlaskConical aria-hidden="true" />
          </button>
        )}
        {!skill.readonly && (
          <button
            type="button"
            className="ibtn"
            title={t('imp.open')}
            aria-label={t('imp.openNamed', { name: skill.name })}
            onClick={() => setVerifying(skill)}
          >
            <BadgeCheck aria-hidden="true" />
          </button>
        )}
        {!skill.readonly && (
          <a
            className="ibtn sk-link"
            href={exportUrl(skill.slug)}
            download={`${skill.slug}.zip`}
            title={t('skills.export')}
            aria-label={t('skills.exportNamed', { name: skill.name })}
          >
            <Download aria-hidden="true" />
          </a>
        )}
        {!skill.readonly && (
          <button
            type="button"
            className="ibtn"
            disabled={busy === skill.slug}
            title={t('skills.delete')}
            aria-label={t('skills.deleteNamed', { name: skill.name })}
            onClick={() => void remove(skill)}
          >
            <Trash2 aria-hidden="true" />
          </button>
        )}
      </div>
    );
  }

  /** "Used 3 times, last on …", "not seen in use" and the number of reference files. */
  function usage(skill: SkillSummary) {
    return (
      <>
        {skill.uses > 0 && skill.last_used
          ? t('skills.usedLast', { count: skill.uses, when: formatDate(new Date(skill.last_used * 1000)) })
          : skill.stale && (
              <em className="sk-stale" title={t('skills.staleHint')}>
                {t('skills.stale')}
              </em>
            )}
        {skill.references.length > 0 && <span>{t('skills.refs', { count: skill.references.length })}</span>}
      </>
    );
  }

  // v0.1.10 (doc 07 section 10): on a computer or tablet the skills are one shared table; a
  // phone has one row per skill, and a sheet with the description and the actions (v0.1.29).
  const columns: Column<SkillSummary>[] = [
    {
      id: 'name',
      header: t('skills.col.name'),
      sort: (s) => `${s.group}\u0000${s.name}`,
      cell: (skill) => (
        <div className="sk-cell">
          <div className="sk-title">
            <b title={skill.name}>{skill.name}</b>
            <code className="muted">{skill.slug}</code>
            {skill.readonly && <span className="sbadge brand plain">{t('skills.system')}</span>}
          </div>
          <p className="sk-desc1" title={skill.description}>
            {skill.description}
          </p>
          {(skill.references.length > 0 || (skill.uses > 0 && skill.last_used) || skill.stale) && (
            <p className="muted sk-meta sk-meta-cell">{usage(skill)}</p>
          )}
        </div>
      ),
    },
    ...(group === null
      ? [
          {
            id: 'group',
            header: t('skills.col.group'),
            width: '120px',
            secondary: true,
            sort: (s: SkillSummary) => s.group,
            cell: (s: SkillSummary) => s.group,
          },
        ]
      : []),
    {
      id: 'tools',
      header: t('skills.col.tools'),
      width: '236px',
      align: 'end',
      cell: (skill) => renderActions(skill),
    },
  ];
  const tableRows = groups.flatMap(([, rows]) => rows);

  const byChat = () => void navigate('/chat', { state: { draft: t('skills.byChatDraft') } });
  const picker = (
    <input
      ref={importInput}
      type="file"
      hidden
      accept={IMPORT_TYPES}
      data-testid="skill-import"
      onChange={(e) => {
        const file = e.target.files?.[0];
        e.target.value = '';
        if (file) void pickImport(file);
      }}
    />
  );
  const dialogs = (
    <>
      {editing && (
        <SkillEditor
          editing={editing}
          groups={[...new Set((skills ?? []).map((s) => s.group))]}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            void load();
          }}
        />
      )}
      {preview && (
        <ImportDialog
          preview={preview}
          onClose={() => setPreview(null)}
          onDone={(name, enabled) => {
            setPreview(null);
            setNotice(null);
            undo.push({ text: t(enabled ? 'skills.import.done' : 'skills.import.doneOff', { name }) });
            void load();
          }}
        />
      )}
      {auditing && <AuditPanel onClose={() => setAuditing(false)} />}
      {improving && (
        <ImproveDialog slug={improving.slug} name={improving.name} onClose={() => setImproving(null)} />
      )}
      {verifying && (
        <VerifiedDialog slug={verifying.slug} name={verifying.name} onClose={() => setVerifying(null)} />
      )}
      <UndoToasts undo={undo} />
    </>
  );

  if (phone) {
    const read = skills?.find((s) => s.slug === reading) ?? null;
    return (
      <section className="page">
        <PhoneHead search={{ value: query, onChange: setQuery, label: t('skills.search') }}>
          <BarButton icon={Plus} main label={t('skills.add')} onClick={() => setAdding(true)} />
        </PhoneHead>
        <PageNote text={t('skills.help')}>{null}</PageNote>
        {skills !== null && skills.length > 0 ? (
          <>
            <PageNote text={t('skills.count', { on, total })}>{null}</PageNote>
            <PhoneChips
              label={t('skills.groups')}
              value={group ?? ''}
              onChange={(id) => setGroup(id === '' ? null : id)}
              chips={[{ id: '', label: t('skills.all'), count: total }, ...allGroups.map(([id, count]) => ({ id, label: id, count }))]}
            />
          </>
        ) : null}
        {failed ?? notice ? (
          <Said>
            <p className="error" role="alert">
              {failed ?? notice}
            </p>
          </Said>
        ) : null}
        {skills === null && !failed ? (
          <p className="ph-empty" role="status">
            {t('common.loading')}
          </p>
        ) : null}
        {skills !== null && groups.length === 0 ? (
          <p className="ph-empty">{t(skills.length === 0 ? 'skills.empty' : 'skills.noMatch')}</p>
        ) : null}
        <PhoneSkills
          key={group ?? ''}
          skills={tableRows}
          busy={busy}
          onOpen={(skill) => setReading(skill.slug)}
          onSwitch={(skill, enabled) => void run(skill.slug, () => setSkillEnabled(skill.slug, enabled))}
        />
        {picker}
        {adding ? (
          <ActionSheet
            title={t('skills.add')}
            onClose={() => setAdding(false)}
            items={[
              { icon: MessageSquarePlus, label: t('skills.byChat'), onSelect: byChat },
              { icon: FilePlus2, label: t('skills.phone.write'), onSelect: () => setEditing({ mode: 'new' }) },
              { icon: Upload, label: t('skills.import.button'), onSelect: () => importInput.current?.click() },
              { icon: Store, label: t('skills.phone.store'), to: '/store' },
            ]}
          />
        ) : null}
        {read ? (
          <SkillSheet
            skill={read}
            busy={busy === read.slug}
            usage={usage(read)}
            onClose={() => setReading(null)}
            onAudit={owner && read.slug === AUDIT_SKILL && read.enabled ? () => setAuditing(true) : undefined}
            onEdit={() => void edit(read.slug)}
            onCopy={() => copy(read)}
            onImprove={() => setImproving(read)}
            onVerify={() => setVerifying(read)}
            onRemove={() => void remove(read)}
          />
        ) : null}
        {dialogs}
      </section>
    );
  }

  return (
    <section className="page sk-page">
      <div className="sk-toolbar">
        <label className="sk-search">
          <Search aria-hidden="true" />
          <span className="visually-hidden">{t('skills.search')}</span>
          <input
            type="search"
            value={query}
            maxLength={200}
            placeholder={t('skills.search')}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <span className="muted">{t('skills.count', { on, total })}</span>
        <span className="spacer" />
        {/* The three buttons stay together when the bar wraps (v0.1.10). */}
        <div className="sk-btns">
          <button
            type="button"
            className="secondary sk-btn"
            onClick={byChat}
          >
            <MessageSquarePlus aria-hidden="true" />
            {t('skills.byChat')}
          </button>
          <button type="button" className="secondary sk-btn" onClick={() => importInput.current?.click()}>
            <Upload aria-hidden="true" />
            {t('skills.import.button')}
          </button>
          {picker}
          <button type="button" className="sk-btn" onClick={() => setEditing({ mode: 'new' })}>
            <FilePlus2 aria-hidden="true" />
            {t('skills.add')}
          </button>
        </div>
      </div>
      {/* v0.1.10: the long explanation is folded, like the other screens' "Tìm hiểu thêm". */}
      <details className="sk-help">
        <summary>{t('common.learnMore')}</summary>
        <p className="muted">{t('skills.help')}</p>
      </details>

      {failed && (
        <p className="error" role="alert">
          {failed}
        </p>
      )}
      {notice && (
        <p className="error" role="alert">
          {notice}
        </p>
      )}
      {skills === null && !failed && (
        <p className="muted" role="status">
          {t('common.loading')}
        </p>
      )}
      {skills !== null && skills.length === 0 && <p className="muted">{t('skills.empty')}</p>}

      {skills !== null && skills.length > 0 && (
        <div className="sk-layout">
          <nav className="sk-groups" aria-label={t('skills.groups')}>
            <button type="button" aria-pressed={group === null} onClick={() => setGroup(null)}>
              <span>{t('skills.all')}</span>
              <span className="muted">{skills.length}</span>
            </button>
            {allGroups.map(([name, count]) => (
              <button key={name} type="button" aria-pressed={group === name} onClick={() => setGroup(name)}>
                <span>{name}</span>
                <span className="muted">{count}</span>
              </button>
            ))}
          </nav>
          <div className="sk-lists">
            {groups.length === 0 && <p className="muted">{t('skills.noMatch')}</p>}
            {groups.length > 0 && (
              <DataTable<SkillSummary>
                id="skills"
                label={t('skills.tableLabel')}
                columns={columns}
                rows={tableRows}
                rowKey={(s) => s.slug}
                rowClass={(s) => (s.enabled ? '' : 'sk-row-off')}
                pageSize={100}
                defaultSort={{ id: 'name', dir: 'asc' }}
              />
            )}
          </div>
        </div>
      )}

      {dialogs}
    </section>
  );
}

/** The skills on a phone: the name, what it is for, the switch. */
function PhoneSkills({
  skills,
  busy,
  onOpen,
  onSwitch,
}: {
  skills: readonly SkillSummary[];
  busy: string | null;
  onOpen: (skill: SkillSummary) => void;
  onSwitch: (skill: SkillSummary, on: boolean) => void;
}) {
  const { t } = useTranslation();
  const { part, more } = usePart(skills);
  return (
    <>
      <ul className="ph-list">
        {part.map((skill) => (
          <PhoneItem
            key={skill.slug}
            mark={<Sparkles className={skill.enabled ? undefined : 'quiet'} aria-hidden="true" />}
            title={skill.name}
            sub={skill.description}
            onOpen={() => onOpen(skill)}
            right={
              <PhoneSwitch
                label={t('skills.enabledFor', { name: skill.name })}
                checked={skill.enabled}
                disabled={busy === skill.slug}
                onChange={(on) => onSwitch(skill, on)}
              />
            }
          />
        ))}
      </ul>
      {more}
    </>
  );
}

/** One skill on a phone: the whole description, how it is used, and what can be done with it. */
function SkillSheet({
  skill,
  busy,
  usage,
  onClose,
  onAudit,
  onEdit,
  onCopy,
  onImprove,
  onVerify,
  onRemove,
}: {
  skill: SkillSummary;
  busy: boolean;
  usage: ReactNode;
  onClose: () => void;
  onAudit?: () => void;
  onEdit: () => void;
  onCopy: () => void;
  onImprove: () => void;
  onVerify: () => void;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  const items: SheetEntry[] = [];
  if (onAudit) items.push({ icon: ShieldCheck, label: t('audit.open'), onSelect: onAudit });
  if (skill.readonly) items.push({ icon: Copy, label: t('skills.copy'), disabled: busy, onSelect: onCopy });
  else {
    items.push(
      { icon: Pencil, label: t('skills.edit'), onSelect: onEdit },
      { icon: FlaskConical, label: t('skills.improve.open'), onSelect: onImprove },
      { icon: BadgeCheck, label: t('imp.open'), onSelect: onVerify },
      { icon: Download, label: t('skills.export'), onSelect: () => saveSkillFile(skill.slug) },
      '-',
      { icon: Trash2, label: t('skills.delete'), danger: true, disabled: busy, onSelect: onRemove },
    );
  }
  return (
    <Sheet title={skill.name} onClose={onClose}>
      <p className="sheet-text">{skill.description}</p>
      <p className="sheet-note sk-meta">
        <span>{skill.readonly ? t('skills.system') : skill.group}</span>
        {usage}
      </p>
      <SheetRows items={items} onClose={onClose} />
    </Sheet>
  );
}

/** The browser saves the .zip, as the download link of the table does. */
function saveSkillFile(slug: string) {
  const link = document.createElement('a');
  link.href = exportUrl(slug);
  link.download = `${slug}.zip`;
  link.click();
}

function Dialog(props: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  foot: ReactNode;
  first: RefObject<HTMLElement | null>;
  unsaved?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <SheetDialog icon={Sparkles} closeLabel={t('skills.close')} box="sk-dialog" body="sk-dialog-body" footClass="sk-dialog-foot" {...props} />
  );
}

function SkillEditor({
  editing,
  groups,
  onClose,
  onSaved,
}: {
  editing: Editing;
  groups: string[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const { t } = useTranslation();
  const start = editing.mode === 'edit' ? editing.skill : null;
  const kept = `skill.${start?.slug ?? 'new'}`;
  const [name, setName] = useKept(`${kept}.name`, start?.name ?? '');
  const [group, setGroup] = useKept(`${kept}.group`, start?.group ?? t('skills.defaultGroup'));
  const [description, setDescription] = useKept(`${kept}.description`, start?.description ?? '');
  const [body, setBody] = useKept(`${kept}.body`, start?.body ?? t('skills.bodyTemplate'));
  const unsaved =
    name !== (start?.name ?? '') ||
    group !== (start?.group ?? t('skills.defaultGroup')) ||
    description !== (start?.description ?? '') ||
    body !== (start?.body ?? t('skills.bodyTemplate'));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`${kept}.error`, null);
  const first = useRef<HTMLInputElement>(null);
  const listId = useId();
  const tooLong = description.trim().length > DESC_MAX;
  const formRef = useRef<HTMLFormElement>(null);
  const [nameError, setNameError] = useKeptNote<string | null>(`${kept}.nameError`, null);
  const [descError, setDescError] = useKeptNote<string | null>(`${kept}.descError`, null);

  async function save() {
    // UI-045: Save stays pressable; a missing field gets a line under it and the cursor.
    const nameMissing = !name.trim()
      ? t('common.form.required', { field: t('skills.form.name') })
      : null;
    const descMissing = !description.trim()
      ? t('common.form.required', { field: t('skills.form.description') })
      : null;
    setNameError(nameMissing);
    setDescError(descMissing);
    if (nameMissing || descMissing || tooLong) {
      focusFirstInvalid(formRef.current);
      return;
    }
    setSaving(true);
    setError(null);
    const input = {
      name: name.trim(),
      group: group.trim() || t('skills.defaultGroup'),
      description: description.trim(),
      body,
    };
    try {
      if (start) await updateSkill(start.slug, { ...input, base_hash: start.content_hash });
      else await createSkill(input);
      onSaved();
    } catch (err) {
      setError(message(err));
      setSaving(false);
    }
  }

  return (
    <Dialog
      title={start ? t('skills.editTitle', { name: start.name }) : t('skills.newTitle')}
      unsaved={unsaved}
      onClose={onClose}
      first={first}
      foot={
        <>
          <button type="button" className="secondary" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={() => void save()}
          >
            {saving ? t('skills.saving') : t('skills.save')}
          </button>
        </>
      }
    >
      <form
        ref={formRef}
        className="sk-form"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        {start?.from_store && (
          <p className="muted" role="note">
            {t('skills.fromStore')}
          </p>
        )}
        <div className="field-wrap">
          <label>
            <span>
              {t('skills.fields.name')}
              <RequiredMark />
            </span>
            <input
              ref={first}
              value={name}
              maxLength={80}
              aria-required="true"
              {...invalidProps('sk-name-error', nameError)}
              onChange={(e) => {
                setName(e.target.value);
                if (nameError) setNameError(null);
              }}
            />
          </label>
          <FieldError id="sk-name-error" text={nameError} />
        </div>
        <label>
          {t('skills.fields.group')}
          <input value={group} maxLength={60} list={listId} onChange={(e) => setGroup(e.target.value)} />
          <datalist id={listId}>
            {groups.map((g) => (
              <option key={g} value={g} />
            ))}
          </datalist>
        </label>
        <div className="field-wrap">
          <label>
            <span>
              {t('skills.fields.description')}
              <RequiredMark />
            </span>
            <textarea
              value={description}
              rows={3}
              maxLength={4000}
              aria-required="true"
              aria-invalid={descError || tooLong ? true : undefined}
              aria-describedby={descError ? 'sk-desc-error' : 'sk-desc-hint'}
              onChange={(e) => {
                setDescription(e.target.value);
                if (descError) setDescError(null);
              }}
            />
          </label>
          <FieldError id="sk-desc-error" text={descError} />
          <small id="sk-desc-hint" className={tooLong ? 'error' : 'muted'}>
            {t('skills.fields.descriptionHint', { count: description.trim().length, max: DESC_MAX })}
          </small>
        </div>
        <label>
          {t('skills.fields.body')}
          <textarea
            className="sk-body"
            value={body}
            rows={14}
            maxLength={200000}
            onChange={(e) => setBody(e.target.value)}
          />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
    </Dialog>
  );
}

function ImportDialog({
  preview,
  onClose,
  onDone,
}: {
  preview: ImportPreview;
  onClose: () => void;
  onDone: (name: string, enabled: boolean) => void;
}) {
  const { t } = useTranslation();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const first = useRef<HTMLButtonElement>(null);
  const [replace, setReplace] = useState(false);
  const refs = Object.keys(preview.references);
  const scripts = refs.filter((r) => SCRIPT_FILE.test(r));
  const blocked = !preview.name || !preview.description || Boolean(preview.problem);

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const saved = await confirmImport(preview, replace && preview.exists);
      onDone(preview.name, saved.enabled !== false);
    } catch (err) {
      setError(message(err));
      setSaving(false);
    }
  }

  return (
    <Dialog
      title={t('skills.import.title')}
      onClose={onClose}
      first={first}
      foot={
        <>
          <button type="button" className="secondary" ref={first} onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="button" disabled={saving || blocked} onClick={() => void save()}>
            {saving ? t('skills.saving') : t('skills.import.confirm')}
          </button>
        </>
      }
    >
      <dl className="sk-preview">
        <dt>{t('skills.fields.name')}</dt>
        <dd>{preview.name || <span className="error">{t('skills.import.noName')}</span>}</dd>
        <dt>{t('skills.fields.group')}</dt>
        <dd>{preview.group}</dd>
        <dt>{t('skills.fields.description')}</dt>
        <dd>{preview.description || <span className="error">{t('skills.import.noDescription')}</span>}</dd>
        {refs.length > 0 && (
          <>
            <dt>{t('skills.import.refs')}</dt>
            <dd>{refs.join(', ')}</dd>
          </>
        )}
        {preview.skipped.length > 0 && (
          <>
            <dt>{t('skills.import.skipped')}</dt>
            <dd className="muted">{preview.skipped.join(', ')}</dd>
          </>
        )}
      </dl>
      {preview.problem && (
        <p className="error" role="alert">
          {preview.problem}
        </p>
      )}
      {preview.exists && (
        <label className="sk-replace">
          <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} />
          {t('skills.import.replace', { slug: preview.slug })}
        </label>
      )}
      {preview.system && <p className="muted">{t('skills.import.systemName', { slug: preview.slug })}</p>}
      {scripts.length > 0 && (
        <p className="sk-import-code" role="note">
          {t('skills.import.scripts', { count: scripts.length, files: scripts.join(', ') })}
        </p>
      )}
      <p className="muted">{t('skills.import.note')}</p>
      <pre className="sk-body-preview">{preview.body.slice(0, 4000)}</pre>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}
