// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The frame of the sign-in and lock screens: the Eve symbol, a greeting, one card, and the
// language switch at the foot (decision round 1: login with logo and greeting).
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import { LanguageSwitch } from '../components/LanguageSwitch';
import { EveSymbol } from '../shell/Logo';
import './auth.css';

export function AuthLayout({ greeting, children }: { greeting: string; children: ReactNode }) {
  const { t } = useTranslation();
  return (
    <div className="auth-page">
      <main className="auth-main">
        <div className="auth-brand">
          <EveSymbol size={64} />
          <p className="auth-hello">{greeting}</p>
        </div>
        <section className="auth-card">{children}</section>
      </main>
      <footer className="auth-foot">
        <LanguageSwitch />
        <span>{t('app.name')}</span>
      </footer>
    </div>
  );
}
