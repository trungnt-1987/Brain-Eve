// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The ECore symbol and the "Eve" wordmark from the brand kit V1.3. The PNGs are the approved
// masters, only scaled down; the wordmark is used as a CSS mask so it takes the text colour
// of either theme (see shell.css). Owner 03/12 (D2-20): the name reads "Eve Brain": the brand kit
// has no "Eve Brain" wordmark yet, so "Brain" is set in the UI font beside the "Eve" wordmark.
import symbolUrl from '../assets/brand/eve-symbol.png';

/** The name the logo shows (D2-20), also the name of the link around it. */
export const BRAND_NAME = 'Eve Brain';

export function EveSymbol({ size = 30 }: { size?: number }) {
  return <img className="eve-symbol" src={symbolUrl} alt="" width={size} height={size} draggable={false} />;
}

export function EveLockup() {
  return (
    <span className="eve-lockup">
      <EveSymbol />
      <span className="eve-name" role="img" aria-label={BRAND_NAME}>
        <span className="eve-wordmark" />
        <span className="eve-name-brain" aria-hidden="true">
          Brain
        </span>
      </span>
    </span>
  );
}
