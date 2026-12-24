// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Máy riêng (Ollama)" tab (round 14 E1): the host's address with Kiểm tra, the models pulled on
// it and the one Eve One uses. Pulling models and hardware-based suggestions come when a GPU
// machine is there. Written for Eve.
import { Check, RefreshCw } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { inDesktop } from '../../desktop/bridge';
import { listOllamaModels, type ModelsCard, removeEndpoint, setCardSetting } from './api';
import type { CardActions } from './CardPanel';
import { modelsError } from './common';
import { EndpointForm } from './ConnectPanel';

interface Props {
  card: ModelsCard;
  run: CardActions['run'];
  setPage: CardActions['setPage'];
  busy: boolean;
  /** The address put in the box while none is saved. */
  suggested: string | null;
}

const INSTALL = 'curl -fsSL https://ollama.com/install.sh | sh';

/** The host of a suggested address when it is a Docker bridge (not this machine), else null. */
export function bridgeHost(suggested: string | null): string | null {
  try {
    const host = new URL(suggested ?? '').hostname;
    return host && host !== 'localhost' && host !== '127.0.0.1' ? host : null;
  } catch {
    return null;
  }
}

/** Steps to install Ollama and let Eve reach it (the sample's "Local Model" guide). */
function OllamaGuide({ suggested }: { suggested: string | null }) {
  const { t } = useTranslation();
  const host = inDesktop() ? null : bridgeHost(suggested);
  const override = host
    ? `sudo mkdir -p /etc/systemd/system/ollama.service.d && printf '[Service]\\nEnvironment="OLLAMA_HOST=${host}:11434"\\n' | sudo tee /etc/systemd/system/ollama.service.d/override.conf && sudo systemctl daemon-reload && sudo systemctl restart ollama`
    : null;
  return (
    <details className="md-guide md-guide-fold">
      <summary>{t('models.ollama.guideTitle')}</summary>
      <ol>
        <li>
          {inDesktop() ? (
            <a href="https://ollama.com/download/windows" target="_blank" rel="noreferrer">
              {t('desktop.ollamaInstall')}
            </a>
          ) : (
            <>
              {t('models.ollama.guideInstall')}
              <pre>{INSTALL}</pre>
            </>
          )}
        </li>
        {override && (
          <li>
            {t('models.ollama.guideHost', { host })}
            <pre>{override}</pre>
          </li>
        )}
        <li>{t('models.ollama.guideConnect')}</li>
        <li>{t('models.ollama.guideModel')}</li>
      </ol>
      {override && (
        <div className="muted small">
          {t('models.ollama.guideFail')}
          <pre>ss -ltnp | grep 11434</pre>
        </div>
      )}
    </details>
  );
}

export function OllamaTab({ card, run, setPage, busy, suggested }: Props) {
  const { t } = useTranslation();
  const [models, setModels] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      setModels(await listOllamaModels());
    } catch (err) {
      setModels(null);
      setError(modelsError(err, t));
    }
  }, [t]);

  useEffect(() => {
    if (!card.connected) return;
    let active = true;
    listOllamaModels()
      .then((names) => {
        if (active) setModels(names);
      })
      .catch((err: unknown) => {
        if (active) setError(modelsError(err, t));
      });
    return () => {
      active = false;
    };
  }, [card.connected, card.endpoint, t]);

  const current = card.model ?? card.default_model;

  return (
    <section className="md-section" aria-labelledby="md-ollama-title">
      <h3 id="md-ollama-title">{t('models.ollama.title')}</h3>
      <p className="muted">{t('models.ollama.help')}</p>
      {card.connected && !editing ? (
        <div className="md-ollama">
          <p className="md-where">
            <span className="md-dot md-dot-using" aria-hidden="true" />
            {card.endpoint}
            <span className="md-kind">{t('models.connected')}</span>
          </p>
          <div className="md-row-actions">
            <button type="button" className="secondary" disabled={busy} onClick={() => setEditing(true)}>
              {t('models.gateway.edit')}
            </button>
            {asking ? (
              <span className="md-confirm" role="group">
                <span>{t('models.ollama.removeAsk')}</span>
                <button type="button" className="btn-danger" disabled={busy} onClick={() => void run(() => removeEndpoint(card.id), t('models.saved'))}>
                  {t('models.yes')}
                </button>
                <button type="button" className="secondary" onClick={() => setAsking(false)}>
                  {t('models.cancel')}
                </button>
              </span>
            ) : (
              <button type="button" className="secondary" disabled={busy} onClick={() => setAsking(true)}>
                {t('models.ollama.remove')}
              </button>
            )}
          </div>
          <div className="md-sub-row">
            <p className="md-sub">{t('models.ollama.installed')}</p>
            <button type="button" className="md-icon" aria-label={t('models.ollama.reload')} title={t('models.ollama.reload')} disabled={busy} onClick={() => void load()}>
              <RefreshCw aria-hidden="true" />
            </button>
          </div>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          {models && models.length === 0 && <p className="muted">{t('models.ollama.none')}</p>}
          {models && models.length > 0 && (
            <ul className="md-list">
              {models.map((name) => (
                <li key={name} className={name === current ? 'is-current' : undefined}>
                  <span className="md-tick" aria-hidden="true">{name === current && <Check />}</span>
                  <span className="md-list-name">{name}</span>
                  {name === current ? (
                    <span className="md-kind">{t('models.ollama.current')}</span>
                  ) : (
                    <button
                      type="button"
                      className="secondary"
                      disabled={busy}
                      onClick={() => void run(async () => setPage(await setCardSetting(card.id, { model: name, effort: card.effort })), t('models.saved'))}
                    >
                      {t('models.ollama.use')}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          <p className="muted small">{t('models.ollama.inOrder')}</p>
        </div>
      ) : (
        <>
          <OllamaGuide suggested={suggested} />
          <EndpointForm card={card} run={run} busy={busy} addressOnly suggested={suggested} onDone={() => setEditing(false)} />
        </>
      )}
    </section>
  );
}
