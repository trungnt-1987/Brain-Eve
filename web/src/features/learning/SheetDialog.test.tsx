// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Sparkles } from 'lucide-react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../../i18n';
import { answerConfirm } from '../../test-utils';
import { SheetDialog } from './SheetDialog';

function show(unsaved: boolean) {
  const onClose = vi.fn();
  render(
    <SheetDialog title="Sửa kỹ năng" icon={Sparkles} onClose={onClose} closeLabel="Đóng" box="b" body="c" unsaved={unsaved}>
      <p>Nội dung</p>
    </SheetDialog>,
  );
  return onClose;
}

const WAYS = {
  Esc: () => userEvent.keyboard('{Escape}'),
  'a click outside': () => userEvent.click(document.querySelector('.key-scrim') as HTMLElement),
  'the cross': () => userEvent.click(screen.getByRole('button', { name: 'Đóng' })),
};

describe('SheetDialog on a computer', () => {
  beforeEach(() => i18n.changeLanguage('vi'));

  it.each(Object.entries(WAYS))('asks before %s drops text that is not saved', async (_name, close) => {
    const ask = answerConfirm(false, true);
    const onClose = show(true);
    await close();
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(1));
    expect(onClose).not.toHaveBeenCalled();
    await close();
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
  });

  it('closes without a question when nothing would be lost', async () => {
    const ask = answerConfirm(false);
    const onClose = show(false);
    await userEvent.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(ask).not.toHaveBeenCalled();
  });
});
