// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { beforeEach, describe, expect, it } from 'vitest';

import { forgetBrainData, loadDraft, saveDraft } from './drafts';
import { categoryColors, categoryOf, DEFAULT_SHOWN, defaultShown, groupOf, hasSavedShown, loadShown, saveShown } from './groups';
import { computeLayout, loadPositions, savePositions } from './layout';
import { cleanFolder, foldersOf, freePath, linkStem, slugOf } from './paths';
import { fold, parseQuery, rank } from './search';

beforeEach(() => localStorage.clear());

describe('groups and colours', () => {
  it('groups by top folder and colours by nearest parent folder', () => {
    expect(groupOf('notes/Mạng/VLAN.md')).toBe('notes');
    expect(groupOf('memory/learned/x.md')).toBe('memory');
    expect(groupOf('Projects/a/b.md')).toBe('projects');
    expect(groupOf('README.md')).toBe('other');
    expect(groupOf('khac/a.md')).toBe('other');
    expect(groupOf('missing:x', true)).toBe('missing');
    expect(categoryOf('notes/Mạng/VLAN.md')).toBe('notes/Mạng');
    expect(categoryOf('README.md')).toBe('');
    const colors = categoryColors(['notes/a.md', 'notes/b.md', 'notes/m/c.md', 'skills/s.md']);
    // The biggest folder gets the first colour; every folder gets one, wrapping after nine.
    expect(colors.get('notes')).toBe(0);
    expect(new Set(colors.values()).size).toBe(3);
  });

  it('shows "Khác" by default only where the default groups are empty (QA3-005)', () => {
    // An imported Obsidian vault: nothing under notes/ or memory/, everything is "Khác".
    expect([...defaultShown(new Map([['other', 8]]))]).toEqual([...DEFAULT_SHOWN, 'other']);
    expect([...defaultShown(new Map([['notes', 1], ['other', 8]]))]).toEqual([...DEFAULT_SHOWN]);
    expect([...defaultShown(new Map())]).toEqual([...DEFAULT_SHOWN]);
    localStorage.removeItem('eve.brain.groups');
    expect(hasSavedShown()).toBe(false);
    saveShown(new Set(['notes']));
    expect(hasSavedShown()).toBe(true);
    localStorage.removeItem('eve.brain.groups');
  });

  it('remembers the shown groups and ignores junk in storage', () => {
    expect([...loadShown()]).toEqual([...DEFAULT_SHOWN]);
    saveShown(new Set(['notes', 'skills']));
    expect([...loadShown()]).toEqual(['notes', 'skills']);
    localStorage.setItem('eve.brain.groups', JSON.stringify(['notes', '<script>', 42]));
    expect([...loadShown()]).toEqual(['notes']);
    localStorage.setItem('eve.brain.groups', '{broken');
    expect([...loadShown()]).toEqual([...DEFAULT_SHOWN]);
  });
});

describe('layout', () => {
  const ids = ['a', 'b', 'c', 'd'];
  const links: [number, number][] = [
    [0, 1],
    [1, 2],
  ];

  it('is the same for the same notes and keeps placed notes where they are', () => {
    const one = computeLayout({ ids, links });
    const two = computeLayout({ ids, links });
    expect([...one.entries()]).toEqual([...two.entries()]);
    const fixed = new Map([['a', { x: 500, y: -300 }]]);
    const kept = computeLayout({ ids, links }, fixed);
    expect(kept.get('a')).toEqual({ x: 500, y: -300 });
    // A new note linked to a placed one starts beside it and stays nearer to it than to the
    // middle, where unlinked new notes go.
    const b = kept.get('b');
    expect(Math.hypot((b?.x ?? 0) - 500, (b?.y ?? 0) + 300)).toBeLessThan(Math.hypot(500, 300) / 2);
    for (const p of kept.values()) expect(Number.isFinite(p.x) && Number.isFinite(p.y)).toBe(true);
  });

  it('separates notes and ignores links that point nowhere', () => {
    const pos = computeLayout({ ids, links: [...links, [0, 9], [3, 3]] });
    const a = pos.get('a');
    const d = pos.get('d');
    expect(Math.hypot((a?.x ?? 0) - (d?.x ?? 0), (a?.y ?? 0) - (d?.y ?? 0))).toBeGreaterThan(5);
  });

  it('does not lay out again when every note has its place', () => {
    const placed = new Map(ids.map((id, i) => [id, { x: i * 10, y: -i }]));
    const again = computeLayout({ ids, links }, placed);
    expect([...again.entries()]).toEqual([...placed.entries()]);
  });

  it('remembers positions per Brain and drops bad entries', () => {
    savePositions('b1', new Map([['a', { x: 1.4, y: 2.6 }]]));
    expect(loadPositions('b1').get('a')).toEqual({ x: 1, y: 3 });
    expect(loadPositions('b2').size).toBe(0);
    localStorage.setItem('eve.brain.pos.b1', JSON.stringify({ a: [1, 'x'], b: [1, 2, 3], c: [4, 5] }));
    expect([...loadPositions('b1').keys()]).toEqual(['c']);
  });
});

