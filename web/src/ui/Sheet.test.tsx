// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The bottom sheet of the phone layout (v0.1.29): a real dialog with rows.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Pencil, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { follow } from '../sending';
import { asPhone, asTurningPhone } from '../test-phone';
import { answerConfirm } from '../test-utils';
import { confirm } from './confirm';
import { noteStep } from './layers';
import { ConfirmHost } from './ConfirmDialog';
import { ActionSheet, Said, Sheet, type SheetEntry, useLayer, useLeave, useUnsaved } from './Sheet';
import { useKept, useKeptNote } from './useKept';
import { usePhone } from './usePhone';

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

  it('closes when the grip is pulled down far enough, and comes back up when it is not', () => {
    const close = vi.fn();
    render(
      <Sheet title="Bảng giá" onClose={close}>
        <p>Nội dung</p>
      </Sheet>,
    );
    const box = screen.getByRole('dialog');
    const grip = within(box).getByRole('button', { name: 'Đóng' });
    const pull = (to: number) => {
      fireEvent.pointerDown(grip, { clientY: 100 });
      fireEvent.pointerMove(grip, { clientY: to });
      expect(box.style.translate).toBe(`0px ${to - 100}px`);
      fireEvent.pointerUp(grip, { clientY: to });
      // The browser makes a press of it; it is not a tap.
      fireEvent.click(grip);
      expect(box.style.translate).toBe('');
    };
    pull(130);
    expect(close).not.toHaveBeenCalled();
    pull(190);
    expect(close).toHaveBeenCalledOnce();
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
    const onSave = vi.fn(() => void follow(Promise.resolve()));
    render(<Form onSave={onSave} />);
    await user.type(screen.getByRole('textbox', { name: 'Tên' }), ' mới{Enter}');
    expect(onSave).toHaveBeenCalledOnce();
    await user.click(scrim());
    expect(await screen.findByText('Đã đóng')).toBeInTheDocument();
  });

  it('asks when the server refused what was sent, however the form says so, or when nothing went out yet', async () => {
    const user = userEvent.setup();
    const refuse = () => void follow(Promise.reject(new Error('400'))).catch(() => undefined);
    const { unmount } = render(<Form onSave={refuse} />);
    await user.type(screen.getByRole('textbox', { name: 'Tên' }), ' mới{Enter}');
    await user.click(scrim());
    expect(screen.queryByText('Đã đóng')).toBeNull();
    unmount();
    // The main button only opened the next step (a PIN).
    render(<Form />);
    await user.type(screen.getByRole('textbox', { name: 'Tên' }), ' mới{Enter}');
    await user.click(scrim());
    expect(screen.queryByText('Đã đóng')).toBeNull();
  });

  it('two forms in one sheet: saving one still asks for the text of the other', async () => {
    const user = userEvent.setup();
    const ask = answerConfirm(true);
    const closed = vi.fn();
    const save = (e: { preventDefault: () => void }) => {
      e.preventDefault();
      void follow(Promise.resolve());
    };
    render(
      <Sheet title="Tài khoản" onClose={closed}>
        <form onSubmit={save}>
          <input aria-label="Khoá" />
          <button type="submit">Thêm</button>
        </form>
        <form onSubmit={save}>
          <input aria-label="Tên" />
          <button type="submit">Lưu</button>
        </form>
      </Sheet>,
    );
    await user.type(screen.getByRole('textbox', { name: 'Khoá' }), 'dang-go');
    await user.type(screen.getByRole('textbox', { name: 'Tên' }), 'Chính{Enter}');
    await user.click(scrim());
    expect(ask).toHaveBeenCalledOnce();
    // Both sent: nothing is lost.
    await user.type(screen.getByRole('textbox', { name: 'Khoá' }), '{Enter}');
    await user.click(scrim());
    expect(ask).toHaveBeenCalledOnce();
    expect(closed).toHaveBeenCalledTimes(2);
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

  it('says a new message in the sheet that covers the old one', async () => {
    const user = userEvent.setup();
    function Screen() {
      const [open, setOpen] = useState(false);
      const [text, setText] = useState('Đã tải lên 1 tệp.');
      return (
        <main>
          <button type="button" onClick={() => setOpen(true)}>
            Mở
          </button>
          <Said>
            <p role="alert">{text}</p>
          </Said>
          {open && (
            <Sheet title="Thư mục mới" onClose={() => setOpen(false)}>
              <button type="button" onClick={() => setText('Đã có thư mục này.')}>
                Tạo
              </button>
            </Sheet>
          )}
        </main>
      );
    }
    render(<Screen />);
    await user.click(screen.getByRole('button', { name: 'Mở' }));
    const box = screen.getByRole('dialog');
    expect(within(box).queryByRole('alert')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    expect(within(box).getByRole('alert')).toHaveTextContent('Đã có thư mục này.');
  });

  it('asks for a form that draws its sheet itself', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const { rerender } = render(<Sheet title="Tạo Team" unsaved onClose={onClose} children="Nội dung" />);
    await user.keyboard('{Escape}');
    expect(onClose).not.toHaveBeenCalled();
    rerender(<Sheet title="Tạo Team" unsaved={false} onClose={onClose} children="Nội dung" />);
    await user.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledOnce();
  });

  it('still asks after the phone was turned on its side and back', async () => {
    const turn = asTurningPhone();
    const user = userEvent.setup();
    const onClose = vi.fn();
    function Name() {
      const [name, setName] = useKept('test:turned', '');
      return (
        <form>
          <input aria-label="Tên" value={name} onChange={(e) => setName(e.target.value)} />
          <button type="submit">Lưu</button>
        </form>
      );
    }
    function Screen() {
      return usePhone() ? (
        <Sheet title="Quy trình mới" onClose={onClose}>
          <Name />
        </Sheet>
      ) : (
        <Name />
      );
    }
    render(<Screen />);
    await user.type(screen.getByRole('textbox', { name: 'Tên' }), 'Báo giá');
    turn(false);
    turn(true);
    expect(screen.getByRole('textbox', { name: 'Tên' })).toHaveValue('Báo giá');
    await user.click(scrim());
    expect(onClose).not.toHaveBeenCalled();
    // As it was before the first letter: nothing to lose, nothing to ask.
    turn(false);
    turn(true);
    await user.clear(screen.getByRole('textbox', { name: 'Tên' }));
    await user.click(scrim());
    expect(onClose).toHaveBeenCalledOnce();
    vi.unstubAllGlobals();
  });

  describe('text typed while the phone was on its side', () => {
    const onClose = vi.fn();
    const onSave = vi.fn((): Promise<unknown> => Promise.resolve());
    function Form() {
      // The name was read from the server a moment after the form opened: nobody typed that.
      const [form, setForm] = useKept<{ name: string } | null>('test:side', null);
      const [error, setError] = useKeptNote('test:side.error', '');
      return (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            follow(onSave()).catch(() => setError('Máy chủ từ chối'));
          }}
        >
          <button type="button" onClick={() => setForm({ name: 'Báo giá' })}>
            Đọc
          </button>
          <button type="button" onClick={() => setForm({ name: 'Hợp đồng' })}>
            Mở tên khác
          </button>
          <input
            aria-label="Tên"
            value={form?.name ?? ''}
            onChange={(e) => {
              setForm({ name: e.target.value });
              setError('');
            }}
          />
          <input aria-label="Ghi chú" />
          <button type="submit">Lưu</button>
          {error && <p>{error}</p>}
        </form>
      );
    }
    function Screen() {
      return usePhone() ? (
        <Sheet title="Tên quy trình" onClose={onClose}>
          <Form />
        </Sheet>
      ) : (
        <Form />
      );
    }
    let turn: (toPhone: boolean) => void;
    beforeEach(() => {
      onClose.mockClear();
      onSave.mockClear();
      turn = asTurningPhone();
      turn(false);
    });
    afterEach(() => vi.unstubAllGlobals());

    it('asks before it is lost, not when it is as it was', async () => {
      const user = userEvent.setup();
      const ask = answerConfirm(false);
      render(<Screen />);
      await user.click(screen.getByRole('button', { name: 'Đọc' }));
      await user.type(screen.getByRole('textbox', { name: 'Tên' }), ' 2027');
      turn(true);
      expect(screen.getByRole('textbox', { name: 'Tên' })).toHaveValue('Báo giá 2027');
      await user.click(scrim());
      expect(ask).toHaveBeenCalledOnce();
      expect(onClose).not.toHaveBeenCalled();
      await user.type(screen.getByRole('textbox', { name: 'Tên' }), '{Backspace>5/}');
      await user.click(scrim());
      expect(ask).toHaveBeenCalledOnce();
      expect(onClose).toHaveBeenCalledOnce();
    });

    it('asks nothing for what a form filled in itself, or what was sent', async () => {
      const user = userEvent.setup();
      const ask = answerConfirm(false);
      const { unmount } = render(<Screen />);
      await user.click(screen.getByRole('button', { name: 'Đọc' }));
      turn(true);
      await user.click(scrim());
      expect(onClose).toHaveBeenCalledOnce();
      unmount();
      turn(false);
      render(<Screen />);
      await user.type(screen.getByRole('textbox', { name: 'Tên' }), 'Đơn hàng{Enter}');
      expect(onSave).toHaveBeenCalledOnce();
      turn(true);
      await user.click(scrim());
      expect(onClose).toHaveBeenCalledTimes(2);
      expect(ask).not.toHaveBeenCalled();
      // Typed on after it was sent: not saved again.
      turn(false);
      await user.type(screen.getByRole('textbox', { name: 'Tên' }), ' mới');
      turn(true);
      await user.click(scrim());
      expect(ask).toHaveBeenCalledOnce();
    });

    it('asks when the server refused it, and says why, also when the answer comes after the turn', async () => {
      const user = userEvent.setup();
      const ask = answerConfirm(false);
      let refuse: () => void = () => undefined;
      onSave.mockImplementationOnce(() => new Promise((_, no) => (refuse = () => no(new Error('400')))));
      render(<Screen />);
      await user.type(screen.getByRole('textbox', { name: 'Tên' }), 'Đơn hàng{Enter}');
      turn(true);
      await act(async () => refuse());
      expect(screen.getByText('Máy chủ từ chối')).toBeInTheDocument();
      await user.click(scrim());
      expect(ask).toHaveBeenCalledOnce();
      turn(false);
      turn(true);
      expect(screen.getByText('Máy chủ từ chối')).toBeInTheDocument();
      // The turn is over before the screen goes: nothing of it is left for the next one.
      await act(() => new Promise((done) => setTimeout(done)));
    });

    it('asks nothing when the form was opened for another thing since, or for a message that typing took away', async () => {
      const user = userEvent.setup();
      const ask = answerConfirm(false);
      render(<Screen />);
      await user.click(screen.getByRole('button', { name: 'Đọc' }));
      onSave.mockRejectedValueOnce(new Error('400'));
      await user.type(screen.getByRole('textbox', { name: 'Tên' }), ' 2027{Enter}');
      expect(await screen.findByText('Máy chủ từ chối')).toBeInTheDocument();
      await user.type(screen.getByRole('textbox', { name: 'Tên' }), '!');
      await user.click(screen.getByRole('button', { name: 'Mở tên khác' }));
      turn(true);
      await user.click(scrim());
      expect(ask).not.toHaveBeenCalled();
      expect(onClose).toHaveBeenCalledOnce();
    });
  });

  it('shows a message in the sheet that comes back after the phone was turned', async () => {
    const turn = asTurningPhone();
    function Screen() {
      const phone = usePhone();
      const failed = (
        <Said>
          <p role="alert">Không lưu được</p>
        </Said>
      );
      return phone ? (
        <main>
          {failed}
          <Sheet title="Mức" onClose={() => undefined}>
            <p>Mức 1</p>
          </Sheet>
        </main>
      ) : (
        <article>{failed}</article>
      );
    }
    render(<Screen />);
    turn(false);
    expect(within(screen.getByRole('article')).getByRole('alert')).toBeInTheDocument();
    turn(true);
    expect(within(screen.getByRole('dialog')).getByRole('alert')).toHaveTextContent('Không lưu được');
    vi.unstubAllGlobals();
  });

  it('leaves a message in its place when the person opens another sheet after the turn', async () => {
    const turn = asTurningPhone();
    const user = userEvent.setup();
    function Screen() {
      const phone = usePhone();
      const [open, setOpen] = useState(false);
      const failed = (
        <Said>
          <p role="alert">Không xoá được</p>
        </Said>
      );
      return phone ? (
        <main>
          {failed}
          <button type="button" onClick={() => setOpen(true)}>
            Sửa
          </button>
          {open && (
            <Sheet title="Sửa ghi nhớ" onClose={() => undefined}>
              <p>Ghi nhớ 2</p>
            </Sheet>
          )}
        </main>
      ) : (
        <article>{failed}</article>
      );
    }
    render(<Screen />);
    turn(false);
    turn(true);
    await user.click(screen.getByRole('button', { name: 'Sửa' }));
    expect(within(screen.getByRole('dialog')).queryByRole('alert')).toBeNull();
    expect(within(screen.getByRole('main')).getByRole('alert')).toHaveTextContent('Không xoá được');
    vi.unstubAllGlobals();
  });

  it('a box of its own asks on a phone only', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    function Box() {
      const leave = useLeave(true, onClose);
      return (
        <button type="button" onClick={leave}>
          Đóng
        </button>
      );
    }
    const turn = asTurningPhone();
    render(<Box />);
    await user.click(screen.getByRole('button', { name: 'Đóng' }));
    expect(onClose).not.toHaveBeenCalled();
    turn(false);
    await user.click(screen.getByRole('button', { name: 'Đóng' }));
    expect(onClose).toHaveBeenCalledOnce();
    vi.unstubAllGlobals();
  });

  it('brings an error below the edge into view, once', async () => {
    const user = userEvent.setup();
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    function Form() {
      const [tries, setTries] = useState(0);
      return (
        <Sheet title="Thêm" onClose={() => undefined}>
          <button type="button" onClick={() => setTries(tries + 1)}>
            Lưu
          </button>
          <i>{tries}</i>
          {tries > 0 && <p role="alert">Chưa lưu được</p>}
        </Sheet>
      );
    }
    render(<Form />);
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(scroll).toHaveBeenCalledOnce());
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(scroll).toHaveBeenCalledOnce();
    Reflect.deleteProperty(Element.prototype, 'scrollIntoView');
  });

  describe('with the browser’s Back', () => {
    beforeEach(() => {
      window.history.replaceState({ idx: 0 }, '', '/');
      window.history.pushState({ idx: 1 }, '', '/tasks');
      noteStep();
    });
    const backed = () => new Promise((done) => window.setTimeout(done, 60));

    it('closes the sheet on top and stays on the screen', async () => {
      const outer = vi.fn();
      const left = vi.fn();
      window.addEventListener('popstate', left);
      function Two() {
        const [open, setOpen] = useState(true);
        return (
          <Sheet title="Thông báo" onClose={outer}>
            {open && (
              <Sheet title="Một thông báo" onClose={() => setOpen(false)}>
                <p>Nội dung</p>
              </Sheet>
            )}
          </Sheet>
        );
      }
      render(<Two />);
      window.history.back();
      await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Một thông báo' })).toBeNull());
      await act(backed);
      expect(window.location.pathname).toBe('/tasks');
      expect(outer).not.toHaveBeenCalled();
      window.history.back();
      await waitFor(() => expect(outer).toHaveBeenCalledOnce());
      await act(backed);
      expect(window.location.pathname).toBe('/tasks');
      // The router never heard of it.
      expect(left).not.toHaveBeenCalled();
      window.removeEventListener('popstate', left);
    });

    it('closes a sheet on the first screen of a visit too, then leaves as if it had not been there', async () => {
      const left = vi.fn();
      window.addEventListener('popstate', left);
      // The page before Eve, then Eve's first screen: nothing of Eve is under it.
      window.history.replaceState({ page: 'trước' }, '', '/truoc');
      window.history.pushState({ idx: 0, key: 'k' }, '', '/files');
      noteStep();
      function One() {
        const [open, setOpen] = useState(true);
        return open ? (
          <Sheet title="Tệp" onClose={() => setOpen(false)}>
            <p>Nội dung</p>
          </Sheet>
        ) : null;
      }
      render(<One />);
      window.history.back();
      await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
      await act(backed);
      expect(window.location.pathname).toBe('/files');
      expect(left).not.toHaveBeenCalled();
      window.history.back();
      await waitFor(() => expect(window.location.pathname).toBe('/truoc'));
      window.removeEventListener('popstate', left);
    });

    it('knows the copy of the first screen again after a reload, and after Back and Forward', async () => {
      const close = vi.fn();
      const step = async (go: () => void) => {
        go();
        await act(backed);
      };
      window.history.replaceState({ page: 'trước' }, '', '/truoc');
      window.history.pushState({ idx: 0, key: 'k' }, '', '/files');
      noteStep();
      const one = render(<Sheet title="Tệp" onClose={close}>x</Sheet>);
      one.unmount();
      expect(window.history.state).toMatchObject({ idx: 1, twin: true });
      // The router puts a filter in the address of the copy.
      window.history.replaceState({ idx: 1, key: 'l' }, '', '/files?q=a');
      noteStep();
      expect(window.history.state).toMatchObject({ idx: 1, key: 'l', twin: true });
      // Reloaded there: Back leaves at once, no press is lost on the same screen.
      await step(() => window.history.back());
      expect(window.location.pathname).toBe('/truoc');
      // Forward to the screen, then to its copy: the router draws nothing anew and says nothing.
      await step(() => window.history.forward());
      noteStep();
      await step(() => window.history.forward());
      expect(window.location.search).toBe('?q=a');
      render(<Sheet title="Tệp" onClose={close}>x</Sheet>);
      await step(() => window.history.back());
      expect(close).toHaveBeenCalledOnce();
      expect(window.location.pathname).toBe('/files');
    });

    it('closes a box of its own over a sheet, not the sheet under it, and only on a phone', async () => {
      const under = vi.fn();
      const box = vi.fn();
      function Box() {
        useLayer(box);
        return <p>Hộp</p>;
      }
      const Both = () => (
        <Sheet title="Dưới" onClose={under}>
          <Box />
        </Sheet>
      );
      const turn = asTurningPhone();
      render(<Both />);
      window.history.back();
      await waitFor(() => expect(box).toHaveBeenCalledOnce());
      await act(backed);
      expect(window.location.pathname).toBe('/tasks');
      expect(under).not.toHaveBeenCalled();
      turn(false);
      window.history.back();
      await waitFor(() => expect(under).toHaveBeenCalledOnce());
      expect(box).toHaveBeenCalledOnce();
      vi.unstubAllGlobals();
    });

    it('answers no to a question that is open', async () => {
      asPhone();
      render(<ConfirmHost />);
      const answer = confirm({ body: 'Xoá bot này?' });
      await screen.findByRole('alertdialog');
      window.history.back();
      await expect(answer).resolves.toBe(false);
      await act(backed);
      expect(screen.queryByRole('alertdialog')).toBeNull();
      expect(window.location.pathname).toBe('/tasks');
      vi.unstubAllGlobals();
    });

    it('takes a question away with a no when the phone is turned', async () => {
      const turn = asTurningPhone();
      render(<ConfirmHost />);
      const answer = confirm({ body: 'Xoá bot này?' });
      await screen.findByRole('alertdialog');
      turn(false);
      await expect(answer).resolves.toBe(false);
      vi.unstubAllGlobals();
    });

    it('asks before typed text is lost, and leaves the screen when no sheet is open', async () => {
      const user = userEvent.setup();
      render(
        <>
          <Form />
          <ConfirmHost />
        </>,
      );
      await user.type(screen.getByRole('textbox', { name: 'Tên' }), ' 2027');
      window.history.back();
      await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Bỏ thay đổi' }));
      expect(await screen.findByText('Đã đóng')).toBeInTheDocument();
      await act(backed);
      expect(window.location.pathname).toBe('/tasks');
      window.history.back();
      await waitFor(() => expect(window.location.pathname).toBe('/'));
    });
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
    // Drawn at once (a phone turned back), the inner one still stands over the outer one.
    const wrap = (name: string) => screen.getByRole('dialog', { name }).closest<HTMLElement>('.sheet-wrap');
    expect(wrap('Dưới')?.style.zIndex).toBe('');
    expect(wrap('Trên')?.style.zIndex).toBe('calc(var(--z-sheet) + 1)');
  });

  it('believes the form that says whether its text is saved', async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <Sheet title="Nhãn" unsaved={false} onClose={onClose}>
        <form>
          <input aria-label="Nhãn mới" />
          <button type="submit">Thêm</button>
        </form>
      </Sheet>,
    );
    await user.type(screen.getByRole('textbox', { name: 'Nhãn mới' }), ' ');
    await user.click(scrim());
    expect(onClose).toHaveBeenCalledOnce();
  });
});
