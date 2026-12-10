// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Places in the top bar that a later feature fills (v0.0.3 Đợt 2, 2E). "approvals" sits just
// before the bell and stays empty until the shared approval queue (Đợt 3, 3A) registers its
// "Phê duyệt" button there:
//
//   import { registerHeaderSlot } from '../../shell/HeaderSlot';
//   registerHeaderSlot('approvals', ApprovalsButton);
//
// The component gets the same live signals as the bell, so it can refresh its count when a
// notice arrives, and whether its own screen is the one shown. Nothing is drawn while a slot is
// empty, so the bar looks the same as before.
import { type ComponentType, createElement } from 'react';

export const HEADER_SLOTS = ['approvals'] as const;
export type HeaderSlotName = (typeof HEADER_SLOTS)[number];

export interface HeaderSlotProps {
  /** Bumped for every notice that arrives on the live stream (as for the bell). */
  liveVersion: number;
  /** The id of the screen shown now (``nav.ts``), e.g. "approvals" once that screen exists. */
  screenId: string | null;
}

const filled = new Map<HeaderSlotName, ComponentType<HeaderSlotProps>>();

/** Fill a slot. A second registration replaces the first (hot reload, tests). */
export function registerHeaderSlot(name: HeaderSlotName, component: ComponentType<HeaderSlotProps> | null): void {
  if (component) filled.set(name, component);
  else filled.delete(name);
}

export function HeaderSlot({ name, ...props }: HeaderSlotProps & { name: HeaderSlotName }) {
  const component = filled.get(name);
  return component ? createElement(component, props) : null;
}