describe('file names of new notes', () => {
  it('makes ASCII file names and keeps them inside the vault', () => {
    expect(slugOf('Ngưỡng cảnh báo hạ tầng')).toBe('nguong-canh-bao-ha-tang');
    expect(slugOf('Đường truyền ĐÀ NẴNG')).toBe('duong-truyen-da-nang');
    expect(slugOf('!!!')).toBe('ghi-chu');
    expect(cleanFolder(' notes / Mạng ')).toBe('notes/Mạng');
    expect(cleanFolder('')).toBe('notes');
    expect(cleanFolder('notes/../..')).toBeNull();
    expect(cleanFolder('.git')).toBeNull();
    expect(cleanFolder('notes/a:b')).toBeNull();
    expect(freePath('notes', 'a', new Set(['notes/a.md', 'notes/A-2.md']))).toBe('notes/a-3.md');
    expect(linkStem('Quy trình: kiểm tra?')).toBe('Quy trình kiểm tra');
    expect(linkStem('notes/sub/Tên.md')).toBe('Tên');
    expect(linkStem('...')).toBe('ghi-chu');
    expect(foldersOf(['notes/a/b.md', 'skills/c.md'])).toEqual(['notes', 'notes/a', 'skills']);
  });
});

describe('search', () => {
  it('finds without accents and by #tag', () => {
    expect(fold('Ngưỡng ĐÀ')).toBe('nguong da');
    expect(parseQuery('vlan #Mạng')).toEqual({ words: ['vlan'], tags: ['mang'] });
    const items = [
      { id: 'notes/vlan.md', title: 'VLAN kế toán', tags: ['mạng'] },
      { id: 'notes/ke-toan.md', title: 'Kế toán', tags: [] },
      { id: 'notes/x.md', title: 'Bảng VLAN', tags: [] },
    ];
    expect(rank(items, 'vlan').map((i) => i.title)).toEqual(['VLAN kế toán', 'Bảng VLAN']);
    expect(rank(items, '#mang').map((i) => i.title)).toEqual(['VLAN kế toán']);
    expect(rank(items, 'ke toan').map((i) => i.title)).toEqual(['Kế toán', 'VLAN kế toán']);
    expect(rank(items, '')).toEqual([]);
  });
});

describe('drafts', () => {
  it('offers a draft only for the version it was written on', () => {
    saveDraft('b1', 'notes/a.md', { base: 'h1', body: 'chưa lưu' });
    expect(loadDraft('b1', 'notes/a.md', 'h1')?.body).toBe('chưa lưu');
    expect(loadDraft('b1', 'notes/a.md', 'h2')).toBeNull();
    // The stale draft is gone after that.
    expect(loadDraft('b1', 'notes/a.md', 'h1')).toBeNull();
  });

  it('signing out forgets drafts and note positions, not display choices', () => {
    saveDraft('b1', 'notes/a.md', { base: 'h1', body: 'bí mật' });
    savePositions('b1', new Map([['notes/a.md', { x: 1, y: 2 }]]));
    saveShown(new Set(['notes']));
    forgetBrainData();
    expect(loadDraft('b1', 'notes/a.md', 'h1')).toBeNull();
    expect(loadPositions('b1').size).toBe(0);
    expect([...loadShown()]).toEqual(['notes']);
  });
});
