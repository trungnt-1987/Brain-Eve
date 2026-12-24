// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';

import i18n from '../i18n';
import { confirm } from './confirm';
import { ConfirmHost } from './ConfirmDialog';

beforeEach(async () => {
  await i18n.changeLanguage('vi');
});

/** Ask a question and keep its answer for later. */
function ask(options: Parameters<typeof confirm>[0]): { answer: () => boolean | undefined } {
  let result: boolean | undefined;
  void confirm(options).then((value) => {
    result = value;
  });
  return { answer: () => result };
}

describe('ConfirmHost', () => {
  it('says no when no host is mounted', async () => {
    await expect(confirm({ body: 'Xoá?' })).resolves.toBe(false);
  });

  it('draws an alert dialog with the question, starts on Huỷ and agrees with the main button', async () => {
    const user = userEvent.setup();
    render(<ConfirmHost />);
    const q = ask({ title: 'Xoá trợ lý này?', body: 'Không khôi phục được.', confirmLabel: 'Xoá', tone: 'danger' });
    const dialog = await screen.findByRole('alertdialog', { name: 'Xoá trợ lý này?' });
    expect(dialog).toHaveAccessibleDescription('Không khôi phục được.');
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    await waitFor(() => expect(screen.getByRole('button', { name: 'Huỷ' })).toHaveFocus());
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    await waitFor(() => expect(q.answer()).toBe(true));
    expect(screen.queryByRole('alertdialog')).toBeNull();
  });

  it('uses plain defaults: "Xác nhận thao tác" and "Đồng ý"', async () => {
    render(<ConfirmHost />);
    ask({ body: 'Tiếp tục?' });
    expect(await screen.findByRole('alertdialog', { name: 'Xác nhận thao tác' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Đồng ý' })).toBeInTheDocument();
  });

  it('answers no on Huỷ, on Esc and on a click on the dimmed page', async () => {
    const user = userEvent.setup();
    render(<ConfirmHost />);
    const first = ask({ body: 'Một?' });
    await user.click(await screen.findByRole('button', { name: 'Huỷ' }));
    await waitFor(() => expect(first.answer()).toBe(false));

    const second = ask({ body: 'Hai?' });
    await screen.findByRole('alertdialog');
    await user.keyboard('{Escape}');
    await waitFor(() => expect(second.answer()).toBe(false));
    expect(screen.queryByRole('alertdialog')).toBeNull();

    const third = ask({ body: 'Ba?' });
    const dialog = await screen.findByRole('alertdialog');
    await user.pointer({ target: dialog.parentElement as HTMLElement, keys: '[MouseLeft]' });
    await waitFor(() => expect(third.answer()).toBe(false));
  });

  it('keeps Tab inside the dialog', async () => {
    const user = userEvent.setup();
    render(<ConfirmHost />);
    ask({ body: 'Tiếp?' });
    await screen.findByRole('alertdialog');
    const cancel = screen.getByRole('button', { name: 'Huỷ' });
    const agree = screen.getByRole('button', { name: 'Đồng ý' });
    await user.tab();
    expect(agree).toHaveFocus();
    await user.tab();
    expect(cancel).toHaveFocus();
    await user.tab({ shift: true });
    expect(agree).toHaveFocus();
  });

  it('lets questions that arrive together wait their turn', async () => {
    const user = userEvent.setup();
    render(<ConfirmHost />);
    const a = ask({ title: 'Câu A', body: 'a' });
    const b = ask({ title: 'Câu B', body: 'b' });
    await user.click(await screen.findByRole('button', { name: 'Đồng ý' }));
    await waitFor(() => expect(a.answer()).toBe(true));
    expect(await screen.findByRole('alertdialog', { name: 'Câu B' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Huỷ' }));
    await waitFor(() => expect(b.answer()).toBe(false));
  });

  it('drops the second tap of a double tap, not a tap elsewhere or later', async () => {
    let under = 0;
    render(
      <>
        <button type="button" onClick={() => (under += 1)}>
          Dưới
        </button>
        <ConfirmHost />
      </>,
    );
    const beneath = screen.getByRole('button', { name: 'Dưới' });
    const settle = (ms: number) => act(() => new Promise((done) => setTimeout(done, ms)));
    ask({ body: 'Duyệt?' });
    fireEvent.click(await screen.findByRole('button', { name: 'Đồng ý' }), { detail: 1, clientX: 200, clientY: 800 });
    await settle(20);
    fireEvent.click(beneath, { detail: 1, clientX: 60, clientY: 800 });
    expect(under).toBe(1);
    fireEvent.click(beneath, { detail: 2, clientX: 203, clientY: 798 });
    expect(under).toBe(1);
    fireEvent.click(beneath, { detail: 1, clientX: 200, clientY: 800 });
    expect(under).toBe(2);
    ask({ body: 'Nữa?' });
    fireEvent.click(await screen.findByRole('button', { name: 'Huỷ' }), { detail: 1, clientX: 200, clientY: 800 });
    await settle(450);
    fireEvent.click(beneath, { detail: 1, clientX: 200, clientY: 800 });
    expect(under).toBe(3);
  });

  it('answers no to an open question when the host goes away', async () => {
    const view = render(<ConfirmHost />);
    const q = ask({ body: 'Còn đó?' });
    await screen.findByRole('alertdialog');
    act(() => view.unmount());
    await waitFor(() => expect(q.answer()).toBe(false));
  });
});
