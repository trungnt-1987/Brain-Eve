// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';

import i18n from '../i18n';
import { PlanCard } from './PlanCard';

beforeEach(async () => {
  await i18n.changeLanguage('vi');
});

describe('PlanCard', () => {
  it('shows the steps and how many are done', () => {
    render(
      <PlanCard
        items={[
          { text: 'Đọc tệp', status: 'completed' },
          { text: 'Sửa lỗi', status: 'in_progress' },
          { text: 'Chạy thử', status: 'pending' },
        ]}
      />,
    );
    expect(screen.getByRole('heading', { name: 'Kế hoạch 1/3' })).toBeInTheDocument();
    expect(screen.getByLabelText('Xong')).toBeInTheDocument();
    expect(screen.getByLabelText('Đang làm')).toBeInTheDocument();
    expect(screen.getByLabelText('Chưa làm')).toBeInTheDocument();
    expect(screen.getByText('Sửa lỗi')).toBeInTheDocument();
  });

  it('draws nothing for an empty list', () => {
    const { container } = render(<PlanCard items={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
