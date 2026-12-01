// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Project settings: name and look, provider, tool mode, memory switch, document source and the
// TOTP-confirmed move to the trash (round 5: W1, X1-X3, Y1). EVE-100 (round 14 D1): "Theo Models"
// (the order of use) or a card of its own with a model and an Effort; a card that is not
// connected any more shows a line, and the chats follow the order meanwhile.
import { Trash2 } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { type ProviderInfo, listProviders } from '../../api';
import { EFFORT_LEVELS, modelsOf } from '../../chat/ComposerTools';
import {
  patchProject,
  type Project,
  type ProjectPatch,
  type ProjectsMeta,
  type SourceAccess,
  type SourceKind,
  type ToolModeSetting,
  trashProject,
} from './api';
import { PROJECT_ICONS, projectError } from './common';

const TOOL_MODES: ToolModeSetting[] = ['off', 'readonly', 'safe', 'full'];
const SOURCES: SourceKind[] = ['server', 'gdrive', 'onedrive'];
const ACCESS: SourceAccess[] = ['read', 'readwrite', 'full'];

export function SettingsPanel({
  project,
  meta,
  onSaved,
  onTrashed,
}: {
  project: Project;
  meta: ProjectsMeta | null;
  onSaved: (project: Project) => void;
  onTrashed: () => void;
}) {
  const { t } = useTranslation();
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description);
  const [icon, setIcon] = useState(project.icon);
  const [color, setColor] = useState(project.color);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [trashing, setTrashing] = useState(false);
  const [trashError, setTrashError] = useState<string | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const driveAvailable = meta?.drive_available ?? false;
  const card = project.provider ? providers.find((e) => e.id === project.provider) : undefined;

  useEffect(() => {
    let active = true;
    listProviders()
      .then((list) => {
        if (active) setProviders(list.providers);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  async function apply(patch: ProjectPatch, saved = true) {
    try {
      const next = await patchProject(project.id, patch);
      onSaved(next);
      setError(null);
      setStatus(saved ? t('projects.settings.saved') : null);
    } catch (err) {
      setStatus(null);
      setError(projectError(err, t));
    }
  }

  function saveGeneral(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    void apply({ name: name.trim(), description: description.trim(), icon, color });
  }

  async function confirmTrash(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await trashProject(project.id, code.trim());
      onTrashed();
    } catch (err) {
      setTrashError(projectError(err, t));
      setCode('');
    } finally {
      setBusy(false);
    }
  }

  const generalChanged =
    name.trim() !== project.name || description.trim() !== project.description || icon !== project.icon || color !== project.color;

  return (
    <div className="proj-pane proj-settings">
      <form className="proj-group" onSubmit={saveGeneral}>
        <h3>{t('projects.settings.general')}</h3>
        <label className="field">
          <span>{t('projects.create.name')}</span>
          <input required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          <span>{t('projects.create.description')}</span>
          <textarea rows={2} maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <fieldset className="field">
          <legend>{t('projects.create.icon')}</legend>
          <div className="proj-icon-pick">
            {(meta?.icons ?? Object.keys(PROJECT_ICONS)).map((id) => {
              const Icon = PROJECT_ICONS[id];
              return (
                <button
                  key={id}
                  type="button"
                  className={icon === id ? 'on' : undefined}
                  aria-pressed={icon === id}
                  aria-label={t(`projects.icons.${id}`, { defaultValue: id })}
                  title={t(`projects.icons.${id}`, { defaultValue: id })}
                  onClick={() => setIcon(id)}
                >
                  {Icon ? <Icon aria-hidden="true" /> : id}
                </button>
              );
            })}
          </div>
        </fieldset>
        <fieldset className="field">
          <legend>{t('projects.create.color')}</legend>
          <div className="proj-color-pick">
            {(meta?.colors ?? []).map((id) => (
              <button
                key={id}
                type="button"
                className={`proj-c-${id}${color === id ? ' on' : ''}`}
                aria-pressed={color === id}
                aria-label={t(`projects.colors.${id}`, { defaultValue: id })}
                title={t(`projects.colors.${id}`, { defaultValue: id })}
                onClick={() => setColor(id)}
              />
            ))}
          </div>
        </fieldset>
        <div className="proj-row">
          <span className="spacer" />
          <button type="submit" disabled={!generalChanged || !name.trim()}>
            {t('projects.settings.saveGeneral')}
          </button>
        </div>
      </form>

      <div className="proj-group">
        <label className="field">
          <span>{t('projects.settings.provider')}</span>
          <select
            value={project.provider ?? ''}
            onChange={(e) => void apply({ provider: e.target.value || null })}
          >
            <option value="">{t('projects.settings.providerDefault')}</option>
            {providers
              .filter((e) => e.configured || e.id === project.provider)
              .map((e) => (
                <option key={e.id} value={e.id} disabled={!e.configured}>
                  {e.label}
                  {e.configured ? '' : ` (${t('chat.notConfigured')})`}
                </option>
              ))}
          </select>
        </label>
        <p className="muted small">{t('projects.settings.providerHelp')}</p>
        {card && !card.configured && (
          <p className="warn-text small" role="note">
            {t('projects.settings.cardOff', { name: card.label })}
          </p>
        )}
        {card?.configured && (
          <div className="proj-row proj-model-row">
            <label className="field">
              <span>{t('projects.settings.projectModel')}</span>
              <select value={project.model ?? ''} onChange={(e) => void apply({ model: e.target.value || null })}>
                <option value="">{t('projects.settings.modelDefault', { model: card.default_model })}</option>
                {modelsOf(card)
                  .filter((m) => m !== card.default_model)
                  .concat(project.model && !modelsOf(card).includes(project.model) ? [project.model] : [])
                  .map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
              </select>
            </label>
            {card.effort && (
              <label className="field">
                <span>{t('projects.settings.projectEffort')}</span>
                <select value={project.effort ?? ''} onChange={(e) => void apply({ effort: e.target.value || null })}>
                  <option value="">{t('projects.settings.effortCard')}</option>
                  {EFFORT_LEVELS.map((level) => (
                    <option key={level} value={level}>
                      {t(`chat.effort.levels.${level}`)}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
        )}
        <label className="field">
          <span>{t('projects.settings.toolMode')}</span>
          <select
            value={project.tool_mode ?? ''}
            onChange={(e) => void apply({ tool_mode: (e.target.value || null) as ToolModeSetting | null })}
          >
            <option value="">{t('projects.settings.toolDefault')}</option>
            {TOOL_MODES.map((mode) => (
              <option key={mode} value={mode}>
                {t(`chat.toolModes.${mode}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="proj-switch">
          <input
            type="checkbox"
            checked={project.memory_only}
            onChange={(e) => void apply({ memory_only: e.target.checked })}
          />
          <span>{t('projects.settings.memoryOnly')}</span>
        </label>
        <p className="muted small">{t('projects.settings.memoryOnlyHelp')}</p>
      </div>

      <fieldset className="proj-group">
        <legend>{t('projects.settings.source')}</legend>
        {SOURCES.map((kind) => (
          <label key={kind} className={kind !== 'server' && !driveAvailable ? 'is-disabled' : undefined}>
            <input
              type="radio"
              name="proj-source"
              value={kind}
              checked={project.source_kind === kind}
              disabled={kind !== 'server' && !driveAvailable}
              onChange={() => void apply({ source_kind: kind })}
            />
            {t(`projects.settings.sources.${kind}`)}
            {kind !== 'server' && !driveAvailable && <span className="tag">{t('projects.settings.soon')}</span>}
          </label>
        ))}
        {!driveAvailable && <p className="muted small">{t('projects.settings.driveLater')}</p>}
      </fieldset>

      <fieldset className="proj-group">
        <legend>{t('projects.settings.access')}</legend>
        {ACCESS.map((level) => (
          <label key={level} className={project.source_kind === 'server' ? 'is-disabled' : undefined}>
            <input
              type="radio"
              name="proj-access"
              value={level}
              checked={project.source_access === level}
              disabled={project.source_kind === 'server' || !driveAvailable}
              onChange={() => void apply({ source_access: level })}
            />
            {t(`projects.settings.accessLevels.${level}`)}
          </label>
        ))}
        <p className="muted small">{t('projects.settings.accessOnlyDrive')}</p>
        <p className="warn-text small">{t('projects.settings.accessFullWarning')}</p>
      </fieldset>

      {status && <p className="ok-text">{status}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <div className="proj-group proj-danger">
        <h3>{t('projects.settings.danger')}</h3>
        <p className="muted small">{t('projects.settings.dangerHelp', { days: meta?.trash_days ?? 30 })}</p>
        {trashing ? (
          <form className="proj-totp" onSubmit={(e) => void confirmTrash(e)}>
            <p>
              <strong>{t('projects.settings.totpTitle', { name: project.name })}</strong>
            </p>
            <label className="field">
              <span>{t('projects.settings.totpLabel')}</span>
              <input
                autoFocus
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9]{6}"
                maxLength={6}
                required
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
              />
            </label>
            {trashError && (
              <p className="error" role="alert">
                {trashError}
              </p>
            )}
            <div className="proj-row">
              <span className="spacer" />
              <button
                type="button"
                className="btn-soft"
                onClick={() => {
                  setTrashing(false);
                  setTrashError(null);
                }}
              >
                {t('projects.settings.cancel')}
              </button>
              <button type="submit" className="btn-danger" disabled={busy || code.length !== 6}>
                {t('projects.settings.confirm')}
              </button>
            </div>
          </form>
        ) : (
          <button type="button" className="btn-danger" onClick={() => setTrashing(true)}>
            <Trash2 aria-hidden="true" />
            {t('projects.settings.trash')}
          </button>
        )}
      </div>
    </div>
  );
}
