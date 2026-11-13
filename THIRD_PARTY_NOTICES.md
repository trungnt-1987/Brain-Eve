# Third-Party Notices

Brain Eve is licensed under the MIT License (see `LICENSE`).

Brain Eve reuses code and data from the third-party works listed below. Each
work keeps its own copyright notice and license. The full license texts are in
the `licenses/` folder. Only works whose code or data is actually present in
Brain Eve are kept in this list. An entry is removed when the reused part is
removed.

| # | Work | License | Full text | Used in Brain Eve |
|---|------|---------|-----------|-------------------|
| 1 | Base project from which Brain Eve was derived | MIT | `licenses/javis-os-MIT.txt` | Code base (to be confirmed per file) |
| 2 | harness2 (Google LLC), adapted prompt methods | Apache-2.0 | `licenses/harness2-Apache-2.0.txt` | `server/improvement_*harness2*` (to be confirmed) |
| 3 | CMU Pronouncing Dictionary (Carnegie Mellon University) | BSD-style | `licenses/cmudict-BSD.txt` | `server/data_phien_am/` (to be confirmed) |
| 4 | security-audit skill (Cloudflare, Inc.) | MIT | `licenses/cloudflare-security-audit-MIT.txt` | Developer tooling only (to be confirmed) |

## Notes

- Apache-2.0 (#2): files adapted from harness2 must keep a notice that they
  were modified. The pinned upstream tree has no `NOTICE` file.
- MIT and BSD-style (#1, #3, #4): the copyright notice and license text must be
  shipped with any copy or substantial portion of the reused code or data.
