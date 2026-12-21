// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import assert from 'node:assert/strict';
import test from 'node:test';

import { imageSize } from '../src/imagesize.js';

// Smallest real pictures, built by hand so the test needs no files.
const PNG = Buffer.concat([
  Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 13]),
  Buffer.from('IHDR', 'latin1'),
  Buffer.from([0, 0, 1, 0x2c, 0, 0, 0, 0xc8, 8, 2, 0, 0, 0]), // 300 x 200
]);

function jpeg(width, height) {
  const sof = Buffer.alloc(19);
  sof.writeUInt8(0xff, 0);
  sof.writeUInt8(0xc0, 1);
  sof.writeUInt16BE(17, 2);
  sof.writeUInt8(8, 4);
  sof.writeUInt16BE(height, 5);
  sof.writeUInt16BE(width, 7);
  const app0 = Buffer.from([0xff, 0xe0, 0, 4, 0x4a, 0x46]);
  return Buffer.concat([Buffer.from([0xff, 0xd8]), app0, sof]);
}

test('png, jpeg, gif and webp sizes', () => {
  assert.deepEqual(imageSize(PNG), { width: 300, height: 200 });
  assert.deepEqual(imageSize(jpeg(640, 480)), { width: 640, height: 480 });
  const gif = Buffer.alloc(13);
  gif.write('GIF89a', 0, 'latin1');
  gif.writeUInt16LE(50, 6);
  gif.writeUInt16LE(40, 8);
  assert.deepEqual(imageSize(gif), { width: 50, height: 40 });
  const lossy = Buffer.alloc(30);
  lossy.write('RIFF', 0, 'latin1');
  lossy.write('WEBP', 8, 'latin1');
  lossy.write('VP8 ', 12, 'latin1');
  lossy.writeUInt16LE(321, 26);
  lossy.writeUInt16LE(123, 28);
  assert.deepEqual(imageSize(lossy), { width: 321, height: 123 });
  const extended = Buffer.alloc(30);
  extended.write('RIFF', 0, 'latin1');
  extended.write('WEBP', 8, 'latin1');
  extended.write('VP8X', 12, 'latin1');
  extended.writeUIntLE(999, 24, 3); // width - 1
  extended.writeUIntLE(499, 27, 3); // height - 1
  assert.deepEqual(imageSize(extended), { width: 1000, height: 500 });
  const lossless = Buffer.alloc(30);
  lossless.write('RIFF', 0, 'latin1');
  lossless.write('WEBP', 8, 'latin1');
  lossless.write('VP8L', 12, 'latin1');
  lossless[20] = 0x2f;
  // width 100 -> 99, height 60 -> 59, packed in 14 bits each.
  const packed = 99 | (59 << 14);
  lossless.writeUInt32LE(packed, 21);
  assert.deepEqual(imageSize(lossless), { width: 100, height: 60 });
});

test('anything else, or a cut picture, has no size', () => {
  assert.equal(imageSize(Buffer.from('%PDF-1.4')), null);
  assert.equal(imageSize(Buffer.alloc(0)), null);
  assert.equal(imageSize('not a buffer'), null);
  assert.equal(imageSize(Buffer.from([0xff, 0xd8, 0xff, 0xe0, 0, 2])), null);
  assert.equal(imageSize(PNG.subarray(0, 18)), null);
  assert.equal(imageSize(jpeg(0, 10)), null);
});
