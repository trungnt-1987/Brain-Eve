// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kết nối Claude" in two steps (M12 D2-17, as in the latest ma_nguon-mau): step 1 signs in
// to claude.ai with the whole session (what runs use first), step 2 makes the long-lived token
// kept as the backup (claude.ai is already signed in, so it is one click on Authorize). When
// step 1 fails, "Dùng token thay" connects with the token alone; when step 2 fails or the owner
// leaves it, step 1 stays done and the account row offers the backup token later. Written for
// Eve, no code copied.
import { CheckCircle2, KeyRound } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { ModelsAccount, ModelsCard } from './api';
import type { CardActions } from './CardPanel';
import { ClaudeSignIn } from './ClaudeSignIn';
import { inDesktop } from '../../desktop/bridge';
import { ClaudeWindow } from '../../desktop/ClaudeWindow';
import { useKept } from '../../ui/useKept';

interface Props {
  card: ModelsCard;
  run: CardActions['run'];
  askLabel?: boolean;
  onDone: () => void;
  onCancel?: () => void;
}

export function ClaudeConnect({ card, run, askLabel = false, onDone, onCancel }: Props) {
  const { t } = useTranslation();
  const [phase, setPhase] = useKept<'login' | 'token' | 'tokenOnly'>(`models.${card.id}.phase`, 'login');
  const [saved, setSaved] = useKept<ModelsAccount | null>(`models.${card.id}.saved`, null);
  const [failed, setFailed] = useState(false);

  // Step 1 is saved already: reload the page and say so, then close the box.
  function later() {
    void run(async () => saved, t('models.login.later', { email: saved?.email ?? '' })).then(() => onDone());
  }

  // Eve for Windows: Claude Code signs in by itself, in a window of its own. A second or a named
  // account still goes through the steps below.
  if (inDesktop() && phase === 'login' && !card.connected && !askLabel) {
    return (
      <div className="md-steps">
        <p className="muted small">{t('desktop.first.claudeHelp')}</p>
        <ClaudeWindow onDone={() => void run(async () => undefined, t('desktop.first.claudeDone')).then(onDone)} />
        <div className="md-row-actions">
          <button type="button" className="secondary" onClick={() => setPhase('tokenOnly')}>
            <KeyRound aria-hidden="true" />
            {t('models.login.useToken')}
          </button>
        </div>
      </div>
    );
  }

  if (phase === 'tokenOnly') {
    return (
      <div className="md-steps">
        <p className="md-sub">{t('models.login.tokenOnly')}</p>
        <ClaudeSignIn card={card} run={run} askLabel={askLabel} autoStart onDone={onDone} onCancel={onCancel ?? (() => setPhase('login'))} />
      </div>
    );
  }

  if (phase === 'token' && saved) {
    return (
      <div className="md-steps">
        <p className="md-step-done" role="status">
          <CheckCircle2 aria-hidden="true" />
          {t('models.login.step1Done', { email: saved.email ?? '', plan: saved.plan || t('models.login.noPlan') })}
        </p>
        <p className="md-sub">{t('models.login.step2')}</p>
        <p className="muted small">{t('models.login.step2Help')}</p>
        <ClaudeSignIn card={card} run={run} account={saved} autoStart onDone={onDone} onCancel={later} onFailed={() => setFailed(true)} />
        {failed && <p className="muted small">{t('models.login.step2Failed')}</p>}
        <div className="md-row-actions">
          <button type="button" className="secondary" onClick={later}>
            {t('models.login.skip')}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="md-steps">
      <p className="md-sub">{t('models.login.step1')}</p>
      <p className="muted small">{t('models.login.help')}</p>
      <ClaudeSignIn
        card={card}
        run={run}
        step="login"
        askLabel={askLabel}
        onDone={onDone}
        onCancel={onCancel}
        onSaved={(account) => {
          setSaved(account);
          setFailed(false);
          setPhase('token');
        }}
        onFailed={() => setFailed(true)}
      />
      {failed && (
        <div className="md-row-actions">
          <span className="muted small">{t('models.login.failedHelp')}</span>
          <button type="button" className="secondary" onClick={() => setPhase('tokenOnly')}>
            <KeyRound aria-hidden="true" />
            {t('models.login.useToken')}
          </button>
        </div>
      )}
    </div>
  );
}
