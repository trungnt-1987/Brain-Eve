// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Whether a newer release is out, for the red dot next to "Cập nhật" in the menu (round 13 U8).
// Asked when the app opens, every 30 minutes while it is open, when the tab comes back, and right
// away when the Update page learns something new. Only the owner may ask; anyone else sees no dot.
import { useEffect, useState } from 'react';

import { getUpdateBrief, UPDATE_EVENT, type UpdateBrief } from './api';

const EVERY_MS = 30 * 60 * 1000;

export function useUpdateBrief(enabled: boolean): UpdateBrief {
  const [brief, setBrief] = useState<UpdateBrief>({ available: false, version: null });

  useEffect(() => {
    if (!enabled) return;
    let live = true;
    const ask = () => {
      getUpdateBrief()
        .then((next) => live && setBrief(next))
        .catch(() => undefined);
    };
    const onVisible = () => {
      if (document.visibilityState === 'visible') ask();
    };
    const onChanged = (event: Event) => {
      const detail = (event as CustomEvent<UpdateBrief>).detail;
      if (detail) setBrief(detail);
    };
    ask();
    const timer = window.setInterval(ask, EVERY_MS);
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener(UPDATE_EVENT, onChanged);
    return () => {
      live = false;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener(UPDATE_EVENT, onChanged);
    };
  }, [enabled]);

  return enabled ? brief : { available: false, version: null };
}
