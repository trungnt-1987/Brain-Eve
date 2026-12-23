// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Text typed in a form that both layouts draw survives turning the phone on its side (v0.1.29).
import { act, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { asTurningPhone } from '../test-phone';
import { forgetKept, useForget, useKept, useKeptAnswer } from './useKept';
import { usePhone } from './usePhone';

let turn: (toPhone: boolean) => void;
beforeEach(() => {
  turn = asTurningPhone();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

function Form() {
  const [name, setName] = useKept('test:name', 'Bảng giá');
  return <input aria-label="Tên" value={name} onChange={(e) => setName(e.target.value)} />;
}

function Screen({ open = true }: { open?: boolean }) {
  const small = usePhone();
  if (!open) return <p>Đã đóng</p>;
  return small ? (
    <section>
      <Form />
    </section>
  ) : (
    <article>
      <Form />
    </article>
  );
}

const field = () => screen.getByRole('textbox', { name: 'Tên' });

describe('useKept', () => {
  it('keeps the text over a change of layout, there and back', async () => {
    const user = userEvent.setup();
    render(<Screen />);
    await user.type(field(), ' 2027');
    turn(false);
    expect(field().closest('article')).not.toBeNull();
    expect(field()).toHaveValue('Bảng giá 2027');
    turn(true);
    expect(field().closest('section')).not.toBeNull();
    expect(field()).toHaveValue('Bảng giá 2027');
  });

  it('forgets it when the form closes', async () => {
    const user = userEvent.setup();
    const { rerender } = render(<Screen />);
    await user.type(field(), ' 2027');
    rerender(<Screen open={false} />);
    rerender(<Screen />);
    expect(field()).toHaveValue('Bảng giá');
  });

  it('forgets what nobody shows any more on another screen', async () => {
    const user = userEvent.setup();
    function OnlyPhone() {
      return usePhone() ? <Form /> : <p>Không có biểu mẫu</p>;
    }
    render(<OnlyPhone />);
    await user.type(field(), ' 2027');
    turn(false);
    forgetKept();
    turn(true);
    expect(field()).toHaveValue('Bảng giá');
  });

  it('does not hand the text to a second form of the same name on the screen', async () => {
    const user = userEvent.setup();
    const { rerender } = render(<Form />);
    await user.type(field(), ' 2027');
    rerender(
      <>
        <Form />
        <Form />
      </>,
    );
    const [first, second] = screen.getAllByRole('textbox', { name: 'Tên' });
    expect(first).toHaveValue('Bảng giá 2027');
    expect(second).toHaveValue('Bảng giá');
  });

  it('forgets a form that lived through the turn once it closes', async () => {
    const user = userEvent.setup();
    const { rerender } = render(<Form />);
    await user.type(field(), ' 2027');
    turn(false);
    expect(field()).toHaveValue('Bảng giá 2027');
    rerender(<p>Đã đóng</p>);
    rerender(<Form />);
    expect(field()).toHaveValue('Bảng giá');
  });

  it('starts anew for another thing', async () => {
    const user = userEvent.setup();
    function Of({ id }: { id: string }) {
      const [name, setName] = useKept(`test:${id}`, id);
      return <input aria-label="Tên" value={name} onChange={(e) => setName(e.target.value)} />;
    }
    const { rerender } = render(<Of id="Một" />);
    await user.type(field(), ' đang gõ');
    rerender(<Of id="Hai" />);
    expect(field()).toHaveValue('Hai');
    rerender(<Of id="Một" />);
    expect(field()).toHaveValue('Một');
  });

  it('hands an answer that comes after the turn to the form drawn since', async () => {
    const user = userEvent.setup();
    let answer: () => void = () => undefined;
    function Sending() {
      const [name, setName] = useKept('test:sent', '');
      const send = () => void new Promise((done) => (answer = () => done(null))).then(() => setName(''));
      return (
        <>
          <input aria-label="Tên" value={name} onChange={(e) => setName(e.target.value)} />
          <button type="button" onClick={send}>
            Lưu
          </button>
        </>
      );
    }
    function Both() {
      return usePhone() ? (
        <section>
          <Sending />
        </section>
      ) : (
        <article>
          <Sending />
        </article>
      );
    }
    render(<Both />);
    await user.type(field(), 'Báo giá');
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    turn(false);
    expect(field()).toHaveValue('Báo giá');
    await act(async () => answer());
    expect(field()).toHaveValue('');
  });

  it('what the server gave goes with the form, also when it comes after the turn, and is forgotten with it', async () => {
    let answer: (link: string) => void = () => undefined;
    function SignIn() {
      const [link, setLink] = useKeptAnswer<string | null>('test:link', null);
      const start = () => void new Promise<string>((resolve) => (answer = resolve)).then(setLink);
      return (
        <>
          <button type="button" onClick={start}>
            Đăng nhập
          </button>
          <button type="button" onClick={() => setLink(null)}>
            Thôi
          </button>
          {link && <a href={link}>Mở trang</a>}
        </>
      );
    }
    function Page({ open = true }: { open?: boolean }) {
      const small = usePhone();
      if (!open) return null;
      return small ? (
        <section>
          <SignIn />
        </section>
      ) : (
        <article>
          <SignIn />
        </article>
      );
    }
    const user = userEvent.setup();
    const link = () => screen.queryByRole('link', { name: 'Mở trang' });
    const { rerender } = render(<Page />);
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    turn(false);
    await act(async () => answer('https://example.com/a'));
    expect(link()).toHaveAttribute('href', 'https://example.com/a');
    turn(true);
    expect(link()).toHaveAttribute('href', 'https://example.com/a');
    await user.click(screen.getByRole('button', { name: 'Thôi' }));
    expect(link()).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Đăng nhập' }));
    await act(async () => answer('https://example.com/b'));
    expect(link()).toHaveAttribute('href', 'https://example.com/b');
    rerender(<Page open={false} />);
    rerender(<Page />);
    expect(link()).toBeNull();
  });

  it('a dialog closed on its side forgets what only the upright layout draws in it', () => {
    function Part() {
      const [open, setOpen] = useKept('test:dialog.part', false);
      return open ? <p>Phần đang mở</p> : <button onClick={() => setOpen(true)}>Mở phần</button>;
    }
    function Dialog() {
      useForget('test:dialog.');
      return usePhone() ? <Part /> : <p>Mọi phần</p>;
    }
    const { rerender } = render(<Dialog />);
    fireEvent.click(screen.getByRole('button', { name: 'Mở phần' }));
    turn(false);
    turn(true);
    expect(screen.getByText('Phần đang mở')).toBeInTheDocument();
    turn(false);
    rerender(<p>Đã đóng</p>);
    turn(true);
    rerender(<Dialog />);
    expect(screen.queryByText('Phần đang mở')).toBeNull();
  });

  it('forgets a form that did not come back some seconds after the turn', () => {
    vi.useFakeTimers();
    function OnlyPhone({ drawn }: { drawn: boolean }) {
      return usePhone() && drawn ? <Form /> : <p>Không có biểu mẫu</p>;
    }
    const { rerender } = render(<OnlyPhone drawn />);
    fireEvent.change(field(), { target: { value: 'Bảng giá 2027' } });
    turn(false);
    // The screen reads its data first: a moment later the form is back with its text.
    rerender(<OnlyPhone drawn={false} />);
    turn(true);
    act(() => void vi.advanceTimersByTime(3000));
    rerender(<OnlyPhone drawn />);
    expect(field()).toHaveValue('Bảng giá 2027');
    turn(false);
    rerender(<OnlyPhone drawn={false} />);
    turn(true);
    act(() => void vi.advanceTimersByTime(9000));
    rerender(<OnlyPhone drawn />);
    expect(field()).toHaveValue('Bảng giá');
    vi.useRealTimers();
  });

  it('keeps a form that one layout does not show, however long the phone stays turned', () => {
    vi.useFakeTimers();
    function OnlyPhone() {
      return usePhone() ? <Form /> : <p>Không có biểu mẫu</p>;
    }
    render(<OnlyPhone />);
    fireEvent.change(field(), { target: { value: 'Bảng giá 2027' } });
    turn(false);
    act(() => void vi.advanceTimersByTime(60_000));
    turn(true);
    act(() => void vi.advanceTimersByTime(60_000));
    expect(field()).toHaveValue('Bảng giá 2027');
    // Another page: nobody comes back for it.
    turn(false);
    forgetKept();
    turn(true);
    expect(field()).toHaveValue('Bảng giá');
    vi.useRealTimers();
  });
});
