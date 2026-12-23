// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Text typed in a form that both layouts draw survives turning the phone on its side (v0.1.29).
import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { forgetKept, useKept } from './useKept';
import { PHONE_QUERY, usePhone } from './usePhone';

let phone = true;
const listeners = new Set<() => void>();

beforeEach(() => {
  phone = true;
  vi.stubGlobal('matchMedia', (query: string) => ({
    get matches() {
      return query === PHONE_QUERY && phone;
    },
    media: query,
    addEventListener: (_: string, fn: () => void) => listeners.add(fn),
    removeEventListener: (_: string, fn: () => void) => listeners.delete(fn),
  }));
});
afterEach(() => {
  vi.unstubAllGlobals();
  listeners.clear();
});

function turn(toPhone: boolean) {
  act(() => {
    phone = toPhone;
    listeners.forEach((fn) => fn());
  });
}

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
});
