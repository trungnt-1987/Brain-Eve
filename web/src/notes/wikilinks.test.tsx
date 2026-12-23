// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import '../i18n';
import { Markdown } from '../chat/Markdown';
import { LinkResolver, linkTargets } from './wikilinks';

describe('LinkResolver', () => {
  const r = new LinkResolver(['notes/Mạng/VLAN.md', 'notes/vlan.md', 'memory/so-thich.md', 'a/b/c.md']);
  it('resolves like the server: exact path, path without .md, then file name (shallow first)', () => {
    expect(r.resolve('memory/so-thich')).toBe('memory/so-thich.md');
    expect(r.resolve('MEMORY/So-Thich.md')).toBe('memory/so-thich.md');
    expect(r.resolve('vlan')).toBe('notes/vlan.md');
    expect(r.resolve('c')).toBe('a/b/c.md');
    expect(r.resolve('không có')).toBeNull();
  });

  it('finds a note by the title it shows when no path or file name fits (QA3-003)', () => {
    const titled = new LinkResolver(
      ['notes/du-an-alpha.md', 'notes/Thư mục/hop-nhom.md', 'notes/alpha.md'],
      new Map([
        ['notes/du-an-alpha.md', 'Dự án Alpha'],
        ['notes/Thư mục/hop-nhom.md', '😀 họp nhóm'],
        ['notes/alpha.md', 'du-an-alpha'],
      ]),
    );
    expect(titled.resolve('Dự án Alpha')).toBe('notes/du-an-alpha.md');
    expect(titled.resolve(' 😀 Họp nhóm ')).toBe('notes/Thư mục/hop-nhom.md');
    // A file name wins over another note's title.
    expect(titled.resolve('du-an-alpha')).toBe('notes/du-an-alpha.md');
    expect(titled.resolve('Dự án Beta')).toBeNull();
  });
});

describe('linkTargets', () => {
  it('finds targets but not inside code', () => {
    const md = 'Xem [[A]] và [[B#mục|chữ]]\n\n`[[C]]`\n\n```\n[[D]]\n```\n![[ảnh.png]]';
    // An embedded picture is not a link to a note (QA3-006); an embedded note is.
    expect(linkTargets(md)).toEqual(['A', 'B']);
    expect(linkTargets('![[Ghi chú khác]] ![[tài liệu.PDF]]')).toEqual(['Ghi chú khác']);
  });
});

describe('Markdown with wiki links', () => {
  it('shows an embedded picture of the Brain, not a missing link (QA3-006)', () => {
    render(<Markdown text="Ảnh: ![[ảnh/pixel.png]] và ![[chưa có]]" wiki={{ open: vi.fn(), missing: () => true }} />);
    const img = screen.getByRole('img', { name: 'ảnh/pixel.png' });
    expect(img.getAttribute('src')).toContain(`/api/files/raw?path=${encodeURIComponent('ảnh/pixel.png')}`);
    expect(screen.queryByRole('button', { name: 'ảnh/pixel.png' })).toBeNull();
    expect(screen.getByRole('button', { name: 'chưa có' })).toHaveClass('missing');
  });

  it('turns [[links]] into buttons, marks missing ones, leaves code alone', async () => {
    const open = vi.fn();
    render(
      <Markdown
        text={'Xem [[Ngưỡng cảnh báo|ngưỡng]] và [[chưa có]].\n\n`[[trong code]]`\n\n[web](https://example.com)'}
        wiki={{ open, missing: (t) => t === 'chưa có' }}
      />,
    );
    await userEvent.click(screen.getByRole('button', { name: 'ngưỡng' }));
    expect(open).toHaveBeenCalledWith('Ngưỡng cảnh báo');
    expect(screen.getByRole('button', { name: 'chưa có' })).toHaveClass('missing');
    expect(screen.getByText('[[trong code]]').tagName).toBe('CODE');
    expect(screen.getByRole('link', { name: /web/ })).toHaveAttribute('href', 'https://example.com');
  });

  it('a link with a broken address stays text instead of breaking the screen', () => {
    render(<Markdown text="[x](#wiki:%zz) và [[A]]" wiki={{ open: vi.fn(), missing: () => false }} />);
    expect(screen.getByText('x').tagName).toBe('SPAN');
    expect(screen.getByRole('button', { name: 'A' })).toBeInTheDocument();
  });

  it('chat answers keep [[ ]] as plain text', () => {
    render(<Markdown text="Xem [[A]]" />);
    expect(screen.queryByRole('button')).toBeNull();
    expect(screen.getByText('Xem [[A]]')).toBeInTheDocument();
  });
});
