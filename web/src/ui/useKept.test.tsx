// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Text typed in a form that both layouts draw survives turning the phone on its side (v0.1.29).
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { asTurningPhone } from '../test-phone';
import { forgetKept, useKept } from './useKept';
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
});
