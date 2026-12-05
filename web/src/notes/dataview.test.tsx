// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Task and Dataview in notes (v0.0.3 C7): the query parser, the ```tasks lines, the block that
// runs them, the checkboxes of a note, and the quick dates of the task menu.
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import i18n from '../i18n';
import { Markdown } from '../chat/Markdown';
import { DataviewBlock } from './DataviewBlock';
import { type IndexNote, parseDataview, parseTasks, QueryError, run } from './dataview';
import { dayOf } from './NoteEditor';

const api = vi.hoisted(() => ({
  mdIndex: vi.fn(),
  checkTask: vi.fn(),
  addTask: vi.fn(),
  invalidateIndex: vi.fn(),
  onIndexChange: vi.fn(() => () => undefined),
}));

vi.mock('../brainApi', async (importOriginal) => ({ ...(await importOriginal<typeof import('../brainApi')>()), ...api }));

const TODAY = new Date(2026, 11, 5); // Saturday 05/12/2026

function note(path: string, extra: Partial<IndexNote> = {}): IndexNote {
  const name = path.split('/').pop() ?? path;
  return { path, name, folder: path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '', mtime: 0, fm: {}, tags: [], tasks: [], ...extra };
}

const NOTES: IndexNote[] = [
  note('01 - Daily Log/2026-12-05.md', {
    tags: ['#nhat-ky'],
    tasks: [
      { line: 3, raw: '- [ ] Gọi khách 📅 2026-12-04', text: 'Gọi khách', checked: false, tags: [], priority: 3, due: '2026-12-04' },
      { line: 4, raw: '- [x] Gửi báo giá', text: 'Gửi báo giá', checked: true, tags: [], priority: 3 },
      { line: 5, raw: '- [ ] Họp #team ⏫ 📅 2026-12-08', text: 'Họp #team', checked: false, tags: ['#team'], priority: 1, due: '2026-12-08' },
    ],
  }),
  note('projects/web.md', { fm: { status: 'active', owner: 'Lan' }, tags: ['#du-an'] }),
  note('projects/old.md', { fm: { status: 'done' }, tags: ['#du-an'] }),
];

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  vi.clearAllMocks();
});

describe('parseDataview + run', () => {
  it('runs TASK FROM folder WHERE !completed SORT due', () => {
    const q = parseDataview('TASK FROM "01 - Daily Log" WHERE !completed SORT due DESC');
    const rows = run(q, NOTES, TODAY);
    expect(rows.map((r) => r.task?.text)).toEqual(['Họp #team', 'Gọi khách']);
  });

  it('runs TABLE with columns, a tag FROM and a frontmatter WHERE', () => {
    const q = parseDataview('TABLE status AS "Trạng thái", owner FROM #du-an WHERE status = "active"');
    expect(q.columns.map((c) => c.label)).toEqual(['Trạng thái', 'owner']);
    expect(run(q, NOTES, TODAY).map((r) => r.note.path)).toEqual(['projects/web.md']);
  });

  it('compares dates with date(today) and limits', () => {
    const q = parseDataview('TASK WHERE due AND due < date(today) LIMIT 5');
    expect(run(q, NOTES, TODAY).map((r) => r.task?.text)).toEqual(['Gọi khách']);
  });

  it('rejects what it does not support instead of guessing', () => {
    expect(() => parseDataview('CALENDAR file.mtime')).toThrow(QueryError);
    expect(() => parseDataview('LIST GROUP BY status')).toThrow(/not supported/);
    expect(() => parseDataview('LIST WHERE eval("x")')).toThrow(/unknown function/);
  });

  it('refuses a query long enough to break the page', () => {
    expect(() => parseDataview('LIST WHERE x' + ' AND x'.repeat(10000))).toThrow(/too long/);
    expect(() => parseTasks('not done\n'.repeat(500), TODAY)).toThrow(/too long/);
  });
});

describe('parseTasks', () => {
  it('joins its lines with AND and keeps the lines it does not know', () => {
    const q = parseTasks('not done\ndue before tomorrow\npriority is high\nsort by due\nfilter by function x => 1', TODAY);
    expect(q.skipped).toEqual(['filter by function x => 1']);
    expect(run(q, NOTES, TODAY)).toHaveLength(0);
    const open = parseTasks('not done\ntag includes #team', TODAY);
    expect(run(open, NOTES, TODAY).map((r) => r.task?.text)).toEqual(['Họp #team']);
  });
});

describe('DataviewBlock', () => {
  it('lists tasks by note, flags late ones and ticks a box into its note', async () => {
    api.mdIndex.mockResolvedValue(NOTES);
    api.checkTask.mockResolvedValue({ path: '01 - Daily Log/2026-12-05.md', line: 3, raw: '', checked: true, commit: null });
    render(<DataviewBlock source={'TASK FROM "01 - Daily Log" WHERE !completed'} lang="dataview" />);
    const box = await screen.findByRole('checkbox', { name: /Gọi khách/ });
    expect(api.mdIndex).toHaveBeenCalledWith(['01 - Daily Log']);
    expect(screen.getByText('📅 2026-12-04')).toHaveClass('dv-late');
    await userEvent.click(box);
    expect(api.checkTask).toHaveBeenCalledWith('01 - Daily Log/2026-12-05.md', 3, true, '- [ ] Gọi khách 📅 2026-12-04');
    expect(api.invalidateIndex).toHaveBeenCalled();
  });

  it('never runs dataviewjs', () => {
    render(<DataviewBlock source={'dv.list([1])'} lang="dataviewjs" />);
    expect(screen.getByRole('alert')).toHaveTextContent('không được hỗ trợ');
    expect(api.mdIndex).not.toHaveBeenCalled();
  });

  it('adds a task from "+ Việc"', async () => {
    api.mdIndex.mockResolvedValue([]);
    api.addTask.mockResolvedValue({ path: '00 - Dashboard/Task Inbox.md', raw: '- [ ] Mua mực', commit: null });
    render(<DataviewBlock source="not done" lang="tasks" />);
    await userEvent.click(await screen.findByRole('button', { name: /Việc/ }));
    await userEvent.type(screen.getByRole('textbox', { name: 'Nội dung việc' }), 'Mua mực');
    await userEvent.click(screen.getByRole('button', { name: 'Thêm' }));
    await waitFor(() => expect(api.addTask).toHaveBeenCalledWith('Mua mực', ''));
  });
});

describe('Markdown task boxes', () => {
  it('ticks the right line of the note', async () => {
    const onToggle = vi.fn();
    render(<Markdown text={'# Việc\n\n- [ ] Một\n- [x] Hai'} tasks={{ path: 'a.md', onToggle }} />);
    await userEvent.click(screen.getByRole('checkbox', { name: 'Hai' }));
    expect(onToggle).toHaveBeenCalledWith(4, false, '- [x] Hai');
  });
});

describe('dayOf', () => {
  it('counts quick dates from today', () => {
    expect(dayOf('today', TODAY)).toBe('2026-12-05');
    expect(dayOf('tomorrow', TODAY)).toBe('2026-12-06');
    expect(dayOf('weekend', TODAY)).toBe('2026-12-05');
    expect(dayOf('nextWeek', TODAY)).toBe('2026-12-07');
    expect(dayOf('weekend', new Date(2026, 11, 7))).toBe('2026-12-12');
  });
});
