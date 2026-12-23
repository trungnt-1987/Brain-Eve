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
import { ConfirmHost } from './ConfirmDialog';
import { ActionSheet, Said, Sheet, type SheetEntry, useUnsaved } from './Sheet';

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

  function Form({ onSave = () => undefined, failed = false }: { onSave?: () => void; failed?: boolean }) {
    const [open, setOpen] = useState(true);
    const [name, setName] = useState('Bảng giá');
    const [colour, setColour] = useState('');
    useUnsaved(false);
    if (!open) return <p>Đã đóng</p>;
    return (
      <Sheet title="Đổi tên" onClose={() => setOpen(false)}>
        {failed && <p role="alert">Không lưu được</p>}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            onSave();
          }}
        >
          <input autoFocus aria-label="Tên" value={name} onChange={(e) => setName(e.target.value)} />
          <button type="submit">Lưu</button>
        </form>
        <input type="search" aria-label="Tìm" />
        <Dirty on={colour !== ''} />
        <button type="button" onClick={() => setColour('đỏ')}>
          Đỏ
        </button>
      </Sheet>
    );
  }
  function Dirty({ on }: { on: boolean }) {
    useUnsaved(on);
    return null;
  }
  const scrim = () => document.querySelector('.sheet-scrim') as HTMLElement;

  it('asks before typed text is lost to a tap beside the sheet', async () => {
    const user = userEvent.setup();
    render(
      <>
        <Form />
        <ConfirmHost />
      </>,
    );
    await user.type(screen.getByRole('textbox', { name: 'Tên' }), ' 2027');
    await user.click(scrim());
    await user.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Huỷ' }));
    expect(screen.getByRole('textbox', { name: 'Tên' })).toHaveValue('Bảng giá 2027');
    await user.click(scrim());
    await user.click(screen.getByRole('button', { name: 'Bỏ thay đổi' }));
    expect(await screen.findByText('Đã đóng')).toBeInTheDocument();
  });

  it('asks nothing when the text is as it was, was only searched, or was saved', async () => {
    const user = userEvent.setup();
    const { unmount } = render(<Form />);
    await user.type(screen.getByRole('textbox', { name: 'Tên' }), 'x{Backspace}');
    await user.type(screen.getByRole('searchbox', { name: 'Tìm' }), 'giá');
    await user.click(scrim());
    expect(await screen.findByText('Đã đóng')).toBeInTheDocument();
    unmount();
    const onSave = vi.fn();
    render(<Form onSave={onSave} />);
    await user.type(screen.getByRole('textbox', { name: 'Tên' }), ' mới{Enter}');
    expect(onSave).toHaveBeenCalledOnce();
    await user.click(scrim());
    expect(await screen.findByText('Đã đóng')).toBeInTheDocument();
  });

  it('still asks when what was sent could not be saved, or when a choice was made', async () => {
    const user = userEvent.setup();
    const { unmount } = render(<Form failed />);
    await user.type(screen.getByRole('textbox', { name: 'Tên' }), ' mới{Enter}');
    await user.click(scrim());
    // No host is mounted: the answer to the question is "no".
    expect(screen.queryByText('Đã đóng')).toBeNull();
    unmount();
    render(<Form />);
    await user.click(screen.getByRole('button', { name: 'Đỏ' }));
    await user.keyboard('{Escape}');
    expect(screen.queryByText('Đã đóng')).toBeNull();
  });

  it('shows a message of the screen in the sheet that covers it, then back in its place', async () => {
    const user = userEvent.setup();
    function Screen() {
      const [open, setOpen] = useState(false);
      const [failed, setFailed] = useState(false);
      return (
        <main>
          <button type="button" onClick={() => setOpen(true)}>
            Mở
          </button>
          {failed && (
            <Said>
              <p role="alert">Không lưu được</p>
            </Said>
          )}
          {open && (
            <Sheet title="Mức" onClose={() => setOpen(false)}>
              <button type="button" onClick={() => setFailed(true)}>
                Chọn
              </button>
            </Sheet>
          )}
        </main>
      );
    }
    render(<Screen />);
    await user.click(screen.getByRole('button', { name: 'Mở' }));
    await user.click(screen.getByRole('button', { name: 'Chọn' }));
    expect(within(screen.getByRole('dialog')).getByRole('alert')).toHaveTextContent('Không lưu được');
    await user.keyboard('{Escape}');
    expect(within(screen.getByRole('main')).getByRole('alert')).toBeInTheDocument();
  });

  it('closes with the browser when it was opened from a bar', async () => {
    const onClose = vi.fn();
    const { rerender } = render(
      <Sheet title="Thêm" onClose={onClose}>
        <p>Nội dung</p>
      </Sheet>,
    );
    window.dispatchEvent(new PopStateEvent('popstate'));
    expect(onClose).not.toHaveBeenCalled();
    rerender(
      <Sheet title="Thêm" overScreens onClose={onClose}>
        <p>Nội dung</p>
      </Sheet>,
    );
    window.dispatchEvent(new PopStateEvent('popstate'));
    expect(onClose).toHaveBeenCalledOnce();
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
