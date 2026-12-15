// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Project menu above the chat list (feedback 26/11, after the sample source's project groups):
// show every chat, the chats outside projects, or one project's chats; create a project in
// place; open the chosen project's page for its instructions, documents and settings.
//
// The menu is a native <select> under a custom face, like the provider menu under the chat box.
import { CircleDashed, ExternalLink, FolderPlus, Layers } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { Project } from '../features/projects/api';
import { ProjectTile } from '../features/projects/common';
import { Dropdown, type DropdownOption } from '../ui/Dropdown';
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
  const [creating, setCreating] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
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
