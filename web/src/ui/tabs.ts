// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A tab bar wider than a phone scrolls sideways (styles.css .tabs, UI-038). The open tab must be
// fully in sight, also when the screen opens on it from a link or a remembered choice. Use as the
// tab bar's ref: <div className="tabs" ref={keepSelectedTabInView}>. React calls a ref given as
// the same function only on mount, so screens whose selection changes pass an inline arrow.

/** Scroll a tab bar (or a strip of chips) so its selected tab is fully visible (28 px is the fade at the right edge). */
export function keepSelectedTabInView(bar: HTMLElement | null): void {
  const on = bar?.querySelector<HTMLElement>('[aria-selected="true"], [aria-pressed="true"]');
  if (!bar || !on || bar.scrollWidth <= bar.clientWidth) return;
  const box = bar.getBoundingClientRect();
  const tab = on.getBoundingClientRect();
  if (tab.right > box.right - 28) bar.scrollLeft += tab.right - (box.right - 28) + 8;
  else if (tab.left < box.left) bar.scrollLeft -= box.left - tab.left + 8;
}
