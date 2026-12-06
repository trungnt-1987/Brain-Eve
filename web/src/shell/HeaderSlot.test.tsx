// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The top bar's "approvals" slot (2E): empty by default, filled by a later feature.
import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import { HeaderSlot, type HeaderSlotProps, registerHeaderSlot } from './HeaderSlot';

afterEach(() => registerHeaderSlot('approvals', null));

describe('HeaderSlot', () => {
  it('draws nothing while empty', () => {
    const { container } = render(<HeaderSlot name="approvals" liveVersion={0} screenId={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('draws what a feature registered, with the live signals', () => {
    function Approvals({ liveVersion, screenId }: HeaderSlotProps) {
      return <button type="button">{`Phê duyệt ${liveVersion} ${screenId ?? '-'}`}</button>;
    }
    registerHeaderSlot('approvals', Approvals);
    render(<HeaderSlot name="approvals" liveVersion={3} screenId="chat" />);
    expect(screen.getByRole('button', { name: 'Phê duyệt 3 chat' })).toBeInTheDocument();
  });
});
