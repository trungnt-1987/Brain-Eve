// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Settings › Display (M9.2).
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { DISPLAY_DEFAULTS, jsonResponse, routedFetch } from '../../test-utils';
import { formatDate } from '../../ui/datetime';
import { loadDisplay, resetDisplay } from '../../ui/display';
import { setFontSize, setTheme } from '../../ui/theme';
import { DisplaySection } from './DisplaySection';

let api: ReturnType<typeof routedFetch>;

function sent(): unknown[] {
  return api.fn.mock.calls
    .filter((c) => c[1]?.method === 'PATCH' && String(c[0]) === '/api/auth/display')
    .map((c) => JSON.parse(String(c[1]?.body)));
}

beforeEach(async () => {
  api = routedFetch();
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  window.localStorage.clear();
  setTheme('system');
  setFontSize('medium');
  resetDisplay();
  await i18n.changeLanguage('vi');
  await loadDisplay();
});

afterEach(() => {
  vi.unstubAllGlobals();
  resetDisplay();
  setFontSize('medium');
});

function row(name: string): HTMLElement {
  const group = screen.getByRole('radiogroup', { name });
  return group.closest('.set-row') as HTMLElement;
}

describe('Settings › Display', () => {
  it('shows both groups and says where each choice is kept', () => {
    render(<DisplaySection />);
    expect(screen.getByRole('heading', { name: 'Giao diện' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Ngôn ngữ và khu vực' })).toBeInTheDocument();
    expect(within(row('Chế độ màu')).getByText('Trình duyệt này')).toBeInTheDocument();
    expect(within(row('Bảng màu')).getByText('Mọi thiết bị')).toBeInTheDocument();
    expect(within(row('Cỡ chữ')).getByText('Trình duyệt này')).toBeInTheDocument();
    expect(within(row('Ngôn ngữ')).getByText('Mọi thiết bị')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Eve Xanh' })).toBeChecked();
  });

  it('turns the brain graph off for every device', async () => {
    render(<DisplaySection />);
    expect(within(row('Đồ thị bộ não')).getByText('Mọi thiết bị')).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Bật đồ thị' })).toBeChecked();
    await userEvent.setup().click(screen.getByRole('radio', { name: 'Tắt đồ thị' }));
    await waitFor(() => expect(sent()).toContainEqual({ graph: false }));
    expect(screen.getByRole('radio', { name: 'Tắt đồ thị' })).toBeChecked();
  });

  it('switches the colour mode and shows the schedule times only for "By time"', async () => {
    const user = userEvent.setup();
    render(<DisplaySection />);
    expect(screen.queryByLabelText('Sáng từ')).not.toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: 'Tối' }));
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(within(row('Chế độ màu')).getByRole('status')).toHaveTextContent('Đã lưu');
    await user.click(screen.getByRole('radio', { name: 'Theo giờ' }));
    expect(screen.getByLabelText('Sáng từ')).toHaveValue('06:00');
    expect(screen.getByLabelText('Tối từ')).toHaveValue('18:00');
    expect(['light', 'dark']).toContain(document.documentElement.dataset.theme);
    // Nothing about light/dark goes to the server.
    expect(sent()).toEqual([]);
  });

  it('saves the palette for every device and paints it', async () => {
    const user = userEvent.setup();
    render(<DisplaySection />);
    const names = within(row('Bảng màu'))
      .getAllByRole('radio')
      .map((radio) => radio.getAttribute('aria-label') ?? radio.closest('label')?.textContent?.trim());
    expect(names).toHaveLength(6);
    await user.click(screen.getByRole('radio', { name: 'Rừng' }));
    expect(document.documentElement.dataset.palette).toBe('forest');
    await waitFor(() => expect(within(row('Bảng màu')).getByRole('status')).toHaveTextContent('Đã lưu'));
    expect(sent()).toEqual([{ palette: 'forest' }]);
    expect(window.localStorage.getItem('eve.palette')).toBe('forest');
    await user.click(screen.getByRole('radio', { name: 'Eve Xanh' }));
    expect(document.documentElement.dataset.palette).toBeUndefined();
  });

  it('puts the old palette back when the server refuses', async () => {
    api.queue('PATCH /api/auth/display', jsonResponse(500, { error: { code: 'boom', message: 'x' } }));
    const user = userEvent.setup();
    render(<DisplaySection />);
    await user.click(screen.getByRole('radio', { name: 'Tím đêm' }));
    await waitFor(() =>
      expect(within(row('Bảng màu')).getByRole('status')).toHaveTextContent('Chưa lưu được, đã giữ lựa chọn cũ'),
    );
    expect(document.documentElement.dataset.palette).toBeUndefined();
    expect(screen.getByRole('radio', { name: 'Eve Xanh' })).toBeChecked();
  });

  it('changes the font size in this browser only', async () => {
    const user = userEvent.setup();
    render(<DisplaySection />);
    await user.click(screen.getByRole('radio', { name: 'Lớn' }));
    expect(document.documentElement.dataset.fontSize).toBe('large');
    expect(sent()).toEqual([]);
  });

  it('saves language, date format, clock and time zone on the server', async () => {
    const user = userEvent.setup();
    render(<DisplaySection />);
    await user.click(screen.getByRole('combobox', { name: 'Định dạng ngày' }));
    await user.click(screen.getByRole('option', { name: /năm-tháng-ngày$/ }));
    await user.click(screen.getByRole('radio', { name: '12 giờ' }));
    await user.selectOptions(screen.getByRole('combobox', { name: 'Múi giờ' }), 'Europe/Berlin');
    await waitFor(() => expect(sent()).toHaveLength(3));
    // Each change names only its own field, so one screen cannot wipe another's choice.
    expect(sent()).toEqual([{ date_format: 'ymd' }, { hour12: true }, { timezone: 'Europe/Berlin' }]);
    expect(formatDate('2026-11-27T08:00:00Z')).toBe('2026-11-27');
    // Back to the server's zone.
    await user.selectOptions(screen.getByRole('combobox', { name: 'Múi giờ' }), '');
    await waitFor(() => expect(sent()).toHaveLength(4));
    expect((sent()[3] as { timezone: unknown }).timezone).toBeNull();
    expect(screen.getByRole('option', { name: /Theo máy chủ: \(UTC\+07:00\) Asia\/Ho Chi Minh/ })).toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: 'English' }));
    expect(await screen.findByRole('heading', { name: 'Language and region' })).toBeInTheDocument();
    // Said in the language just picked.
    const row = screen.getByRole('radio', { name: 'English' }).closest('.set-row, li, div[class*="row"]') as HTMLElement;
    expect(await within(row).findByText('Saved')).toBeInTheDocument();
    expect(window.localStorage.getItem('eve.lang')).toBe('en');
  });

  it('shows each date format on two lines and works from the keyboard', async () => {
    const user = userEvent.setup();
    render(<DisplaySection />);
    const box = screen.getByRole('combobox', { name: 'Định dạng ngày' });
    expect(box).toHaveAttribute('aria-expanded', 'false');
    expect(box).toHaveTextContent(/ngày\/tháng\/năm$/);
    box.focus();
    await user.keyboard('{ArrowDown}');
    expect(box).toHaveAttribute('aria-expanded', 'true');
    const options = within(screen.getByRole('listbox', { name: 'Định dạng ngày' })).getAllByRole('option');
    expect(options).toHaveLength(4);
    expect(options[0]).toHaveAttribute('aria-selected', 'true');
    expect(box).toHaveAttribute('aria-activedescendant', options[0]?.id);
    // Escape closes without a change.
    await user.keyboard('{Escape}');
    expect(box).toHaveAttribute('aria-expanded', 'false');
    expect(sent()).toEqual([]);
    // Down to "ngày.tháng.năm" (the last one) and Enter picks it.
    await user.keyboard('{ArrowDown}{End}{Enter}');
    expect(box).toHaveAttribute('aria-expanded', 'false');
    await waitFor(() => expect(sent()).toEqual([{ date_format: 'dmy_dot' }]));
    expect(box).toHaveFocus();
  });

  it('applies the choices saved on another device', async () => {
    api.queue(
      'GET /api/auth/display',
      jsonResponse(200, { ...DISPLAY_DEFAULTS, palette: 'amber', language: 'en', date_format: 'dmy_dot' }),
    );
    await loadDisplay();
    render(<DisplaySection />);
    expect(document.documentElement.dataset.palette).toBe('amber');
    expect(i18n.language).toBe('en');
    expect(screen.getByRole('radio', { name: 'Amber' })).toBeChecked();
    expect(formatDate('2026-11-27T08:00:00Z')).toBe('27.11.2026');
  });
});
