// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { type Column, DataTable } from './DataTable';

interface Row {
  id: string;
  name: string;
  size: number | null;
}

const ROWS: Row[] = [
  { id: 'a', name: 'Bê', size: 2 },
  { id: 'b', name: 'An', size: null },
  { id: 'c', name: 'Cường', size: 1 },
];

const COLUMNS: Column<Row>[] = [
  { id: 'name', header: 'Tên', cell: (r) => r.name, sort: (r) => r.name },
  { id: 'size', header: 'Cỡ', cell: (r) => String(r.size ?? '–'), sort: (r) => r.size },
];

beforeEach(async () => {
  window.localStorage.clear();
  await i18n.changeLanguage('vi');
});

function names(): string[] {
  const body = screen.getAllByRole('rowgroup')[1] as HTMLElement;
  return within(body)
    .getAllByRole('row')
    .map((r) => (within(r).getAllByRole('cell')[0] as HTMLElement).textContent ?? '');
}

describe('DataTable', () => {
  it('sorts by a column both ways, empty values last', async () => {
    const user = userEvent.setup();
    render(<DataTable id="t" label="Bảng thử" columns={COLUMNS} rows={ROWS} rowKey={(r) => r.id} />);
    await user.click(screen.getByRole('button', { name: 'Cỡ' }));
    expect(screen.getByRole('columnheader', { name: 'Cỡ' })).toHaveAttribute('aria-sort', 'ascending');
    expect(names()).toEqual(['Cường', 'Bê', 'An']);
    await user.click(screen.getByRole('button', { name: 'Cỡ' }));
    expect(names()).toEqual(['Bê', 'Cường', 'An']);
  });

  it('remembers the density for this table only', async () => {
    const user = userEvent.setup();
    const { container, unmount } = render(<DataTable id="t" label="Bảng thử" columns={COLUMNS} rows={ROWS} rowKey={(r) => r.id} />);
    expect(container.querySelector('.dt')).toHaveClass('dt-medium');
    await user.click(screen.getByRole('button', { name: 'Gọn' }));
    expect(screen.getByRole('button', { name: 'Gọn' })).toHaveAttribute('aria-pressed', 'true');
    unmount();
    const again = render(<DataTable id="t" label="Bảng thử" columns={COLUMNS} rows={ROWS} rowKey={(r) => r.id} />);
    expect(again.container.querySelector('.dt')).toHaveClass('dt-compact');
    again.unmount();
    const other = render(<DataTable id="u" label="Bảng khác" columns={COLUMNS} rows={ROWS} rowKey={(r) => r.id} />);
    expect(other.container.querySelector('.dt')).toHaveClass('dt-medium');
  });

  it('picks rows and hands them to the bulk actions', async () => {
    const user = userEvent.setup();
    const act = vi.fn();
    render(
      <DataTable
        id="t"
        label="Bảng thử"
        columns={COLUMNS}
        rows={ROWS}
        rowKey={(r) => r.id}
        bulk={(picked, clear) => (
          <button
            type="button"
            onClick={() => {
              act(picked.map((r) => r.id));
              clear();
            }}
          >
            Làm
          </button>
        )}
      />,
    );
    expect(screen.queryByRole('region', { name: 'Thao tác với các dòng đã chọn' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('checkbox', { name: 'Chọn dòng 1' }));
    await user.click(screen.getByRole('checkbox', { name: 'Chọn dòng 3' }));
    expect(screen.getByText('Đã chọn 2')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Thao tác với các dòng đã chọn' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Làm' }));
    expect(act).toHaveBeenCalledWith(['a', 'c']);
    expect(screen.queryByText('Đã chọn 2')).not.toBeInTheDocument();
  });

  it('shows an error with a retry button', async () => {
    const user = userEvent.setup();
    const retry = vi.fn();
    render(<DataTable id="t" label="Bảng thử" columns={COLUMNS} rows={[]} rowKey={(r) => r.id} state="error" onRetry={retry} />);
    await user.click(screen.getByRole('button', { name: 'Thử lại' }));
    expect(retry).toHaveBeenCalled();
  });
});
