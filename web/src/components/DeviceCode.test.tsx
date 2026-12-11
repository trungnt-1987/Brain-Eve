// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { DeviceCode } from './DeviceCode';

describe('DeviceCode', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('vi');
  });

  it('shows the code and copies it', async () => {
    const user = userEvent.setup();
    const write = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);
    render(<DeviceCode code="B490-B5AA" />);
    expect(screen.getByText('B490-B5AA')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Sao chép mã' }));
    expect(write).toHaveBeenCalledWith('B490-B5AA');
    expect(await screen.findByRole('button', { name: 'Đã chép' })).toBeInTheDocument();
  });

  it('still shows the code when the clipboard is not available', async () => {
    const user = userEvent.setup();
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('no clipboard'));
    render(<DeviceCode code="B490-B5AA" />);
    await user.click(screen.getByRole('button', { name: 'Sao chép mã' }));
    expect(screen.getByText('B490-B5AA')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sao chép mã' })).toBeInTheDocument();
  });
});
