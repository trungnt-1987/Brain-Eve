// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// What a commit message of the vault says in a note's history.

/** Who made a history entry: the name the server puts in brackets at the end. */
export function actorOf(message: string): string | null {
  return /\(([^()]+)\)\s*$/.exec(message)?.[1] ?? null;
}

export function kindOf(message: string): string {
  const verb = /^eve: (\w+)/.exec(message)?.[1] ?? '';
  return ['save', 'update', 'edit', 'restore', 'delete'].includes(verb) ? verb : 'other';
}
