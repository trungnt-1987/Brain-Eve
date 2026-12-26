// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import { ImagesSection } from './ImagesSection';

let fetchMock: ReturnType<typeof routedFetch>;
let saved: { daily_max: number; quality: string };

beforeEach(async () => {
  saved = { daily_max: 30, quality: 'medium' };
  fetchMock = routedFetch({
    'GET /api/images/settings': () => jsonResponse(200, { settings: saved, used_today: 3, available: false }),
    'PUT /api/images/settings': (init) => {
      saved = JSON.parse(String(init?.body)) as typeof saved;
      return jsonResponse(200, { settings: saved, used_today: 3, available: false });
    },
  });
  vi.stubGlobal('fetch', fetchMock.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

const puts = () => fetchMock.fn.mock.calls.filter(([url, init]) => String(url).endsWith('/api/images/settings') && init?.method === 'PUT');

describe('ImagesSection (5D)', () => {
  it('shows today\'s use, says ChatGPT is missing and saves the limit and quality', async () => {
    render(
      <MemoryRouter>
        <ImagesSection />
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    expect(await screen.findByText('Hôm nay: 3/30 ảnh')).toBeInTheDocument();
    expect(screen.getByText(/Chưa có tài khoản ChatGPT đăng nhập/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Mở Models AI' })).toHaveAttribute('href', '/settings/models');

    const box = screen.getByRole('spinbutton', { name: 'Số ảnh mỗi ngày' });
    await user.clear(box);
    await user.type(box, '999{Enter}');
    expect(await screen.findByText('Nhập số nguyên từ 0 đến 500.')).toBeInTheDocument();
    expect(puts()).toHaveLength(0);
    // Emptied and left: no number, not 0 = off (QA1-05).
    await user.clear(box);
    await user.tab();
    expect(await screen.findByText('Nhập số nguyên từ 0 đến 500.')).toBeInTheDocument();
    expect(puts()).toHaveLength(0);

    await user.type(box, '0{Enter}');
    await waitFor(() => expect(saved).toEqual({ daily_max: 0, quality: 'medium' }));
    expect(await screen.findByText('Đang tắt')).toBeInTheDocument();

    await user.click(within(screen.getByRole('radiogroup', { name: 'Chất lượng mặc định' })).getByRole('radio', { name: 'Cao' }));
    await waitFor(() => expect(saved).toEqual({ daily_max: 0, quality: 'high' }));
  });
});
