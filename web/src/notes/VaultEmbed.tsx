// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// An Obsidian embed of a file in a note, ``![[ảnh/pixel.png]]`` (QA3-006): a picture of the
// Brain is shown in place, any other file is a link that opens it. The file comes from the
// Brain itself (same origin, through the Tệp tin API), never from another site. Obsidian also
// writes only the file name when the picture sits in another folder: when the path as written
// has no file, the first file of the Brain with that name is used.
import { useState } from 'react';

import { rawUrl, searchFiles } from '../features/files/api';
import { isImage } from './wikilinks';

const clean = (target: string) => target.trim().replace(/\\/g, '/').replace(/^\/+/, '');
const nameOf = (path: string) => path.slice(path.lastIndexOf('/') + 1);

/** Give it ``key={target}``: another target is another embed. */
export function VaultEmbed({ target, label }: { target: string; label: string }) {
  const [path, setPath] = useState(() => clean(target));
  const [searched, setSearched] = useState(false);
  const [missing, setMissing] = useState(false);
  function lookUp() {
    if (searched) {
      setMissing(true);
      return;
    }
    setSearched(true);
    const name = nameOf(clean(target));
    searchFiles(name, 'name')
      .then((rows) => {
        const hit = rows.find((r) => r.kind === 'file' && r.name.toLowerCase() === name.toLowerCase());
        if (hit) setPath(hit.path);
        else setMissing(true);
      })
      .catch(() => setMissing(true));
  }

  if (missing) return <span className="md-noimg">{label}</span>;
  if (isImage(target)) return <img className="md-embed" src={rawUrl(path)} alt={label} loading="lazy" onError={lookUp} />;
  return (
    <a href={rawUrl(path)} target="_blank" rel="noopener noreferrer">
      {label}
    </a>
  );
}
