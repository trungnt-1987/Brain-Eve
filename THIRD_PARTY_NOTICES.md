# Third-Party Notices

Brain Eve is licensed under the Apache License, Version 2.0 (see `LICENSE`
and `NOTICE`). It was MIT-licensed before 2026-11-19.

Brain Eve reuses code and data from the third-party works listed below. Each
work keeps its own copyright notice and license. The full license texts are in
the `licenses/` folder. Only works whose code or data is actually present in
Brain Eve are kept in this list. An entry is removed when the reused part is
removed. Per-file details are recorded in `REUSED-CODE.md`.

| # | Work | License | Full text | Used in Brain Eve | Status |
|---|------|---------|-----------|-------------------|--------|
| 1 | Base project from which Brain Eve was derived (v0.593.0, commit `fe6c74c5`) | MIT | `licenses/javis-os-MIT.txt` | Reference only (behaviour), see `REUSED-CODE.md` | No code copied in v0.0.0 (ADR 0003, decision N11: everything rewritten). Kept as acknowledgement pending the owner's decision D1 (`docs/isms/danh-gia/2026-11-19-ra-soat-license-v0.0.0.md`) |
| 2 | harness2 (Google LLC) | Apache-2.0 | `licenses/harness2-Apache-2.0.txt` | `third_party/harness2/` (vendored verbatim, commit `1cfe254e`) | Present since EVE-041 (2026-11-19), unmodified |

## Notes

- Apache-2.0 (#2): files must be kept verbatim; any unavoidable change must
  carry a notice that the file was modified. The pinned upstream tree has no
  `NOTICE` file.
- MIT code inside an Apache-2.0 project keeps its own MIT notice at the top
  of each reused file.
- MIT (#1): the copyright notice and license text must be shipped with any copy
  or substantial portion of the reused code.
- Removed on 2026-11-18: CMU Pronouncing Dictionary (BSD-style) and the
  security-audit skill (MIT), because the voice and security-audit features
  are out of scope for Brain Eve.
- Not copied into the repository, installed from npm at image build time:
  the Zalo personal sidecar depends on `zca-js` 2.3.0 (MIT, unofficial Zalo
  client) and its dependencies (MIT, ISC, BSD-3-Clause, MIT AND Zlib,
  WTFPL OR MIT). CI checks their licenses; the sidecar image keeps each
  package's own license file under `node_modules/`.
- Docker images (not part of this repository) also contain operating-system
  packages under their own licenses, e.g. `git` (GPL-2.0, run as a separate
  program) in the server image. If images are ever published, the matching
  source offer must be published with them (see the M8 license review).
- `certifi` (MPL-2.0) is a runtime dependency used unmodified.
