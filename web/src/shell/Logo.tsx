// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The ECore symbol and the "Eve" wordmark from the brand kit V1.3. The PNGs are the approved
// masters, only scaled down; the wordmark is used as a CSS mask so it takes the text colour
// of either theme (see shell.css).
import symbolUrl from '../assets/brand/eve-symbol.png';

export function EveSymbol({ size = 30 }: { size?: number }) {
  return <img className="eve-symbol" src={symbolUrl} alt="" width={size} height={size} draggable={false} />;
}

export function EveLockup() {
  return (
    <span className="eve-lockup">
      <EveSymbol />
      <span className="eve-wordmark" role="img" aria-label="Eve" />
    </span>
  );
}
