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
import '../features/projects/projects.css';

/** "all" = every chat, "none" = chats outside projects, otherwise a project id. */
export type ChatScope = string;

const NEW = '__new__';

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
      <span className="cx-pick cx-scope-pick" data-disabled={disabled || undefined}>
        <span className="cx-pick-face" aria-hidden="true">
          {chosen ? (
            <ProjectTile icon={chosen.icon} color={chosen.color} size="sm" />
          ) : scope === 'none' ? (
            <CircleDashed />
          ) : (
            <Layers />
          )}
          <span className="cx-pick-text">
            {chosen ? chosen.name : t(scope === 'none' ? 'chat.scope.none' : 'chat.scope.all')}
          </span>
          <ChevronDown />
        </span>
        <select
          aria-label={t('chat.scope.label')}
          value={chosen ? chosen.id : scope === 'none' ? 'none' : 'all'}
          disabled={disabled}
          onChange={(e) => {
            if (e.target.value === NEW) setCreating('');
            else onScope(e.target.value);
          }}
        >
          <option value="all">{t('chat.scope.all')}</option>
          <option value="none">{t('chat.scope.none')}</option>
          {projects.length > 0 && (
            <optgroup label={t('chat.scope.projects')}>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {t('chat.scope.count', { name: p.name, count: p.chats })}
                </option>
              ))}
            </optgroup>
          )}
          <option value={NEW}>{t('chat.scope.new')}</option>
        </select>
      </span>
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
