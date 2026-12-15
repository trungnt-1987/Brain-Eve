// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { Dropdown } from './Dropdown';

const OPTIONS = [
  { value: 'a', label: 'Tất cả' },
  { value: 'b', label: 'Dự án B', group: 'Dự án' },
  { value: 'c', label: 'Dự án C', group: 'Dự án' },
];

function Harness({ onCreate = () => undefined }: { onCreate?: () => void }) {
  const [value, setValue] = useState('a');
  return (
    <Dropdown
      ariaLabel="Chọn dự án"
      value={value}
      options={OPTIONS}
      onChange={setValue}
      action={{ label: 'Dự án mới…', onSelect: onCreate }}
    />
  );
}

describe('Dropdown', () => {
  it('shows the chosen row on the button and opens a list of options with its group heading', async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const button = screen.getByRole('combobox', { name: 'Chọn dự án' });
    expect(button).toHaveTextContent('Tất cả');
    expect(button).toHaveAttribute('aria-expanded', 'false');
    await user.click(button);
    expect(button).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['Tất cả', 'Dự án B', 'Dự án C', 'Dự án mới…']);
    expect(screen.getByRole('option', { name: 'Tất cả' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText('Dự án')).toBeInTheDocument();
  });

  it('picks with the mouse and closes', async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const button = screen.getByRole('combobox');
    await user.click(button);
    await user.click(screen.getByRole('option', { name: 'Dự án C' }));
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(button).toHaveTextContent('Dự án C');
  });

  it('works from the keyboard: arrows move, Enter picks, Esc and Tab close, focus stays on the button', async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const button = screen.getByRole('combobox');
    button.focus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('listbox')).toBeInTheDocument();
    await user.keyboard('{ArrowDown}{Enter}');
    expect(button).toHaveTextContent('Dự án B');
    expect(button).toHaveFocus();
    await user.keyboard('{ArrowDown}{End}');
    expect(button.getAttribute('aria-activedescendant')).toBe(screen.getByRole('option', { name: 'Dự án mới…' }).id);
    await user.keyboard('{Home}');
    expect(button.getAttribute('aria-activedescendant')).toBe(screen.getByRole('option', { name: 'Tất cả' }).id);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('listbox')).toBeNull();
    await user.keyboard('{ArrowUp}');
    expect(screen.getByRole('listbox')).toBeInTheDocument();
    await user.tab();
    expect(screen.queryByRole('listbox')).toBeNull();
  });

  it('runs the last row as an action without changing the value', async () => {
    const user = userEvent.setup();
    const create = vi.fn();
    render(<Harness onCreate={create} />);
    const button = screen.getByRole('combobox');
    await user.click(button);
    await user.click(screen.getByRole('option', { name: 'Dự án mới…' }));
    expect(create).toHaveBeenCalledTimes(1);
    expect(button).toHaveTextContent('Tất cả');
  });

  it('closes on a click outside and does nothing when disabled', async () => {
    const user = userEvent.setup();
    render(
      <>
        <p>Ngoài</p>
        <Dropdown ariaLabel="Khoá" value="a" options={OPTIONS} onChange={() => undefined} disabled />
        <Harness />
      </>,
    );
    expect(screen.getByRole('combobox', { name: 'Khoá' })).toBeDisabled();
    await user.click(screen.getByRole('combobox', { name: 'Chọn dự án' }));
    expect(screen.getByRole('listbox')).toBeInTheDocument();
    await user.click(screen.getByText('Ngoài'));
    expect(screen.queryByRole('listbox')).toBeNull();
  });
});
