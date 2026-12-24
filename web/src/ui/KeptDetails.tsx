// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// <details> around a form that both layouts draw (v0.1.29): it stays open when the phone is turned.
import type { ReactNode } from 'react';

import { useKept } from './useKept';

export function KeptDetails({ name, summary, children }: { name: string; summary: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useKept(`details:${name}`, false);
  return (
    <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>{summary}</summary>
      {children}
    </details>
  );
}
