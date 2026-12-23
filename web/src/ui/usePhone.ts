// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One question, one answer: is this the phone layout (v0.1.29)? The same line (720 px) as the
// phone blocks of the style sheets, the bottom bar and the phone top bar. Tablets and computers are
// wider and keep their own layout.
import { useEffect, useState } from 'react';

export const PHONE_QUERY = '(max-width: 720px)';

export function usePhone(): boolean {
  const query = () => typeof window.matchMedia === 'function' && window.matchMedia(PHONE_QUERY).matches;
  const [phone, setPhone] = useState(query);
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return undefined;
    const list = window.matchMedia(PHONE_QUERY);
    const onChange = () => setPhone(list.matches);
    list.addEventListener?.('change', onChange);
    return () => list.removeEventListener?.('change', onChange);
  }, []);
  return phone;
}
