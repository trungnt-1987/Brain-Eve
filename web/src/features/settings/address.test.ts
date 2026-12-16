// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from 'vitest';

import { readAddress, withAddress } from './AccountSection';

describe('how Eve addresses the person (v0.1.13)', () => {
  it('writes one line at the top and reads it back', () => {
    const text = withAddress('Trả lời ngắn gọn.', 'em', 'anh');
    expect(text).toBe('Xưng hô: Eve tự xưng "em", gọi người dùng là "anh".\nTrả lời ngắn gọn.');
    expect(readAddress(text)).toEqual({ self: 'em', owner: 'anh' });
  });

  it('replaces the line instead of adding another, and removes it when both are empty', () => {
    const once = withAddress('', 'em', 'anh');
    const twice = withAddress(once, 'mình', 'bạn');
    expect(twice.match(/Xưng hô:/g)).toHaveLength(1);
    expect(withAddress(twice, '', '')).toBe('');
  });

  it('fills the missing half with a neutral word and drops quotes', () => {
    expect(withAddress('', 'e"m', '')).toBe('Xưng hô: Eve tự xưng "em", gọi người dùng là "bạn".');
  });
});
