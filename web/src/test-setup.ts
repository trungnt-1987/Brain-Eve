// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';
import { setConfirmHandler } from './ui/confirm';

// The test DOM has no canvas: answer "no context" quietly instead of printing "not implemented".
HTMLCanvasElement.prototype.getContext = function getContext() {
  return null;
} as typeof HTMLCanvasElement.prototype.getContext;

afterEach(() => {
  cleanup();
  setConfirmHandler(null);
});
