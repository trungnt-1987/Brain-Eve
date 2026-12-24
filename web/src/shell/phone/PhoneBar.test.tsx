// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The top bar of the phone layout (v0.1.29): what a screen hands to it and what waits behind "⋯".
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
import { PageIntro } from '../../ui/PageIntro';
import { BarButton, PageNote, PhoneHead } from './PhoneBar';

beforeEach(async () => {
  await i18n.changeLanguage('vi');
});
afterEach(() => vi.unstubAllGlobals());

const banner = () => within(screen.getByRole('banner'));

describe('PhoneHead', () => {
  it('shows the buttons of the screen in the bar and its rows behind "⋯", the red one last', async () => {
    asPhone();
    const user = userEvent.setup();
    const add = vi.fn();
    render(
      <MemoryRouter>
        <PhoneScreen title="Webhook" help="Nhận sự kiện từ hệ thống khác.">
          <PhoneHead
            menu={[
              { icon: Pencil, label: 'Đổi tên', onSelect: add },
              '-',
              { icon: Trash2, label: 'Xoá', danger: true, onSelect: add },
            ]}
          >
            <BarButton icon={Plus} main label="Tạo webhook" onClick={add} />
          </PhoneHead>
          <PageNote>
            <p>Mỗi webhook có khoá riêng.</p>
          </PageNote>
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(banner().getByRole('button', { name: 'Tạo webhook' }));
    expect(add).toHaveBeenCalledTimes(1);
    // The explanation is not on the page.
    expect(screen.queryByText('Mỗi webhook có khoá riêng.')).toBeNull();
    await user.click(banner().getByRole('button', { name: 'Thao tác của trang' }));
    const rows = within(screen.getByRole('dialog', { name: 'Webhook' })).getAllByRole('button');
    expect(rows.slice(1).map((r) => r.textContent)).toEqual(['Đổi tên', 'Giải thích trang này', 'Xoá']);
    await user.click(screen.getByRole('button', { name: 'Giải thích trang này' }));
    const help = within(screen.getByRole('dialog', { name: 'Giải thích: Webhook' }));
    expect(help.getByText('Nhận sự kiện từ hệ thống khác.')).toBeInTheDocument();
    expect(help.getByText('Mỗi webhook có khoá riêng.')).toBeInTheDocument();
  });

  it('turns into a search box and back, forgetting what was typed', async () => {
    asPhone();
    const user = userEvent.setup();
    function Search() {
      const [value, onChange] = useState('');
      return (
        <>
          <PhoneHead search={{ value, onChange, label: 'Tìm tệp' }} />
          <output>{value}</output>
        </>
      );
    }
    render(
      <MemoryRouter>
        <PhoneScreen title="Tệp tin">
          <Search />
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(banner().getByRole('button', { name: 'Tìm tệp' }));
    const field = banner().getByRole('searchbox', { name: 'Tìm tệp' });
    expect(field).toHaveFocus();
    await user.type(field, 'giá');
    expect(screen.getByRole('status')).toHaveTextContent('giá');
    await user.click(banner().getByRole('button', { name: 'Xoá chữ đang tìm' }));
    expect(field).toHaveValue('');
    await user.type(field, 'x');
    await user.click(banner().getByRole('button', { name: 'Đóng ô tìm' }));
    expect(screen.getByRole('status')).toHaveTextContent('');
    expect(banner().getByRole('heading', { level: 1, name: 'Tệp tin' })).toBeInTheDocument();
  });

  it('gives the bar to the head shown last, with its own way back', async () => {
    asPhone();
    const user = userEvent.setup();
    function Two() {
      const [open, setOpen] = useState(false);
      return (
        <>
          <PhoneHead>
            <BarButton icon={Plus} label="Mở cuộc chat" onClick={() => setOpen(true)} />
          </PhoneHead>
          {open && <PhoneHead title="Ngọc Lan" sub="Zalo" back={{ label: 'Quay lại', onClick: () => setOpen(false) }} />}
        </>
      );
    }
    render(
      <MemoryRouter>
        <PhoneScreen title="Chatbot">
          <Two />
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(banner().getByRole('button', { name: 'Mở cuộc chat' }));
    expect(banner().getByRole('heading', { level: 2, name: 'Ngọc Lan' })).toBeInTheDocument();
    expect(banner().queryByRole('button', { name: 'Mở cuộc chat' })).toBeNull();
    await user.click(banner().getByRole('button', { name: 'Quay lại' }));
    expect(banner().getByRole('heading', { level: 1, name: 'Chatbot' })).toBeInTheDocument();
  });

  it('draws nothing on a computer, where the explanation stays on the page', () => {
    render(
      <MemoryRouter>
        <PhoneScreen title="Webhook">
          <PhoneHead>
            <BarButton icon={Plus} label="Tạo webhook" />
          </PhoneHead>
          <PageIntro text="Nhận sự kiện từ hệ thống khác." />
        </PhoneScreen>
      </MemoryRouter>,
    );
    expect(screen.queryByRole('button', { name: 'Tạo webhook' })).toBeNull();
    expect(screen.getByText('Nhận sự kiện từ hệ thống khác.')).toBeInTheDocument();
  });
});
