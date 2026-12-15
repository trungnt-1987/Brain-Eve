// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One screen that fails while drawing (for example a note with text the renderer did not
// expect) shows a short message instead of taking the whole app down; the menu stays usable
// and opening another screen clears it.
import { Component, type ErrorInfo, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

interface Props {
  /** A new value (the screen's address) clears the error. */
  resetKey: string;
  children: ReactNode;
}

interface State {
  failedAt: string | null;
}

function ScreenError() {
  const { t } = useTranslation();
  return (
    <div className="screen-error" role="alert">
      <p>{t('common.screenError.body')}</p>
      <button type="button" className="secondary" onClick={() => window.location.reload()}>
        {t('common.screenError.reload')}
      </button>
    </div>
  );
}

export class ScreenBoundary extends Component<Props, State> {
  state: State = { failedAt: null };

  static getDerivedStateFromError(): Partial<State> {
    return { failedAt: '' };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Kept in the browser console for a bug report; nothing is sent anywhere.
    console.error('Screen failed to render', error, info.componentStack);
    this.setState({ failedAt: this.props.resetKey });
  }

  render() {
    const { failedAt } = this.state;
    if (failedAt !== null && (failedAt === '' || failedAt === this.props.resetKey)) return <ScreenError />;
    return this.props.children;
  }
}
