# Third-Party Notices

Brain Eve is licensed under the Apache License, Version 2.0 (see `LICENSE`
and `NOTICE`). It was MIT-licensed before 2026-11-19.

All source code of Brain Eve is original work, written from scratch for this
project (ADR 0003). The table below lists the third-party works that Brain Eve
includes (entry 2), and the one work it studied for reference only (entry 1),
which is kept as an acknowledgement. Each work keeps its own copyright notice
and license. The full license texts are in the `licenses/` folder. Per-file
details of any reused code are recorded in `REUSED-CODE.md`.

| # | Work | License | Full text | Used in Brain Eve | Status |
|---|------|---------|-----------|-------------------|--------|
| 1 | Reference project whose behaviour was studied (v0.593.0, commit `fe6c74c5`) | MIT | `licenses/javis-os-MIT.txt` | **Nothing.** Reference only: no source code, text, strings or assets are copied, adapted or reused | Acknowledgement only. Brain Eve is a complete rewrite (ADR 0003, decision N11). Kept by owner decision D1 on 2026-11-20 (`docs/isms/danh-gia/2026-11-19-ra-soat-license-v0.0.0.md`) |
| 2 | harness2 (Google LLC) | Apache-2.0 | `licenses/harness2-Apache-2.0.txt` | `third_party/harness2/` (vendored verbatim, commit `1cfe254e`) | Present since EVE-041 (2026-11-19), unmodified |

## Notes

- Apache-2.0 (#2): files must be kept verbatim; any unavoidable change must
  carry a notice that the file was modified. The pinned upstream tree has no
  `NOTICE` file.
- MIT code inside an Apache-2.0 project keeps its own MIT notice at the top
  of each reused file.
- MIT (#1): no code or other material from this work is present in Brain Eve,
  so the MIT conditions are not triggered. Its license text is kept only as an
  acknowledgement. If any part were ever reused, it must first be approved by
  the owner, recorded in `REUSED-CODE.md`, and carry the MIT notice.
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
  program) in the server image. Images are not published for v0.0.0; users
  build them locally from this repository (owner decision D2, 2026-11-20). If
  images are published later, the matching source offer must be published with
  them (see the M8 license review).
- `certifi` (MPL-2.0) is a runtime dependency used unmodified.
