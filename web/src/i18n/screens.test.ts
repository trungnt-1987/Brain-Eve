// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A screen is a file of its own: it must bring its own words. When it does not, it shows words only
// after another screen that has them, and keys ("tasks.page.tabs.mine") when it is opened first.
import { describe, expect, it, vi } from 'vitest';

import i18n from './index';
import words from './vi.json';

const SOURCES = import.meta.glob<string>(['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}'], { query: '?raw', import: 'default', eager: true });
const DICTIONARIES = import.meta.glob(['../**/*{i18n,I18n,i18n-tasks}.ts']);

/** Said by nobody who lacks the words: the chat takes only a picture from projects/common, and Eve for
 * Windows reads its words before the first paint (main.tsx, desktop/window.ts). */
const EXCUSED = [/^\.\.\/pages\/ChatPage\.tsx: \.\.\/features\/projects\/common\.tsx: projects\.errors/, /^start: \.\.\/App\.tsx: desktop\./];

/** "../ui/x.ts" for each file, whatever the place it is named from. */
const PATHS = new Map(Object.keys(SOURCES).map((name) => [name.startsWith('./') ? `../i18n/${name.slice(2)}` : name, name]));

function resolve(from: string, to: string): string | null {
  const parts = from.split('/').slice(0, -1);
  for (const part of to.split('/')) {
    if (part === '..' && parts.length > 1) parts.pop();
    else if (part !== '.') parts.push(part);
  }
  const path = parts.join('/');
  return ['', '.ts', '.tsx', '/index.ts', '/index.tsx'].map((end) => path + end).find((name) => PATHS.has(name)) ?? null;
}

const text = (path: string) => SOURCES[PATHS.get(path) as string] as string;
const found = (path: string, pattern: RegExp) =>
  [...text(path).matchAll(pattern)].flatMap((hit) => resolve(path, hit[1] as string) ?? []);
const imports = (path: string) => found(path, /^(?:import|export)\s(?!type\b)(?:[^'";]*?\sfrom\s)?['"](\.[^'"]+)['"]/gm);
const screens = (path: string) => found(path, /\bimport\(\s*['"](\.[^'"]+)['"]\s*\)/g);

function together(start: string): Set<string> {
  const all = new Set<string>();
  const next = [start];
  for (let path = next.pop(); path; path = next.pop()) {
    if (all.has(path)) continue;
    all.add(path);
    next.push(...imports(path));
  }
  return all;
}

function leaves(words: object, prefix = ''): string[] {
  return Object.entries(words).flatMap(([key, value]) =>
    typeof value === 'object' && value !== null ? [`${prefix}${key}`, ...leaves(value as object, `${prefix}${key}.`)] : [`${prefix}${key}`],
  );
}

describe('words of a screen', () => {
  it('come with the screen, or with the start of the app', async () => {
    const shared = new Set(leaves(words));
    // Which dictionary holds which key.
    const holders = new Map<string, Set<string>>();
    const add = vi.spyOn(i18n, 'addResourceBundle');
    for (const [file, load] of Object.entries(DICTIONARIES)) {
      add.mockClear();
      await load();
      for (const [, , own] of add.mock.calls)
        for (const key of leaves(own as object)) holders.set(key, (holders.get(key) ?? new Set()).add(file));
    }
    add.mockRestore();
    const start = together('../main.tsx');
    expect(start.size).toBeGreaterThan(50);
    const roots = new Set([...PATHS.keys()].flatMap(screens));
    expect(roots.size).toBeGreaterThan(20);

    const missing = new Set<string>();
    const check = (name: string, files: Iterable<string>, there: Set<string>) => {
      for (const path of files)
        for (const [, , key] of text(path).matchAll(/\bt\(\s*(['"`])([\w-]+(?:\.[\w-]+)+)/g)) {
          const held = holders.get(key as string);
          if (held && !shared.has(key as string) && ![...held].some((file) => there.has(file) || start.has(file)))
            missing.add(`${name}: ${path}: ${key}`);
        }
    };
    check('start', start, start);
    for (const root of roots) {
      const there = together(root);
      check(root, [...there].filter((path) => !start.has(path)), there);
    }
    expect([...missing].filter((line) => !EXCUSED.some((why) => why.test(line)))).toEqual([]);
  });
});
