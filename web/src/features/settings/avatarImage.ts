// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Turn the picture the owner picks into what the server keeps (M12 D2-31): the centre square,
// scaled to 256 x 256 and drawn again as a PNG. Drawing it again drops the photo's hidden data
// (place, camera) and anything else the file carried; the server only checks the PNG header.

/** Files the picker offers; the browser must be able to draw them. */
export const AVATAR_TYPES = 'image/png,image/jpeg,image/webp,image/gif';
/** Largest file the picker takes before drawing (the result is much smaller). */
export const AVATAR_PICK_MAX = 10 * 1024 * 1024;
/** The server's limit for the drawn PNG. */
const SERVER_MAX = 512 * 1024;
const SIDES = [256, 192, 128];

export class AvatarFileError extends Error {
  constructor(public reason: 'type' | 'size' | 'read') {
    super(reason);
  }
}

function toBlob(canvas: HTMLCanvasElement): Promise<Blob | null> {
  return new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
}

/** A square PNG of the picture, at most 256 px and under the server's size limit. */
export async function toAvatarPng(file: File): Promise<Blob> {
  if (!AVATAR_TYPES.split(',').includes(file.type)) throw new AvatarFileError('type');
  if (file.size > AVATAR_PICK_MAX) throw new AvatarFileError('size');
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    throw new AvatarFileError('read');
  }
  try {
    const side = Math.min(bitmap.width, bitmap.height);
    if (side < 1) throw new AvatarFileError('read');
    const sx = (bitmap.width - side) / 2;
    const sy = (bitmap.height - side) / 2;
    for (const out of SIDES) {
      const canvas = document.createElement('canvas');
      canvas.width = out;
      canvas.height = out;
      const ctx = canvas.getContext('2d');
      if (!ctx) throw new AvatarFileError('read');
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(bitmap, sx, sy, side, side, 0, 0, out, out);
      const blob = await toBlob(canvas);
      if (blob && blob.size <= SERVER_MAX) return blob;
    }
    throw new AvatarFileError('size');
  } finally {
    bitmap.close();
  }
}
