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
import { useTwoFactorOn } from '../../auth/twoFactor';
import { StepUpField, stepUpReady } from '../../components/StepUpField';
import { EFFORT_LEVELS, modelsOf } from '../../chat/ComposerTools';
import {
  patchProject,
  type Project,
  type ProjectPatch,
  type ProjectsMeta,
  type ToolModeSetting,
  trashProject,
} from './api';
import { PROJECT_ICONS, ProjectTile, projectError } from './common';
import { PageNote } from '../../shell/phone/PhoneBar';
import { PhoneFold, PhoneItem, PhoneSelect, PhoneSwitch, PhoneWarn } from '../../ui/phoneKit';
import { Said, Sheet } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';

// No 'full': it asks nothing, so it is picked in each chat, never kept on a project.
const TOOL_MODES: ToolModeSetting[] = ['off', 'readonly', 'safe'];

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
  const twoFactor = useTwoFactorOn();
  const phone = usePhone();
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const kept = `project.${project.id}`;
  const [name, setName] = useKept(`${kept}.name`, project.name);
  const [description, setDescription] = useKept(`${kept}.description`, project.description);
  const [icon, setIcon] = useKept(`${kept}.icon`, project.icon);
  const [color, setColor] = useKept(`${kept}.color`, project.color);
  const [status, setStatus] = useKeptNote<string | null>(`${kept}.status`, null);
  // Kept over a turn of the phone: an answer that comes later is said in the screen drawn since.
  const [error, setError] = useKept<string | null>(`${kept}.error`, null);
  const [trashing, setTrashing] = useKept(`${kept}.trashing`, false);
  const [trashError, setTrashError] = useKeptNote<string | null>(`${kept}.trashError`, null);
  const [code, setCode] = useKept(`${kept}.trashCode`, '');
  const [busy, setBusy] = useState(false);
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
    setError(null);
    try {
      const next = await patchProject(project.id, patch);
      onSaved(next);
      setError(null);
      setStatus(saved ? t('projects.settings.saved') : null);
      return true;
    } catch (err) {
      setStatus(null);
      setError(projectError(err, t));
      return false;
    }
  }

  async function saveGeneral(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return false;
    return apply({ name: name.trim(), description: description.trim(), icon, color });
  }

  async function confirmTrash(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setTrashError(null);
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

  function dropGeneral() {
    setName(project.name);
    setDescription(project.description);
    setIcon(project.icon);
    setColor(project.color);
  }

  const general = (
    <>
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
    </>
  );

  if (phone) {
    return (
      <>
        <PageNote
          text={
            <>
              <p>{t('projects.settings.providerHelp')}</p>
              <p>
                <b>{t('projects.settings.memoryOnly')}</b>: {t('projects.settings.memoryOnlyHelp')}
              </p>
            </>
          }
        >
          {null}
        </PageNote>
        {error && (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        )}
        <p className="visually-hidden" role="status">
          {status}
        </p>
        <ul className="ph-list">
          <PhoneFold
            title={t('projects.phone.look')}
            value={<ProjectTile icon={project.icon} color={project.color} size="sm" />}
            unsaved={generalChanged}
            onLeave={dropGeneral}
          >
            {(close) => (
              <form
                className="ph-form"
                onSubmit={(e) => {
                  // Refused: the sheet stays with the text and says why.
                  void saveGeneral(e).then((saved) => saved && close());
                }}
              >
                {general}
                <button type="submit" disabled={!generalChanged || !name.trim()}>
                  {t('projects.settings.saveGeneral')}
                </button>
              </form>
            )}
          </PhoneFold>
          <PhoneSelect
            title={t('projects.settings.provider')}
            value={project.provider ?? ''}
            options={[
              { value: '', label: t('projects.settings.providerDefault') },
              ...providers
                .filter((e) => e.configured || e.id === project.provider)
                .map((e) => ({ value: e.id, label: e.label, sub: e.configured ? undefined : t('chat.notConfigured'), disabled: !e.configured })),
            ]}
            onChange={(id) => void apply({ provider: id || null })}
          />
          {card?.configured && (
            <PhoneSelect
              title={t('projects.settings.projectModel')}
              value={project.model ?? ''}
              options={[
                { value: '', label: t('projects.settings.modelDefault', { model: card.default_model }) },
                ...modelsOf(card)
                  .filter((m) => m !== card.default_model)
                  .concat(project.model && !modelsOf(card).includes(project.model) ? [project.model] : [])
                  .map((m) => ({ value: m, label: m })),
              ]}
              onChange={(m) => void apply({ model: m || null })}
            />
          )}
          {card?.configured && card.effort && (
            <PhoneSelect
              title={t('projects.settings.projectEffort')}
              value={project.effort ?? ''}
              options={[
                { value: '', label: t('projects.settings.effortCard') },
                ...EFFORT_LEVELS.map((level) => ({ value: level as string, label: t(`chat.effort.levels.${level}`) })),
              ]}
              onChange={(level) => void apply({ effort: level || null })}
            />
          )}
          <PhoneSelect
            title={t('projects.settings.toolMode')}
            value={project.tool_mode ?? ''}
            options={[
              { value: '', label: t('projects.settings.toolDefault') },
              ...TOOL_MODES.map((mode) => ({ value: mode as string, label: t(`chat.toolModes.${mode}`) })),
            ]}
            onChange={(mode) => void apply({ tool_mode: (mode || null) as ToolModeSetting | null })}
          />
          <PhoneItem
            title={t('projects.settings.memoryOnly')}
            right={
              <PhoneSwitch
                label={t('projects.settings.memoryOnly')}
                checked={project.memory_only}
                onChange={(on) => void apply({ memory_only: on })}
              />
            }
          />
        </ul>
        {card && !card.configured && <PhoneWarn text={t('projects.settings.cardOff', { name: card.label })} />}
        <h2 className="ph-h">{t('projects.settings.danger')}</h2>
        <ul className="ph-list">
          <PhoneItem className="danger" icon={Trash2} title={t('projects.settings.trash')} onOpen={() => setTrashing(true)} />
        </ul>
        {trashing && (
          <Sheet
            title={t('projects.settings.totpTitle', { name: project.name })}
            className="fold"
            onClose={() => {
              setTrashing(false);
              setTrashError(null);
              setCode('');
            }}
          >
            <form className="ph-form" onSubmit={(e) => void confirmTrash(e)}>
              <p className="muted">{t('projects.settings.dangerHelp', { days: meta?.trash_days ?? 30 })}</p>
              <StepUpField className="field" autoFocus codeLabel={t('projects.settings.totpLabel')} value={code} onChange={setCode} />
              {trashError && (
                <p className="error" role="alert">
                  {trashError}
                </p>
              )}
              <button type="submit" className="btn-danger" disabled={busy || !stepUpReady(code, twoFactor)}>
                {t('projects.settings.confirm')}
              </button>
            </form>
          </Sheet>
        )}
      </>
    );
  }

  return (
    <div className="proj-pane proj-settings">
      <form className="proj-group" onSubmit={(e) => void saveGeneral(e)}>
        <h3>{t('projects.settings.general')}</h3>
        {general}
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
            <StepUpField
              className="field"
              autoFocus
              codeLabel={t('projects.settings.totpLabel')}
              value={code}
              onChange={setCode}
            />
            {trashError && (
              <p className="error" role="alert">
                {trashError}
              </p>
            )}
            <div className="proj-row">
              <span className="spacer" />
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  setTrashing(false);
                  setTrashError(null);
                }}
              >
                {t('projects.settings.cancel')}
              </button>
              <button type="submit" className="btn-danger" disabled={busy || !stepUpReady(code, twoFactor)}>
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
