// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The bottom sheet of the phone layout (v0.1.29): a real dialog with rows.
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Pencil, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { ActionSheet, Sheet, type SheetEntry } from './Sheet';

beforeEach(async () => {
  await i18n.changeLanguage('vi');
});

function Opener({ items }: { items: readonly SheetEntry[] }) {
  const [open, setOpen] = useState(false);
  return (
    <MemoryRouter>
      <button type="button" onClick={() => setOpen(true)}>
        Mở
      </button>
      {open && <ActionSheet title="Bảng giá" items={items} onClose={() => setOpen(false)} />}
    </MemoryRouter>
  );
}

describe('Sheet', () => {
  it('takes the focus, keeps Tab inside and gives the focus back on Escape', async () => {
    const user = userEvent.setup();
    render(<Opener items={[{ label: 'Đổi tên', onSelect: () => undefined }]} />);
    await user.click(screen.getByRole('button', { name: 'Mở' }));
    const box = screen.getByRole('dialog', { name: 'Bảng giá' });
    expect(box).toHaveAttribute('aria-modal', 'true');
    expect(box).toHaveFocus();
    const grip = within(box).getByRole('button', { name: 'Đóng' });
    const row = within(box).getByRole('button', { name: 'Đổi tên' });
    await user.tab({ shift: true });
    expect(row).toHaveFocus();
    await user.tab();
    expect(grip).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByRole('button', { name: 'Mở' })).toHaveFocus();
  });

  it('closes from the grip and from the dimmed page', async () => {
    const user = userEvent.setup();
    render(<Opener items={[]} />);
    for (const close of [() => screen.getByRole('button', { name: 'Đóng' }), () => document.querySelector('.sheet-scrim') as HTMLElement]) {
      await user.click(screen.getByRole('button', { name: 'Mở' }));
      await user.click(close());
      expect(screen.queryByRole('dialog')).toBeNull();
    }
  });

  it('closes before the action runs; a row that stays keeps the sheet open', async () => {
    const user = userEvent.setup();
    const seen: boolean[] = [];
    const run = () => {
      seen.push(screen.queryByRole('dialog') !== null);
    };
    render(
      <Opener
        items={[
          { icon: Pencil, label: 'Bật thông báo', sub: 'Đang tắt', checked: true, stay: true, onSelect: run },
          '-',
          { icon: Trash2, label: 'Xoá', danger: true, onSelect: run },
        ]}
      />,
    );
    await user.click(screen.getByRole('button', { name: 'Mở' }));
    const on = screen.getByRole('button', { name: /Bật thông báo/ });
    expect(on).toHaveAttribute('aria-pressed', 'true');
    await user.click(on);
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Xoá' })).toHaveClass('danger');
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(seen).toHaveLength(2);
  });

  it('draws headings, notes, links, disabled rows and values that cannot be pressed', async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(
      <Opener
        items={[
          { heading: 'Gửi tới' },
          { label: 'Trang Models', to: '/models' },
          { label: 'Chưa dùng được', disabled: true, onSelect },
          { label: 'Ngữ cảnh đã dùng: 12%' },
          { note: 'Áp dụng từ tin kế tiếp.' },
        ]}
      />,
    );
    await user.click(screen.getByRole('button', { name: 'Mở' }));
    const box = within(screen.getByRole('dialog'));
    expect(box.getByRole('heading', { level: 3, name: 'Gửi tới' })).toBeInTheDocument();
    expect(box.getByRole('button', { name: 'Chưa dùng được' })).toBeDisabled();
    expect(box.queryByRole('button', { name: /Ngữ cảnh/ })).toBeNull();
    expect(box.getByText('Áp dụng từ tin kế tiếp.')).toBeInTheDocument();
    await user.click(box.getByRole('link', { name: 'Trang Models' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(onSelect).not.toHaveBeenCalled();
  });

  it('answers Escape only in the sheet on top', async () => {
    const user = userEvent.setup();
    const outer = vi.fn();
    const inner = vi.fn();
    render(
      <Sheet title="Dưới" onClose={outer}>
        <Sheet title="Trên" onClose={inner}>
          <p>Nội dung</p>
        </Sheet>
      </Sheet>,
    );
    await user.keyboard('{Escape}');
    expect(inner.mock.calls.length + outer.mock.calls.length).toBe(1);
  });
});
