// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import i18n from '../i18n';
import { layout } from '../components/GraphView';
import { BrainPage } from './BrainPage';

function json(status: number, body: unknown) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const note = {
  path: 'notes/a.md',
  title: 'Ghi chú A',
  folder: 'notes',
  tags: [],
  frontmatter: { title: 'Ghi chú A' },
  body: 'Nội dung [[b]]',
  links: ['b'],
  backlinks: ['notes/b.md'],
  content_hash: 'a'.repeat(64),
};

const fetchMock = vi.fn<typeof fetch>();

function route(handler: (url: string, init?: RequestInit) => Response | undefined) {
  fetchMock.mockImplementation((input, init) => {
    const url = String(input);
    const res = handler(url, init);
    if (res) return Promise.resolve(res);
    if (url === '/api/brain/notes') return Promise.resolve(json(200, [note]));
    if (url === '/api/brain/notes/notes/a.md') return Promise.resolve(json(200, note));
    return Promise.resolve(json(404, { error: { code: 'not_found', message: 'x' } }));
  });
}

beforeEach(async () => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  await i18n.changeLanguage('vi');
});

afterEach(() => vi.unstubAllGlobals());

describe('BrainPage', () => {
  it('lists, opens, saves with base hash and reports conflicts', async () => {
    let conflict = false;
    route((url, init) => {
      if (url === '/api/brain/notes/notes/a.md' && init?.method === 'PUT') {
        if (conflict) return json(409, { error: { code: 'conflict', message: 'x' } });
        return json(200, { note: { ...note, body: 'mới' }, commit: 'abc1234' });
      }
      return undefined;
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <BrainPage />
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: 'Ghi chú A' }));
    const editor = await screen.findByLabelText('Nội dung Markdown');
    expect(editor).toHaveValue('Nội dung [[b]]');
    expect(screen.getByRole('button', { name: 'notes/b.md' })).toBeInTheDocument();

    await user.clear(editor);
    await user.type(editor, 'mới');
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByText('Đã lưu (một commit git mới).')).toBeInTheDocument();
    const put = fetchMock.mock.calls.find((c) => c[1]?.method === 'PUT');
    expect(JSON.parse(String(put?.[1]?.body))).toEqual({
      body: 'mới',
      frontmatter: { title: 'Ghi chú A' },
      base_hash: 'a'.repeat(64),
    });

    conflict = true;
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByText(/bị sửa ở nơi khác/)).toBeInTheDocument();
  });

  it('searches, creates a note in notes/ and deletes it', async () => {
    route((url, init) => {
      if (url.startsWith('/api/brain/search')) {
        return json(200, [{ path: 'notes/a.md', title: 'Kết quả', score: 5, snippet: '…đoạn…' }]);
      }
      if (url === '/api/brain/notes/notes/moi.md' && init?.method === 'PUT') {
        return json(200, { note: { ...note, path: 'notes/moi.md' }, commit: 'abc1234' });
      }
      if (url === '/api/brain/notes/notes/moi.md' && init?.method === 'DELETE') return json(204, null);
      if (url === '/api/brain/notes/notes/moi.md') return json(200, { ...note, path: 'notes/moi.md', title: 'moi' });
      return undefined;
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <BrainPage />
      </MemoryRouter>,
    );
    await user.type(await screen.findByLabelText('Tìm ghi chú (không cần dấu)'), 'ket qua{enter}');
    expect(await screen.findByText('…đoạn…')).toBeInTheDocument();
    expect(fetchMock.mock.calls.some((c) => String(c[0]) === '/api/brain/search?q=ket%20qua')).toBe(true);

    await user.type(screen.getByLabelText('Ghi chú mới, ví dụ memory/so-thich.md'), 'moi{enter}');
    expect(await screen.findByRole('heading', { name: 'moi' })).toBeInTheDocument();
    // Cancelling the confirmation keeps the note.
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    expect(fetchMock.mock.calls.some((c) => (c[1] as RequestInit | undefined)?.method === 'DELETE')).toBe(false);
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    expect(await screen.findByText(/Đã xoá/)).toBeInTheDocument();
    expect(confirm).toHaveBeenCalledTimes(2);
    confirm.mockRestore();
  });

  it('ignores a slower, older search response after the search is cleared', async () => {
    let release: (r: Response) => void = () => {};
    route(() => undefined);
    const base = fetchMock.getMockImplementation();
    if (!base) throw new Error('route() must install a fetch mock');
    fetchMock.mockImplementation((input, init) => {
      if (String(input).startsWith('/api/brain/search')) {
        return new Promise<Response>((resolve) => {
          release = resolve;
        });
      }
      return base(input, init);
    });
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <BrainPage />
      </MemoryRouter>,
    );
    const box = await screen.findByLabelText('Tìm ghi chú (không cần dấu)');
    expect(await screen.findByText('Ghi chú A')).toBeInTheDocument();
    await user.type(box, 'cu{enter}');
    await user.clear(box);
    await user.type(box, '{enter}');
    // The old response arrives last; the full list must stay.
    release(json(200, [{ path: 'notes/z.md', title: 'Kết quả cũ', score: 1, snippet: '…cũ…' }]));
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByText('Kết quả cũ')).not.toBeInTheDocument();
    expect(screen.getByText('Ghi chú A')).toBeInTheDocument();
  });

  it('shows the graph tab', async () => {
    route((url) =>
      url === '/api/brain/graph'
        ? json(200, {
            nodes: [
              { id: 'notes/a.md', title: 'A', folder: 'notes', tags: [], missing: false },
              { id: 'missing:b', title: 'b', folder: '', tags: [], missing: true },
            ],
            edges: [{ source: 'notes/a.md', target: 'missing:b' }],
          })
        : undefined,
    );
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <BrainPage />
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: 'Đồ thị' }));
    expect(await screen.findByRole('img', { name: 'graph' })).toBeInTheDocument();
    await user.click(screen.getByText('A'));
    await waitFor(() => expect(screen.getByLabelText('Nội dung Markdown')).toBeInTheDocument());
  });
});

describe('layout', () => {
  it('keeps nodes inside the canvas and separates them', () => {
    const pos = layout({
      nodes: ['a', 'b', 'c'].map((id) => ({ id, title: id, folder: '', tags: [], missing: false })),
      edges: [
        { source: 'a', target: 'b' },
        { source: 'b', target: 'zzz' },
      ],
    });
    for (const p of pos.values()) {
      expect(p.x).toBeGreaterThanOrEqual(20);
      expect(p.x).toBeLessThanOrEqual(700);
      expect(p.y).toBeGreaterThanOrEqual(20);
      expect(p.y).toBeLessThanOrEqual(460);
    }
    const a = pos.get('a');
    const c = pos.get('c');
    expect(Math.hypot((a?.x ?? 0) - (c?.x ?? 0), (a?.y ?? 0) - (c?.y ?? 0))).toBeGreaterThan(20);
  });
});
