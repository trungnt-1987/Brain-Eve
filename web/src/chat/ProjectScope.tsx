// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Project menu above the chat list (feedback 26/11, after the sample source's project groups):
// show every chat, the chats outside projects, or one project's chats; create a project in
// place; open the chosen project's page for its instructions, documents and settings.
//
// The menu is a native <select> under a custom face, like the provider menu under the chat box.
import { ChevronDown, CircleDashed, ExternalLink, FolderPlus, Layers } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { Project } from '../features/projects/api';
import { ProjectTile } from '../features/projects/common';
import { Dropdown, type DropdownOption } from '../ui/Dropdown';
import { ActionSheet } from '../ui/Sheet';
import { useKept } from '../ui/useKept';
import { usePhone } from '../ui/usePhone';
import { NameSheet } from '../ui/phoneKit';
import '../features/projects/projects.css';

/** "all" = every chat, "none" = chats outside projects, otherwise a project id. */
export type ChatScope = string;

interface Props {
  projects: Project[];
  scope: ChatScope;
  disabled: boolean;
  onScope: (scope: ChatScope) => void;
  onCreate: (name: string) => Promise<boolean>;
  onOpenProject: (id: string) => void;
}

export function ProjectScope({ projects, scope, disabled, onScope, onCreate, onOpenProject }: Props) {
  const { t } = useTranslation();
  const phone = usePhone();
  // A computer asks for the name in place, a phone in a sheet: each keeps its own over a turn.
  const [creating, setCreating] = useKept<string | null>(`chat.scope.new.${phone ? 'sheet' : 'row'}`, null);
  const [saving, setSaving] = useState(false);
  const [picking, setPicking] = useState(false);
  const chosen = projects.find((p) => p.id === scope);
  const options: DropdownOption[] = [
    { value: 'all', label: t('chat.scope.all'), icon: <Layers aria-hidden="true" /> },
    { value: 'none', label: t('chat.scope.none'), icon: <CircleDashed aria-hidden="true" /> },
    ...projects.map((p) => ({
      value: p.id,
      label: t('chat.scope.count', { name: p.name, count: p.chats }),
      icon: <ProjectTile icon={p.icon} color={p.color} size="sm" />,
      group: t('chat.scope.projects'),
    })),
  ];

  // A chip that opens the list as a sheet; a chosen project gets a second chip to its own page.
  if (phone) {
    const scopeName = chosen?.name ?? t(scope === 'none' ? 'chat.scope.none' : 'chat.scope.all');
    return (
      <>
        <button
          type="button"
          className={`ph-chip${chosen || scope === 'none' ? ' on' : ''}`}
          aria-haspopup="dialog"
          aria-label={`${t('chat.scope.label')}: ${scopeName}`}
          disabled={disabled}
          onClick={() => setPicking(true)}
        >
          {scopeName}
          <ChevronDown aria-hidden="true" />
        </button>
        {chosen && (
          <button type="button" className="ph-chip" aria-label={t('chat.scope.open', { name: chosen.name })} onClick={() => onOpenProject(chosen.id)}>
            <ExternalLink aria-hidden="true" />
            {t('chat.phone.openProject')}
          </button>
        )}
        {picking && (
          <ActionSheet
            title={t('chat.scope.label')}
            onClose={() => setPicking(false)}
            items={[
              { icon: Layers, label: t('chat.scope.all'), checked: !chosen && scope !== 'none', onSelect: () => onScope('all') },
              { icon: CircleDashed, label: t('chat.scope.none'), checked: scope === 'none', onSelect: () => onScope('none') },
              ...projects.map((p) => ({
                id: p.id,
                mark: <ProjectTile icon={p.icon} color={p.color} size="sm" />,
                label: t('chat.scope.count', { name: p.name, count: p.chats }),
                checked: p.id === scope,
                onSelect: () => onScope(p.id),
              })),
              '-' as const,
              { icon: FolderPlus, label: t('chat.scope.create'), onSelect: () => setCreating('') },
            ]}
          />
        )}
        {creating !== null && (
          <NameSheet
            title={t('chat.scope.create')}
            label={t('chat.scope.nameLabel')}
            placeholder={t('chat.scope.namePlaceholder')}
            start=""
            max={120}
            action={t('chat.scope.createSave')}
            text={creating}
            onText={setCreating}
            onClose={() => setCreating(null)}
            onSave={(name) => void onCreate(name).then((ok) => ok && setCreating(null))}
          />
        )}
      </>
    );
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    const name = creating?.trim();
    if (!name || saving) return;
    setSaving(true);
    const ok = await onCreate(name);
    setSaving(false);
    if (ok) setCreating(null);
  }

  if (creating !== null) {
    return (
      <form className="cx-scope-new" onSubmit={(e) => void create(e)}>
        <label className="visually-hidden" htmlFor="cx-scope-name">
          {t('chat.scope.nameLabel')}
        </label>
        <input
          id="cx-scope-name"
          value={creating}
          maxLength={120}
          autoFocus
          placeholder={t('chat.scope.namePlaceholder')}
          onChange={(e) => setCreating(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Escape') setCreating(null);
          }}
        />
        <div className="cx-scope-new-actions">
          <button type="submit" className="cx-scope-save" disabled={!creating.trim() || saving}>
            {t('chat.scope.createSave')}
          </button>
          <button type="button" onClick={() => setCreating(null)}>
            {t('common.cancel')}
          </button>
        </div>
      </form>
    );
  }

  return (
    <div className="cx-scope">
      <Dropdown
        className="cx-scope-pick"
        ariaLabel={t('chat.scope.label')}
        value={chosen ? chosen.id : scope === 'none' ? 'none' : 'all'}
        options={options}
        disabled={disabled}
        onChange={onScope}
        action={{ label: t('chat.scope.new'), icon: <FolderPlus aria-hidden="true" />, onSelect: () => setCreating('') }}
      />
      {chosen && (
        <button
          type="button"
          className="cx-icon"
          onClick={() => onOpenProject(chosen.id)}
          aria-label={t('chat.scope.open', { name: chosen.name })}
          title={t('chat.scope.open', { name: chosen.name })}
        >
          <ExternalLink aria-hidden="true" />
        </button>
      )}
      <button
        type="button"
        className="cx-icon"
        onClick={() => setCreating('')}
        disabled={disabled}
        aria-label={t('chat.scope.create')}
        title={t('chat.scope.create')}
      >
        <FolderPlus aria-hidden="true" />
      </button>
    </div>
  );
}
